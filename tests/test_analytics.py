"""M7 — analytics core: ops + DS/ML collaboration metrics over the event store (D22, D23)."""
from __future__ import annotations

import json

from scripts import analytics
from scripts.models import Event, QAResult
from scripts.review import item_id

TS = "2026-07-01T10:00:00+00:00"
TS2 = "2026-07-02T10:00:00+00:00"


def _qa_event(intent, passed, ts=TS, response=None, **flags):
    base = dict(language_ok=True, forbidden_ok=True, format_ok=True, must_ok=True,
                regression_ok=True, guardrail_ok=True, guardrail_categories=[])
    base.update(flags)
    qa = QAResult(market="de-DE", intent=intent, detected_language="de", passed=passed,
                  response=response or f"r-{intent}", **base)
    return Event(type="qa_result", ts=ts, market="de-DE", intent=intent, data=qa.model_dump())


def _usage(component, inp, out, ts=TS, model="default"):
    return Event(type="llm_usage", ts=ts, market="de-DE",
                 data={"component": component, "model": model,
                       "input_tokens": inp, "output_tokens": out, "total_tokens": inp + out})


def _fb(rating, ts=TS):
    return Event(type="user_feedback", ts=ts, market="de-DE", data={"rating": rating})


def _review(iid, decision, reviewer, corrected=None):
    return Event(type="review_decision", ts=TS, market="de-DE", intent="x",
                 data={"item_id": iid, "decision": decision, "reviewer": reviewer,
                       "corrected_text": corrected, "reasons": ["must"]})


# --- ops ----------------------------------------------------------------------
def test_token_cost():
    ev = [_usage("responder", 100, 50), _usage("judge", 200, 100, ts=TS2)]
    tc = analytics.token_cost(ev, price_in_1m=0.15, price_out_1m=0.60)
    assert tc["total_tokens"] == 450
    assert tc["by_component"] == {"responder": 150, "judge": 300}
    assert set(tc["by_day"]) == {"2026-07-01", "2026-07-02"}
    # cost = 300/1e6*0.15 + 150/1e6*0.60, rounded to 4 dp by the aggregator
    assert tc["est_cost_usd"] == round(300 / 1e6 * 0.15 + 150 / 1e6 * 0.60, 4)


def test_qa_over_time_and_taxonomy():
    ev = [_qa_event("a", True), _qa_event("b", True), _qa_event("c", False, must_ok=False)]
    qa = analytics.qa_over_time(ev)
    assert qa["n"] == 3 and qa["pass_rate"] == round(2 / 3, 4)
    assert qa["failure_taxonomy"] == {"must": 1}


def test_feedback_stats():
    fb = analytics.feedback_stats([_fb("up"), _fb("up"), _fb("up"), _fb("down")])
    assert fb["up"] == 3 and fb["down"] == 1 and fb["up_ratio"] == 0.75


# --- DS/ML --------------------------------------------------------------------
def test_review_flag_precision_and_override():
    rv = analytics.review_stats([_review("i1", "reject", "r1"), _review("i2", "edit", "r1", "fix"),
                                 _review("i3", "approve", "r1")])
    assert rv["flag_precision"] == round(2 / 3, 4)   # reject+edit agreed the flag was real
    assert rv["override_rate"] == round(1 / 3, 4)    # approve overturned the flag


def test_cohen_kappa_known_value():
    assert analytics.cohen_kappa([(1, 1), (1, 1), (0, 0), (0, 1)]) == 0.5
    assert analytics.cohen_kappa([]) is None


def test_inter_reviewer_agreement():
    ev = [_review("A", "reject", "r1"), _review("A", "approve", "r2"), _review("A", "reject", "r3")]
    ag = analytics.inter_reviewer_agreement(ev)
    assert ag["items_multi_reviewed"] == 1 and ag["n_pairs"] == 3
    assert ag["raw_agreement"] == round(1 / 3, 4)   # (1,0),(1,1),(0,1) → 1 agree of 3


def test_labeled_dataset_join_and_export(tmp_path):
    iid = item_id("de-DE", "x", "resp1")
    ev = [_qa_event("x", False, response="resp1", must_ok=False),
          _review(iid, "edit", "r1", corrected="korrigierte Antwort")]
    rows = analytics.labeled_dataset(ev)
    assert len(rows) == 1
    assert rows[0]["response"] == "resp1" and rows[0]["decision"] == "edit"
    assert rows[0]["corrected_text"] == "korrigierte Antwort"

    out = analytics.export_labeled_dataset(ev, tmp_path / "ds.jsonl")
    lines = out.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1 and json.loads(lines[0])["item_id"] == iid


def test_cost_efficiency_and_summary():
    ev = [_qa_event("a", True), _qa_event("b", False, must_ok=False),
          _usage("responder", 100, 100)]
    eff = analytics.cost_efficiency(ev)
    assert eff["n_cases"] == 2 and eff["tokens_per_case"] == 100.0
    keys = analytics.summary(ev)
    assert set(keys) >= {"token_cost", "qa", "feedback", "review", "agreement", "cost_efficiency"}
