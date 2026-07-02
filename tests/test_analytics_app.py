"""M7 — Streamlit analytics dashboard harness (D22/D23). Headless AppTest; skips if streamlit absent."""
from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402

from scripts.events import append_event  # noqa: E402
from scripts.models import Event, QAResult  # noqa: E402
from scripts.review import item_id  # noqa: E402

APP = str(Path(__file__).resolve().parents[1] / "app" / "analytics_app.py")
TS = "2026-07-01T10:00:00+00:00"
# AppTest's default script timeout is 3s; this dashboard renders several Altair charts + dataframes,
# and under full-suite load the cold Altair schema build can exceed it → a spurious timeout flake.
# Give it generous headroom (the assertions, not the clock, decide the outcome).
RUN_TIMEOUT = 30


def _seed(store: Path) -> None:
    qa_pass = QAResult(market="de-DE", intent="order_status", detected_language="de", language_ok=True,
                       forbidden_ok=True, format_ok=True, must_ok=True, regression_ok=True,
                       guardrail_ok=True, passed=True, response="ok")
    qa_fail = QAResult(market="de-DE", intent="handoff_agent", detected_language="de", language_ok=True,
                       forbidden_ok=True, format_ok=True, must_ok=False, regression_ok=True,
                       guardrail_ok=True, passed=False, response="resp-x")
    append_event(Event(type="qa_result", ts=TS, market="de-DE", intent="order_status", data=qa_pass.model_dump()), store)
    append_event(Event(type="qa_result", ts=TS, market="de-DE", intent="handoff_agent", data=qa_fail.model_dump()), store)
    append_event(Event(type="llm_usage", ts=TS, market="de-DE",
                       data={"component": "responder", "model": "default",
                             "input_tokens": 100, "output_tokens": 50, "total_tokens": 150}), store)
    append_event(Event(type="user_feedback", ts=TS, market="de-DE", data={"rating": "up"}), store)
    iid = item_id("de-DE", "handoff_agent", "resp-x")
    append_event(Event(type="review_decision", ts=TS, market="de-DE", intent="handoff_agent",
                       data={"item_id": iid, "decision": "edit", "reviewer": "r1",
                             "corrected_text": "fix", "reasons": ["must"]}), store)


def test_dashboard_renders_without_error(tmp_path, monkeypatch):
    store = tmp_path / "events.jsonl"
    _seed(store)
    monkeypatch.setenv("MBC_EVENT_STORE", str(store))
    at = AppTest.from_file(APP).run(timeout=RUN_TIMEOUT)
    assert not at.exception
    assert "Analytics" in at.title[0].value
    labels = [m.label for m in at.metric]
    assert "QA pass rate" in labels and "Inter-reviewer κ" in labels and "QA-flag precision" in labels


def test_dashboard_empty_store_shows_info(tmp_path, monkeypatch):
    store = tmp_path / "empty.jsonl"
    monkeypatch.setenv("MBC_EVENT_STORE", str(store))
    at = AppTest.from_file(APP).run(timeout=RUN_TIMEOUT)
    assert not at.exception
    assert at.info  # the "no events yet" hint is shown
