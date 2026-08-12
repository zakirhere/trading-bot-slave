from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from slave_bot import db, executor, state


def _conn(tmp_path):
    conn = db.connect(tmp_path / "tradebot.sqlite")
    db.init(conn)
    return conn


def test_ingest_instruction_creates_queued_option_spread_open(tmp_path):
    conn = _conn(tmp_path)
    try:
        req = executor.ingest_instruction(
            conn,
            {
                "instruction_id": "instr-1",
                "kind": "option_spread_open",
                "symbol": "SPY",
                "qty": 1,
                "side": "sell",
                "limit_credit": 0.58,
                "payload": {"legs": [], "max_risk": "42.00"},
            },
        )

        assert req.kind == "option_spread_open"
        assert req.symbol == "SPY"
        assert req.status == db.STATUS_QUEUED
        assert req.payload["instruction_id"] == "instr-1"
    finally:
        conn.close()


def test_ingest_instruction_rejects_unsupported_kind(tmp_path):
    conn = _conn(tmp_path)
    try:
        try:
            executor.ingest_instruction(
                conn,
                {"instruction_id": "x", "kind": "bogus", "symbol": "SPY", "qty": 1},
            )
        except ValueError as exc:
            assert "unsupported instruction kind" in str(exc)
        else:
            raise AssertionError("expected ValueError")
    finally:
        conn.close()


@pytest.mark.parametrize("is_live", [False, True])
def test_execute_option_spread_submits_credit_as_negative_limit(tmp_path, monkeypatch, is_live):
    conn = _conn(tmp_path)
    fake_state = state.State()
    submitted = {}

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
            submitted["qty"] = qty
            submitted["limit_price"] = limit_price
            submitted["legs"] = legs
            return executor.broker.OrderResult(
                broker_order_id="broker-1",
                status="pending_new",
                symbol="SPY",
                side="sell",
                qty=qty,
                raw={},
            )

        def close(self):
            pass

    @contextmanager
    def fake_transaction():
        yield fake_state

    monkeypatch.setattr(executor.config, "load_alpaca_config", lambda: SimpleNamespace(is_live=is_live))
    monkeypatch.setattr(executor.broker, "create_trading_broker", lambda cfg: FakeBroker(cfg))
    monkeypatch.setattr(executor.state, "load", lambda: fake_state)
    monkeypatch.setattr(executor.state, "transaction", fake_transaction)

    try:
        req = executor.ingest_instruction(
            conn,
            {
                "instruction_id": "instr-1",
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
            },
        )

        updated = executor.execute_request(conn, req)

        assert submitted["limit_price"] == -0.58
        assert updated.status == db.STATUS_SUBMITTED
        assert updated.broker_order_id == "broker-1"
    finally:
        conn.close()


def test_execute_allows_risk_reducing_close_when_halted(tmp_path, monkeypatch):
    conn = _conn(tmp_path)
    fake_state = state.State(halted=True, halt_reason="manual test halt")

    class FakeBroker:
        def __init__(self, cfg):
            self.cfg = cfg

        def get_account(self):
            return {"trading_blocked": False, "account_blocked": False, "equity": "10000", "last_equity": "10000"}

        def get_clock(self):
            return {"is_open": True}

        def get_positions(self):
            return []

        def format_mleg_limit_price(self, **kwargs):
            return 0.30

        def submit_mleg_limit_order(self, **kwargs):
            return executor.broker.OrderResult(
                broker_order_id="close-1",
                status="pending_new",
                symbol="SPY",
                side="buy",
                qty=1,
                raw={},
            )

        def close(self):
            pass

    monkeypatch.setattr(executor.config, "load_alpaca_config", lambda: SimpleNamespace(is_live=False))
    monkeypatch.setattr(executor.broker, "create_trading_broker", lambda cfg: FakeBroker(cfg))
    monkeypatch.setattr(executor.state, "load", lambda: fake_state)

    try:
        req = executor.ingest_instruction(
            conn,
            {
                "instruction_id": "instr-close-1",
                "kind": "option_spread_close",
                "symbol": "SPY",
                "qty": 1,
                "limit_debit": 0.30,
                "payload": {"legs": [], "strategy": "ICL"},
            },
        )

        updated = executor.execute_request(conn, req)

        assert updated.status == db.STATUS_SUBMITTED
        assert updated.broker_order_id == "close-1"
    finally:
        conn.close()


