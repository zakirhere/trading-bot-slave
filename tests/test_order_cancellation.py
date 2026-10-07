from types import SimpleNamespace

import httpx
import pytest

from slave_bot import broker, db, order_cancellation


@pytest.fixture
def setup(tmp_path):
    conn = db.connect(tmp_path / "test.sqlite")
    db.init(conn)
    close = db.create_option_spread_close(conn, symbol="SPY", qty=3, limit_debit=.28,
                                          payload={"instruction_id": "instr-1", "legs": []})
    close = db.update_status(conn, close.id, status=db.STATUS_SUBMITTED,
                             broker_order_id="order-1", client_order_id="instr-1")
    facts = SimpleNamespace(status="new", after="canceled", fills="0", calls=0, rejection=None)
    def get_order(order_id):
        return dict(id=order_id, client_order_id="instr-1", status=facts.status, filled_qty=facts.fills)
    def cancel(order_id):
        facts.calls += 1
        facts.status = facts.after
        if facts.rejection:
            raise facts.rejection
    account_broker = SimpleNamespace(get_order=get_order, cancel_order=cancel)
    yield conn, close, facts, account_broker
    conn.close()


def test_confirmed_cancel_is_idempotent(setup):
    conn, close, facts, account_broker = setup
    result = order_cancellation.cancel_close_instruction(conn, account_broker, "instr-1")
    assert result["order"]["status"] == "canceled"
    assert db.get(conn, close.id).reason == "canceled"
    order_cancellation.cancel_close_instruction(conn, account_broker, "instr-1")
    assert facts.calls == 1


def test_accepted_cancel_does_not_mean_confirmed_cancel(setup):
    conn, close, facts, account_broker = setup
    facts.after = "pending_cancel"
    result = order_cancellation.cancel_close_instruction(conn, account_broker, "instr-1")
    assert result["order"]["status"] == "pending_cancel"
    assert db.get(conn, close.id).status == db.STATUS_SUBMITTED
    order_cancellation.cancel_close_instruction(conn, account_broker, "instr-1")
    assert facts.calls == 1


def test_422_fill_race_is_reconciled(setup):
    conn, close, facts, account_broker = setup
    facts.after = "filled"
    facts.fills = "3"
    facts.rejection = httpx.HTTPStatusError("not cancelable", request=httpx.Request("DELETE", "https://example.test"),
                                           response=httpx.Response(422))
    result = order_cancellation.cancel_close_instruction(conn, account_broker, "instr-1")
    assert result["order"]["status"] == "filled"
    assert db.get(conn, close.id).filled_qty == 3


def test_partial_fill_details_are_preserved(setup):
    conn, close, facts, account_broker = setup
    facts.fills = "1"
    order_cancellation.cancel_close_instruction(conn, account_broker, "instr-1")
    assert db.get(conn, close.id).filled_qty == 1
    assert db.get(conn, close.id).status == db.STATUS_ERROR


def test_wrong_instruction_or_open_instruction_cannot_cancel(setup):
    conn, close, facts, account_broker = setup
    with pytest.raises(ValueError):
        order_cancellation.cancel_close_instruction(conn, account_broker, "unknown")
    conn.execute("UPDATE trade_requests SET kind='option_spread_open' WHERE id=?", (close.id,))
    conn.commit()
    with pytest.raises(ValueError):
        order_cancellation.cancel_close_instruction(conn, account_broker, "instr-1")
    assert facts.calls == 0


def test_mismatched_broker_identity_cannot_cancel(setup):
    conn, close, facts, account_broker = setup
    account_broker.get_order = lambda order_id: dict(client_order_id="someone-else", status="new")
    with pytest.raises(ValueError):
        order_cancellation.cancel_close_instruction(conn, account_broker, "instr-1")
    assert facts.calls == 0


def test_cancel_api_sends_single_order_delete():
    calls = []
    def handler(request):
        calls.append((request.method, request.url.path))
        return httpx.Response(204)
    instance = broker.AlpacaBroker.__new__(broker.AlpacaBroker)
    instance._client = httpx.Client(base_url="https://paper-api.alpaca.markets", transport=httpx.MockTransport(handler))
    try:
        instance.cancel_order("order-1")
        with pytest.raises(ValueError):
            instance.cancel_order("../orders")
        assert calls == [("DELETE", "/v2/orders/order-1")]
    finally:
        instance._client.close()
