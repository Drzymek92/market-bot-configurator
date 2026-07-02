"""End-user feedback capture (D21) — one half of the dual feedback loop.

Users (or the bot UI) signal thumbs up/down on a specific reply; reviewer decisions are the other
half (see `review.py`). Both land in the same event store so analytics (M7) can join them.
"""
from __future__ import annotations

from pathlib import Path

from config.settings import EVENT_STORE
from scripts.events import append_event
from scripts.logger import get_logger
from scripts.models import Event
from scripts.util import iso_now

logger = get_logger("feedback")

_RATINGS = {"up", "down"}


def record_user_feedback(
    market: str,
    intent: str,
    response: str,
    rating: str,
    *,
    comment: str | None = None,
    ts: str | None = None,
    path: str | Path = EVENT_STORE,
) -> Event:
    """Record an end-user thumbs rating on a reply. `rating` ∈ {'up','down'}."""
    if rating not in _RATINGS:
        raise ValueError(f"rating must be one of {_RATINGS}, got {rating!r}")
    ev = Event(
        type="user_feedback", ts=ts or iso_now(), market=market, intent=intent,
        data={"rating": rating, "comment": comment, "response": response},
    )
    append_event(ev, path)
    logger.info("user_feedback %s/%s: %s", market, intent, rating)
    return ev
