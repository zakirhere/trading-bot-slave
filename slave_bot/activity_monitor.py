from __future__ import annotations

import logging
import threading
from datetime import datetime, timedelta, timezone

from . import broker, config, db

log = logging.getLogger(__name__)
OPTION_ACTIVITY_TYPES = {"OPASN", "OPEXP", "OPXRC", "OPTRD"}


def poll_once() -> int:
    """Poll recent Alpaca option activities and persist unseen records."""
    cfg = config.load_alpaca_config()
    account_broker = broker.create_trading_broker(cfg)
    try:
        after = (datetime.now(timezone.utc) - timedelta(hours=config.ACTIVITY_LOOKBACK_HOURS)).isoformat()
        activities = account_broker.list_activities(after=after, direction="asc")
    finally:
        account_broker.close()
    conn = db.connect()
    db.init(conn)
    try:
        added = 0
        for activity in activities:
            activity_type = str(activity.get("activity_type") or activity.get("type") or "").upper()
            if activity_type in OPTION_ACTIVITY_TYPES and db.record_broker_activity(conn, activity):
                added += 1
        return added
    finally:
        conn.close()


def run_forever(stop_event: threading.Event) -> None:
    log.info("broker activity monitor started poll_seconds=%s lookback_hours=%s", config.ACTIVITY_POLL_SECONDS, config.ACTIVITY_LOOKBACK_HOURS)
    while not stop_event.is_set():
        try:
            added = poll_once()
            if added:
                log.warning("persisted %s new broker option activity event(s)", added)
        except Exception:
            log.exception("broker activity monitor poll failed")
        stop_event.wait(config.ACTIVITY_POLL_SECONDS)