def test_execute_blocks_when_over_per_trade_risk_cap(tmp_path, monkeypatch):
    conn = _conn(tmp_path)
    fake_state = state.State()

    class FakeBroker:
        def __init__(self, cfg):
            self.cfg = cfg

        def get_account(self):
            return {"trading_blocked": False, "account_blocked": False, "equity": "10000", "last_equity": "10000"}

        def get_clock(self):
            return {"is_open": True}

        def get_positions(self):
            return []

        def close(self):
            pass

    monkeypatch.setattr(executor.config, "load_alpaca_config", lambda: SimpleNamespace(is_live=False))
    monkeypatch.setattr(executor.broker, "create_trading_broker", lambda cfg: FakeBroker(cfg))
    monkeypatch.setattr(executor.state, "load", lambda: fake_state)

    try:
        req = executor.ingest_instruction(
            conn,
            {
                "instruction_id": "instr-big-1",
                "kind": "option_spread_open",
                "symbol": "SPY",
                "qty": 1,
                "side": "sell",
                "limit_credit": 0.58,
                # Over the hardcoded $500 per-trade cap — Slave must refuse
                # regardless of what Master's instruction says.
                "payload": {"legs": [], "max_risk": "600.00"},
            },
        )

        updated = executor.execute_request(conn, req)

        assert updated.status == db.STATUS_BLOCKED
        assert "per-trade cap" in updated.reason
    finally:
        conn.close()


def test_pending_open_orders_reserve_risk_and_slots(tmp_path, monkeypatch):
    conn = _conn(tmp_path)
    fake_state = state.State()
    submitted = []

    class FakeBroker:
        def __init__(self, cfg):
            self.cfg = cfg

        def get_account(self):
            return {
                "trading_blocked": False,
                "account_blocked": False,
                "equity": "10000",
                "last_equity": "10000",
            }

        def get_clock(self):
            return {"is_open": True}

        def get_positions(self):
            return []

        def format_mleg_limit_price(self, **kwargs):
            return -0.01

        def submit_mleg_limit_order(self, **kwargs):
            submitted.append(kwargs["client_order_id"])
            return executor.broker.OrderResult(
                broker_order_id=f"broker-{len(submitted)}",
                status="pending_new",
                symbol="SPY",
                side="sell",
                qty=1,
                raw={},
            )

        def close(self):
            pass

    @contextmanager
    def fake_transaction():
        yield fake_state

    monkeypatch.setattr(executor.config, "MAX_RISK_PER_TRADE_USD", 100)
    monkeypatch.setattr(executor.config, "MAX_TOTAL_OPEN_RISK_USD", 500)
    monkeypatch.setattr(executor.config, "MAX_CONCURRENT_POSITIONS", 5)
    monkeypatch.setattr(executor.config, "load_alpaca_config", lambda: SimpleNamespace(is_live=False))
    monkeypatch.setattr(executor.broker, "create_trading_broker", lambda cfg: FakeBroker(cfg))
    monkeypatch.setattr(executor.state, "load", lambda: fake_state)
    monkeypatch.setattr(executor.state, "transaction", fake_transaction)

    try:
        results = []
        for index in range(6):
            req = executor.ingest_instruction(
                conn,
                {
                    "instruction_id": f"reserve-{index}",
                    "kind": "option_spread_open",
                    "symbol": "SPY",
                    "qty": 1,
                    "side": "sell",
                    "limit_credit": 0.01,
                    "payload": {
                        "legs": [],
                        "max_risk": "100.00",
                    },
                },
            )
            results.append(executor.execute_request(conn, req))

        assert len(submitted) == 5
        assert [req.status for req in results].count(db.STATUS_SUBMITTED) == 5
        assert results[-1].status == db.STATUS_BLOCKED
        assert "cap $500" in results[-1].reason
    finally:
        conn.close()


