"""Strategy-blind cancellation of an account-local close instruction."""
from __future__ import annotations

import httpx
from decimal import Decimal

from . import db

TERMINAL = {"filled", "canceled", "expired", "rejected"}


def cancel_close_instruction(conn, account_broker, instruction_id: str) -> dict:
    req = db.get_by_instruction_id(conn, instruction_id)
    if req is None:
        raise ValueError("unknown instruction_id")
    if req.kind != "option_spread_close" or not req.broker_order_id:
        raise ValueError("cancellation requires a submitted option spread close")
    order = account_broker.get_order(req.broker_order_id)
    if order.get("id") != req.broker_order_id or order.get("client_order_id") != instruction_id:
        raise ValueError("broker order does not match instruction")
    requested = False
    if str(order.get("status")) not in TERMINAL | {"pending_cancel"}:
        try:
            account_broker.cancel_order(req.broker_order_id)
            requested = True
        except httpx.HTTPStatusError as exc:
            # A fill can win the cancellation race. Re-read, never assume
            # 204 means canceled or 422 means the original order is gone.
            if exc.response.status_code != 422:
                raise
        order = account_broker.get_order(req.broker_order_id)
    if order.get("id") != req.broker_order_id or order.get("client_order_id") != instruction_id:
        raise ValueError("broker cancellation response does not match instruction")
    status = str(order.get("status") or "")
    if status in TERMINAL:
        qty = Decimal(str(order["filled_qty"]))
        if not qty.is_finite() or qty < 0 or qty > Decimal(str(req.qty)) or qty != qty.to_integral_value():
            raise ValueError("invalid broker fill quantity")
        if status == "filled" and qty != Decimal(str(req.qty)):
            raise ValueError("filled order quantity does not match instruction")
        db.update_fill_details(
            conn, req.id,
            filled_qty=float(qty),
            filled_avg_price=float(order["filled_avg_price"]) if order.get("filled_avg_price") else None,
            filled_at=order.get("filled_at"), broker_order_raw=order,
        )
        db.update_status(conn, req.id,
                         status=db.STATUS_FILLED if status == "filled" else db.STATUS_ERROR,
                         reason=status)
    return {"order": order, "cancellation_requested": requested}
