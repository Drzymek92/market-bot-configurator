"""M6 — end-user feedback capture (D21)."""
from __future__ import annotations

import pytest

from scripts.events import read_events
from scripts.feedback import record_user_feedback


def test_record_up(tmp_path):
    p = tmp_path / "e.jsonl"
    record_user_feedback("de-DE", "order_status", "Ihre Bestellung ist unterwegs.", "up",
                         comment="klar", ts="t1", path=p)
    events = read_events(p, type="user_feedback")
    assert len(events) == 1
    assert events[0].data["rating"] == "up" and events[0].data["comment"] == "klar"
    assert events[0].market == "de-DE"


def test_invalid_rating_raises(tmp_path):
    with pytest.raises(ValueError):
        record_user_feedback("de-DE", "x", "r", "maybe", path=tmp_path / "e.jsonl")