def test_execute_blocks_duplicate_open_leg(tmp_path, monkeypatch):
    conn = _conn(tmp_path)
    fake_state = state.State()

    class FakeBroker:
        def __init__(self, cfg):
            self.cfg = cfg

        def get_account(self):
            return {"trading_blocked": False, "account_blocked": False, "equity": "10000", "last_equity": "10000"}

        def get_clock(self):
            return {"is_open": True}

        def get_positions(self):
            return [
                {
                    "symbol": "SPY260630P00754000",
                    "asset_class": "us_option",
                    "qty": "-1",
                    "market_value": "-100",
                }
            ]

        def close(self):
            pass

    monkeypatch.setattr(executor.config, "load_alpaca_config", lambda: SimpleNamespace(is_live=False))
    monkeypatch.setattr(executor.broker, "create_trading_broker", lambda cfg: FakeBroker(cfg))
    monkeypatch.setattr(executor.state, "load", lambda: fake_state)

    try:
        req = executor.ingest_instruction(
            conn,
            {
                "instruction_id": "instr-dup-1",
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
            },
        )

        updated = executor.execute_request(conn, req)

        assert updated.status == db.STATUS_BLOCKED
        assert "already open" in updated.reason
    finally:
        conn.close()


def test_execute_blocks_aapl_option_symbol(tmp_path, monkeypatch):
    conn = _conn(tmp_path)
    try:
        try:
            executor.ingest_instruction(
                conn,
                {
                    "instruction_id": "instr-aapl-1",
                    "kind": "option_spread_open",
                    "symbol": "AAPL",
                    "qty": 1,
                    "side": "sell",
                    "limit_credit": 0.58,
                    "payload": {"legs": [], "max_risk": "42.00"},
                },
            )
        except ValueError as exc:
            assert "AAPL options" in str(exc)
        else:
            raise AssertionError("AAPL option spread should be blocked at ingest")
    finally:
        conn.close()


def test_reconcile_submitted_orders_marks_filled(tmp_path, monkeypatch):
    conn = _conn(tmp_path)

    class FakeBroker:
        def __init__(self, cfg):
            self.cfg = cfg

        def get_order(self, order_id):
            assert order_id == "broker-1"
            return {
                "id": "broker-1",
                "status": "filled",
                "filled_qty": "1",
                "filled_avg_price": "-0.58",
                "filled_at": "2026-06-08T16:01:00Z",
            }

        def close(self):
            pass

    monkeypatch.setattr(executor.config, "load_alpaca_config", lambda: SimpleNamespace())
    monkeypatch.setattr(executor.broker, "create_trading_broker", lambda cfg: FakeBroker(cfg))

    try:
        req = db.create_option_spread_open(
            conn,
            symbol="SPY",
            qty=1,
            side="sell",
            limit_credit=0.58,
            payload={"legs": [], "max_risk": "42.00"},
        )
        db.update_status(
            conn,
            req.id,
            status=db.STATUS_SUBMITTED,
            broker_order_id="broker-1",
            client_order_id="queue_1_option_spread_open_SPY",
            reason="pending_new",
        )

        changed = executor.reconcile_submitted_orders(conn)

        assert len(changed) == 1
        updated = db.get(conn, req.id)
        assert updated.status == db.STATUS_FILLED
        assert updated.filled_qty == 1
        assert updated.filled_avg_price == -0.58
    finally:
        conn.close()


def test_reconcile_submitted_order_only_reads_requested_order(tmp_path, monkeypatch):
    conn = _conn(tmp_path)
    requested_order_ids = []

    class FakeBroker:
        def __init__(self, cfg):
            self.cfg = cfg

        def get_order(self, order_id):
            requested_order_ids.append(order_id)
            return {"id": order_id, "status": "new"}

        def close(self):
            pass

    monkeypatch.setattr(executor.config, "load_alpaca_config", lambda: SimpleNamespace())
    monkeypatch.setattr(executor.broker, "create_trading_broker", lambda cfg: FakeBroker(cfg))

    try:
        requests = []
        for index in range(2):
            req = db.create_option_spread_open(
                conn,
                symbol="SPY",
                qty=1,
                side="sell",
                limit_credit=0.58,
                payload={"legs": [], "max_risk": "42.00"},
            )
            requests.append(db.update_status(
                conn,
                req.id,
                status=db.STATUS_SUBMITTED,
                broker_order_id=f"broker-{index}",
                client_order_id=f"queue_{index}_option_spread_open_SPY",
                reason="pending_new",
            ))

        executor.reconcile_submitted_order(conn, requests[1])

        assert requested_order_ids == ["broker-1"]
    finally:
        conn.close()


def test_instruction_id_dedup_marks_and_checks(tmp_path):
    conn = _conn(tmp_path)
    try:
        assert not db.is_instruction_processed(conn, "instr-1")
        db.record_processed_instruction(conn, "instr-1")
        assert db.is_instruction_processed(conn, "instr-1")
        assert not db.is_instruction_processed(conn, "instr-2")
    finally:
        conn.close()
