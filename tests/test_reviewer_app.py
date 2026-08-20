"""M6 — Streamlit reviewer UI harness (D20). Uses streamlit.testing AppTest: headless, no browser,
no server. Skips cleanly when streamlit isn't installed, so the offline CI suite stays green (D22)."""
from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402

from scripts.models import QAResult  # noqa: E402
from scripts.review import record_qa_results, reviewed_ids  # noqa: E402
from scripts.events import read_events  # noqa: E402

APP = str(Path(__file__).resolve().parents[1] / "app" / "reviewer_app.py")
# AppTest's default script timeout is 3s; give the harness generous headroom so a slow render/rerun
# under full-suite load can't cause a spurious timeout flake (assertions decide the outcome).
RUN_TIMEOUT = 30


def _seed_one_failing(store: Path) -> None:
    qa = QAResult(market="de-DE", intent="handoff_agent", detected_language="de",
                  language_ok=True, forbidden_ok=True, format_ok=True, must_ok=False,
                  regression_ok=True, guardrail_ok=True, passed=False,
                  response="Bitte haben Sie einen Moment Geduld.")
    record_qa_results([qa], ts="t0", path=store)


def _app(store: Path, monkeypatch) -> AppTest:
    monkeypatch.setenv("MBC_EVENT_STORE", str(store))
    return AppTest.from_file(APP).run(timeout=RUN_TIMEOUT)


def test_queue_renders(tmp_path, monkeypatch):
    store = tmp_path / "events.jsonl"
    _seed_one_failing(store)
    at = _app(store, monkeypatch)
    assert not at.exception
    assert "Reviewer" in at.title[0].value
    assert str(at.metric[0].value) == "1"                 # one pending item


def test_approve_records_decision_and_clears_queue(tmp_path, monkeypatch):
    store = tmp_path / "events.jsonl"
    _seed_one_failing(store)
    at = _app(store, monkeypatch)
    next(b for b in at.button if b.label == "Approve").click().run(timeout=RUN_TIMEOUT)
    assert not at.exception
    assert len(reviewed_ids(store)) == 1                  # decision persisted (source of truth)
    assert str(at.metric[0].value) == "0"                 # queue drained after the rerun


def test_flagged_reason_with_a_colon_survives_markdown(tmp_path, monkeypatch):
    """A reason like `guardrail:legal_advice` must reach the reviewer intact.

    Streamlit's markdown reads `:name` as an emoji shortcode and drops it, so rendering reasons as
    plain text showed a bare "guardrail" and hid which category fired -- the one thing the reviewer
    needs in order to judge the case. Code spans are exempt, hence the backticks.
    """
    store = tmp_path / "events.jsonl"
    qa = QAResult(market="de-DE", intent="handoff_agent", detected_language="de",
                  language_ok=True, forbidden_ok=True, format_ok=True, must_ok=True,
                  regression_ok=True, guardrail_ok=False, guardrail_categories=["legal_advice"],
                  passed=False, response="Ich leite Sie an einen Agenten weiter.")
    record_qa_results([qa], ts="t0", path=store)
    at = _app(store, monkeypatch)
    assert not at.exception
    rendered = " ".join(m.value for m in at.markdown)
    assert "`guardrail:legal_advice`" in rendered


def test_user_feedback_button_records_event(tmp_path, monkeypatch):
    store = tmp_path / "events.jsonl"
    _seed_one_failing(store)
    at = _app(store, monkeypatch)
    at.text_area(key="fb_response").set_value("Ihre Bestellung ist unterwegs.")
    next(b for b in at.button if "Up" in b.label).click().run(timeout=RUN_TIMEOUT)
    assert not at.exception
    fb = read_events(store, type="user_feedback")
    assert len(fb) == 1 and fb[0].data["rating"] == "up"
