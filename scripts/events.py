"""Append-only event store (JSONL) — the backbone of the feedback loop + analytics (D21, D22).

One event per line; never mutated in place. Everything downstream (review queue, feedback,
analytics, token cost) reads from here. Deliberately stdlib + pydantic only, no DB — portable,
inspectable, and trivially testable.
"""
from __future__ import annotations

from pathlib import Path

from config.settings import EVENT_STORE
from scripts.logger import get_logger
from scripts.models import Event

logger = get_logger("events")


def append_event(event: Event, path: str | Path = EVENT_STORE) -> Event:
    """Append one event as a JSON line (creates the file/dir on first write)."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as f:
        f.write(event.model_dump_json() + "\n")
    return event


def read_events(path: str | Path = EVENT_STORE, *, type: str | None = None) -> list[Event]:
    """Read all events (optionally filtered by `type`). Empty list if the store doesn't exist."""
    p = Path(path)
    if not p.is_file():
        return []
    out: list[Event] = []
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        ev = Event.model_validate_json(line)
        if type is None or ev.type == type:
            out.append(ev)
    return out
