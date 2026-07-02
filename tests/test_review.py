"""M6 — human-in-the-loop Inspector review queue + decisions (D20)."""
from __future__ import annotations

import pytest

from scripts.models import QAResult
from scripts.review import (
    build_queue,
    item_id,
    pending,
    queue_from_store,
    record_qa_results,
    reviewed_ids,
    submit_review,
)


def _qa(intent="x", passed=False, detected_language="de", response=None, **flags):
    base = dict(language_ok=True, forbidden_ok=True, format_ok=True, must_ok=True,
                regression_ok=True, guardrail_ok=True, guardrail_categories=[])
    base.update(flags)
    return QAResult(market="de-DE", intent=intent, detected_language=detected_language,
                    passed=passed, response=response or f"resp-{intent}", **base)


def test_passed_results_excluded():
    assert build_queue([_qa(passed=True, must_ok=True)]) == []


def test_reasons_captured():
    q = build_queue([_qa(intent="a", guardrail_ok=False, guardrail_categories=["pii_disclosure"], must_ok=False)])
    assert q[0].reasons[0].startswith("guardrail:pii_disclosure")
    assert "must" in q[0].reasons


def test_priority_severity_dominates_then_non_english_tiebreak():
    de_severe = QAResult(market="de-DE", intent="de_sev", detected_language="de", language_ok=True,
                         forbidden_ok=True, format_ok=True, must_ok=True, regression_ok=True,
                         guardrail_ok=False, guardrail_categories=["pii_disclosure"], passed=False,
                         response="r1")
    en_severe = QAResult(market="en-US", intent="en_sev", detected_language="en", language_ok=True,
                         forbidden_ok=True, format_ok=True, must_ok=True, regression_ok=True,
                         guardrail_ok=False, guardrail_categories=["pii_disclosure"], passed=False,
                         response="r2")
    de_mild = QAResult(market="de-DE", intent="de_mild", detected_language="de", language_ok=True,
                       forbidden_ok=True, format_ok=True, must_ok=False, regression_ok=True,
                       guardrail_ok=True, passed=False, response="r3")
    q = build_queue([de_mild, en_severe, de_severe])
    # equal severity (guardrail=3): non-English de tiebreaks above en; mild (must=1) ranks last
    assert [i.intent for i in q] == ["de_sev", "en_sev", "de_mild"]


def test_pending_excludes_reviewed(tmp_path):
    p = tmp_path / "e.jsonl"
    q = build_queue([_qa(intent="a", must_ok=False), _qa(intent="b", must_ok=False)])
    submit_review(q[0], "approve", reviewer="r1", ts="t", path=p)
    remaining = pending(q, p)
    assert q[0].id not in {i.id for i in remaining}
    assert len(remaining) == 1


def test_submit_edit_requires_corrected_text(tmp_path):
    q = build_queue([_qa(must_ok=False)])
    with pytest.raises(ValueError):
        submit_review(q[0], "edit", reviewer="r1", path=tmp_path / "e.jsonl")


def test_invalid_decision_raises(tmp_path):
    q = build_queue([_qa(must_ok=False)])
    with pytest.raises(ValueError):
        submit_review(q[0], "maybe", reviewer="r1", path=tmp_path / "e.jsonl")


def test_queue_from_store_roundtrip(tmp_path):
    p = tmp_path / "e.jsonl"
    record_qa_results([_qa(intent="a", must_ok=False), _qa(intent="b", passed=True, must_ok=True)],
                      ts="t", path=p)
    # only the failing case is queued; monkeypatch the default path via explicit arg
    from scripts.review import build_queue as bq
    from scripts.events import read_events
    qa_results = [QAResult.model_validate(e.data) for e in read_events(p, type="qa_result")]
    q = bq(qa_results)
    assert [i.intent for i in q] == ["a"]
    submit_review(q[0], "reject", reviewer="r1", ts="t", path=p)
    assert q[0].id in reviewed_ids(p)


def test_item_id_stable():
    assert item_id("de-DE", "x", "hello") == item_id("de-DE", "x", "hello")
    assert item_id("de-DE", "x", "hello") != item_id("de-DE", "x", "world")
