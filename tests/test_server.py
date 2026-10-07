import json
import threading
from types import SimpleNamespace
from urllib.request import Request, urlopen

import pytest

from slave_bot import config, db, executor, server, state


@pytest.fixture
def running_server(tmp_path, monkeypatch):
    db_path = tmp_path / "tradebot.sqlite"
    monkeypatch.setattr(config, "DB_FILE", db_path)
    monkeypatch.setattr(config, "STATE_DIR", tmp_path)
    monkeypatch.setattr(config, "STATE_FILE", tmp_path / "state.json")
    monkeypatch.setattr(server.config, "load_alpaca_config", lambda: SimpleNamespace(mode="paper"))

    srv = server.make_server(host="127.0.0.1", port=0)
    port = srv.server_address[1]
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    try:
        conn = db.connect(db_path)
        yield f"http://127.0.0.1:{port}", conn
    finally:
        srv.shutdown()
        srv.server_close()
        conn.close()


def _post(url: str, path: str, payload: dict) -> tuple[int, dict]:
    data = json.dumps(payload).encode()
    req = Request(url + path, data=data, headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urlopen(req) as resp:
            return resp.status, json.loads(resp.read())
    except Exception as exc:  # HTTPError subclasses Exception and has .code/.read()
        return exc.code, json.loads(exc.read())


def test_health_endpoint_reports_ok(running_server):
    url, _conn = running_server
    with urlopen(url + "/health") as resp:
        body = json.loads(resp.read())
    assert resp.status == 200
    assert body["ok"] is True
    assert body["account_type"] == config.ACCOUNT_TYPE
    assert body["mode"] in {"paper", "live"}
    assert body["halted"] is False
    assert "close_instruction_cancellation" in body["capabilities"]


def test_cancel_close_endpoint_routes_only_confirmed_requests(running_server, monkeypatch):
    url, _conn = running_server
    calls = []
    account_broker = SimpleNamespace(close=lambda: None)
    monkeypatch.setattr(server.broker, "create_trading_broker", lambda cfg: account_broker)
    def cancel(conn, b, instruction_id):
        assert b is account_broker
        calls.append(instruction_id)
        return {"order": {"id": "order-1", "status": "pending_cancel"}, "cancellation_requested": True}
    monkeypatch.setattr(server.order_cancellation, "cancel_close_instruction", cancel)
    status, body = _post(url, "/instructions/instr-1/cancel", {"confirm": True})
    assert status == 200
    assert body["order"]["status"] == "pending_cancel"
    status, body = _post(url, "/instructions/instr-1/cancel", {})
    assert status == 400
    assert calls == ["instr-1"]


def test_halt_endpoint_engages_local_killswitch(running_server):
    url, _conn = running_server

    status, body = _post(url, "/halt", {"reason": "preflight failed"})

    assert status == 200
    assert body == {"halted": True, "halt_reason": "preflight failed"}
    current = state.load()
    assert current.halted is True
    assert current.halt_reason == "preflight failed"


def test_broker_read_endpoints_return_account_facts(running_server, monkeypatch):
    url, _conn = running_server

    class FakeBroker:
        cfg = SimpleNamespace(mode="paper")

        def get_account(self):
            return {
                "status": "ACTIVE",
                "trading_blocked": False,
                "equity": "9900",
                "last_equity": "10000",
            }

        def get_clock(self):
            return {"is_open": True}

        def get_positions(self):
            return [{"symbol": "SPY260731P00700000", "qty": "-1"}]

        def get_latest_stock_trades(self, symbols):
            return {symbol: {"p": "682.50", "t": "2026-09-26T16:00:00Z"} for symbol in symbols}

        def list_orders(self, **kwargs):
            return [{"id": "order-1", "status": kwargs["status"]}]

        def list_activities(self, **kwargs):
            return [{"id": "activity-1", "activity_type": "OPEXP"}]

        def get_order(self, order_id):
            return {"id": order_id, "status": "filled"}

        def close(self):
            pass

    monkeypatch.setattr(server.config, "load_alpaca_config", lambda: SimpleNamespace(mode="paper"))
    monkeypatch.setattr(server.broker, "create_trading_broker", lambda cfg: FakeBroker())

    expected = {
        "/account": ("account", {
            "status": "ACTIVE",
            "trading_blocked": False,
            "equity": "9900",
            "last_equity": "10000",
            "_tradebot_previous_equity": "10000",
        }),
        "/clock": ("clock", {"is_open": True}),
        "/broker/positions": ("positions", [{"symbol": "SPY260731P00700000", "qty": "-1"}]),
        "/market/underlying-prices?symbols=SPY,QQQ": ("prices", {
            "QQQ": {"price": "682.50", "as_of": "2026-09-26T16:00:00Z"},
            "SPY": {"price": "682.50", "as_of": "2026-09-26T16:00:00Z"},
        }),
        "/broker/orders?status=filled": ("orders", [{"id": "order-1", "status": "filled"}]),
        "/broker/activities": ("activities", [{"id": "activity-1", "activity_type": "OPEXP"}]),
        "/broker/orders/order-1": ("order", {"id": "order-1", "status": "filled"}),
    }
    for path, (key, value) in expected.items():
        with urlopen(url + path) as resp:
            body = json.loads(resp.read())
        assert resp.status == 200
        assert body[key] == value


def test_activity_events_endpoint_returns_persisted_events(running_server):
    url, conn = running_server
    activity = {"id": "act-1", "activity_type": "OPASN", "symbol": "IWM260904P00302000"}
    assert db.record_broker_activity(conn, activity)
    with urlopen(url + "/broker/activity-events") as resp:
        body = json.loads(resp.read())
    assert resp.status == 200
    assert body["account_id"] == config.ACCOUNT_ID
    assert body["events"] == [activity]


def test_instruction_endpoint_ingests_and_executes(running_server, monkeypatch):
    url, conn = running_server

    class FakeBroker:
        def __init__(self, cfg):
            self.cfg = cfg

        def get_account(self):
            return {"trading_blocked": False, "account_blocked": False, "equity": "10000", "last_equity": "10000"}

        def get_clock(self):
            return {"is_open": True}

        def get_positions(self):
            return []

        def format_mleg_limit_price(self, *, order_type, limit_credit=None, limit_debit=None, limit_price=None):
            return -abs(float(limit_credit))

        def submit_mleg_limit_order(self, *, qty, limit_price, legs, client_order_id, time_in_force="day"):
            return executor.broker.OrderResult(
                broker_order_id="broker-http-1",
                status="pending_new",
                symbol="SPY",
                side="sell",
                qty=qty,
                raw={},
            )

        def close(self):
            pass

    monkeypatch.setattr(executor.config, "load_alpaca_config", lambda: SimpleNamespace(is_live=False))
    monkeypatch.setattr(executor.broker, "create_trading_broker", lambda cfg: FakeBroker(cfg))

    payload = {
        "instruction_id": "instr-http-1",
        "kind": "option_spread_open",
        "symbol": "SPY",
        "qty": 1,
        "side": "sell",
        "limit_credit": 0.58,
        "payload": {
            "legs": [
                {"symbol": "SPY260630P00754000", "side": "sell"},
                {"symbol": "SPY260630P00753000", "side": "buy"},
            ],
            "max_risk": "42.00",
        },
    }

    status, body = _post(url, "/instructions", payload)

    assert status == 200
    assert body["accepted"] is True
    assert body["duplicate"] is False
    assert body["status"] == db.STATUS_SUBMITTED
    assert body["broker_order_id"] == "broker-http-1"


def test_instruction_endpoint_rejects_replayed_instruction_id(running_server, monkeypatch):
    url, conn = running_server
    db.record_processed_instruction(conn, "instr-dup-http")

    payload = {
        "instruction_id": "instr-dup-http",
        "kind": "option_spread_open",
        "symbol": "SPY",
        "qty": 1,
        "side": "sell",
        "limit_credit": 0.58,
        "payload": {"legs": []},
    }

    status, body = _post(url, "/instructions", payload)

    assert status == 200
    assert body["accepted"] is True
    assert body["duplicate"] is True


def test_instruction_status_endpoint_finds_blocked_stock_instruction(running_server, monkeypatch):
    url, _conn = running_server

    class FakeBroker:
        def __init__(self, cfg):
            self.cfg = cfg

        def get_account(self):
            return {"trading_blocked": False, "account_blocked": False, "equity": "10000", "last_equity": "10000"}

        def get_clock(self):
            return {"is_open": False}

        def get_positions(self):
            return []

        def close(self):
            pass

    monkeypatch.setattr(executor.config, "load_alpaca_config", lambda: SimpleNamespace(is_live=False))
    monkeypatch.setattr(executor.broker, "create_trading_broker", lambda cfg: FakeBroker(cfg))

    payload = {
        "instruction_id": "instr-stock-blocked",
        "kind": "stock_market_buy",
        "symbol": "MSFT",
        "qty": 0.001,
        "side": "buy",
        "payload": {"instruction_id": "instr-stock-blocked"},
    }
    status, body = _post(url, "/instructions", payload)
    assert status == 200
    assert body["status"] == db.STATUS_BLOCKED

    with urlopen(url + "/instructions/instr-stock-blocked") as resp:
        status_body = json.loads(resp.read())

    assert resp.status == 200
    assert status_body["status"] == db.STATUS_BLOCKED
    assert status_body["reason"] == "market is closed"


def test_instruction_endpoint_rejects_missing_instruction_id(running_server):
    url, _conn = running_server
    status, body = _post(url, "/instructions", {"kind": "option_spread_open"})
    assert status == 400
    assert "instruction_id" in body["error"]


def test_instruction_endpoint_rejects_unsupported_kind(running_server):
    url, _conn = running_server
    payload = {"instruction_id": "instr-bad-kind", "kind": "bogus", "symbol": "SPY", "qty": 1}
    status, body = _post(url, "/instructions", payload)
    assert status == 400
    assert "unsupported instruction kind" in body["error"]


def test_positions_endpoint_returns_open_option_symbols(running_server, monkeypatch):
    url, _conn = running_server
    monkeypatch.setattr(
        executor,
        "current_open_option_symbols",
        lambda: {"SPY260630P00754000", "SPY260630P00753000"},
    )

    with urlopen(url + "/positions") as resp:
        body = json.loads(resp.read())

    assert resp.status == 200
    assert body["open_option_symbols"] == ["SPY260630P00753000", "SPY260630P00754000"]


def test_protective_put_exercise_requires_guard_and_validates_stock(running_server, monkeypatch):
    url, _conn = running_server
    monkeypatch.setattr(server.config, "AUTO_EXERCISE_PROTECTIVE_PUTS", True)

    class FakeBroker:
        cfg = SimpleNamespace(mode="paper")
        def get_clock(self): return {"is_open": True}
        def get_positions(self):
            return [
                {"symbol": "IWM260918P00305000", "asset_class": "us_option", "qty": "1", "market_value": "-50"},
                {"symbol": "IWM", "asset_class": "us_equity", "qty": "100"},
            ]
        def exercise_option(self, symbol):
            assert symbol == "IWM260918P00305000"
            return {"submitted": True}
        def close(self): pass

    monkeypatch.setattr(server.broker, "create_trading_broker", lambda cfg: FakeBroker())
    status, body = _post(url, "/broker/positions/IWM260918P00305000/exercise", {"confirm": True})
    assert status == 200
    assert body["accepted"] is True
    assert body["qty"] == 1
    assert body["underlying"] == "IWM"


def test_protective_put_exercise_is_disabled_by_default(running_server, monkeypatch):
    url, _conn = running_server
    monkeypatch.setattr(server.config, "AUTO_EXERCISE_PROTECTIVE_PUTS", False)
    status, body = _post(url, "/broker/positions/IWM260918P00305000/exercise", {"confirm": True})
    assert status == 403
    assert "disabled" in body["error"]


def test_positions_endpoint_returns_502_on_broker_failure(running_server, monkeypatch):
    url, _conn = running_server

    def _raise():
        raise RuntimeError("Alpaca API error 500")

    monkeypatch.setattr(executor, "current_open_option_symbols", _raise)

    try:
        urlopen(url + "/positions")
        raise AssertionError("expected HTTPError")
    except Exception as exc:
        assert exc.code == 502
        body = json.loads(exc.read())
        assert "broker query failed" in body["error"]


def test_instruction_status_endpoint_returns_current_status(running_server, monkeypatch):
    url, conn = running_server

    class FakeBroker:
        def __init__(self, cfg):
            self.cfg = cfg

        def get_account(self):
            return {"trading_blocked": False, "account_blocked": False, "equity": "10000", "last_equity": "10000"}

        def get_clock(self):
            return {"is_open": True}

        def get_positions(self):
            return []

        def format_mleg_limit_price(self, *, order_type, limit_credit=None, limit_debit=None, limit_price=None):
            return -abs(float(limit_credit))

        def submit_mleg_limit_order(self, *, qty, limit_price, legs, client_order_id, time_in_force="day"):
            return executor.broker.OrderResult(
                broker_order_id="broker-status-1",
                status="pending_new",
                symbol="SPY",
                side="sell",
                qty=qty,
                raw={},
            )

        def get_order(self, order_id):
            return {"id": order_id, "status": "filled", "filled_qty": "1", "filled_avg_price": "-0.58", "filled_at": "2026-06-08T16:01:00Z"}

        def close(self):
            pass

    monkeypatch.setattr(executor.config, "load_alpaca_config", lambda: SimpleNamespace(is_live=False))
    monkeypatch.setattr(executor.broker, "create_trading_broker", lambda cfg: FakeBroker(cfg))

    payload = {
        "instruction_id": "instr-status-1",
        "kind": "option_spread_open",
        "symbol": "SPY",
        "qty": 1,
        "side": "sell",
        "limit_credit": 0.58,
        "payload": {"legs": [{"symbol": "SPY260630P00754000", "side": "sell"}, {"symbol": "SPY260630P00753000", "side": "buy"}]},
    }
    _post(url, "/instructions", payload)

    with urlopen(url + "/instructions/instr-status-1") as resp:
        body = json.loads(resp.read())

    assert resp.status == 200
    assert body["status"] == db.STATUS_FILLED
    assert body["filled_avg_price"] == -0.58


def test_instruction_status_endpoint_falls_back_to_broker_client_order_id(running_server, monkeypatch):
    url, _conn = running_server

    monkeypatch.setattr(
        executor,
        "broker_status_by_client_order_id",
        lambda client_order_id: {
            "request_id": None,
            "status": db.STATUS_FILLED,
            "reason": "filled",
            "broker_order_id": "broker-legacy-1",
            "filled_qty": 1.0,
            "filled_avg_price": -0.3,
            "filled_at": "2026-07-10T16:00:00Z",
        }
        if client_order_id == "queue_251_option_spread_close_SPY"
        else None,
    )

    with urlopen(url + "/instructions/queue_251_option_spread_close_SPY") as resp:
        body = json.loads(resp.read())

    assert resp.status == 200
    assert body["request_id"] is None
    assert body["status"] == db.STATUS_FILLED
    assert body["broker_order_id"] == "broker-legacy-1"


def test_instruction_status_endpoint_404_for_unknown_id(running_server):
    url, _conn = running_server
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(executor, "broker_status_by_client_order_id", lambda _client_order_id: None)
        try:
            urlopen(url + "/instructions/does-not-exist")
            raise AssertionError("expected HTTPError")
        except Exception as exc:
            assert exc.code == 404
