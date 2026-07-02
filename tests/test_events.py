"""M6 — append-only event store (D21, D22)."""
from __future__ import annotations

from scripts.events import append_event, read_events
from scripts.models import Event


def test_append_and_read(tmp_path):
    p = tmp_path / "events.jsonl"
    append_event(Event(type="qa_result", ts="t1", market="de-DE", intent="x", data={"a": 1}), p)
    append_event(Event(type="user_feedback", ts="t2", market="pl-PL", intent="y", data={"rating": "up"}), p)
    events = read_events(p)
    assert [e.type for e in events] == ["qa_result", "user_feedback"]
    assert events[0].data == {"a": 1}


def test_read_filter_by_type(tmp_path):
    p = tmp_path / "events.jsonl"
    append_event(Event(type="qa_result", ts="t", data={}), p)
    append_event(Event(type="review_decision", ts="t", data={"item_id": "abc"}), p)
    assert len(read_events(p, type="review_decision")) == 1


def test_read_missing_store_is_empty(tmp_path):
    assert read_events(tmp_path / "nope.jsonl") == []


def test_append_is_additive(tmp_path):
    p = tmp_path / "e.jsonl"
    for i in range(3):
        append_event(Event(type="qa_result", ts=f"t{i}", data={"i": i}), p)
    assert len(read_events(p)) == 3   # nothing overwritten
