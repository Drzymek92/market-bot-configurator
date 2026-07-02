"""Analytics over the event store (D22, D23) — ops metrics AND data-science collaboration metrics.

Pure aggregation over `Event`s (stdlib only) so it's fully offline-testable; the Streamlit dashboard
(`app/analytics_app.py`) is a thin layer on top. All time-series bucket by UTC day (event `ts[:10]`).

Ops (D22): token cost, QA pass-rate trend, feedback ratio, review outcomes.
DS/ML (D23): QA-flag precision & override rate (automated vs human), inter-reviewer Cohen's κ,
failure-reason taxonomy, token/cost efficiency, and a labeled-dataset export (reviewer edits = a
golden set for eval/fine-tuning). Every rate is reported with its sample size `n`.
"""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path

from config.settings import EVENT_STORE, PRICE_PER_1M_INPUT, PRICE_PER_1M_OUTPUT
from scripts.events import read_events
from scripts.models import Event, QAResult
from scripts.review import item_id


def _day(ts: str) -> str:
    return (ts or "")[:10]


def load(path: str | Path = EVENT_STORE) -> list[Event]:
    return read_events(path)


# --- ops: token cost (D22) -----------------------------------------------------
def token_cost(events: list[Event], *, price_in_1m: float = PRICE_PER_1M_INPUT,
               price_out_1m: float = PRICE_PER_1M_OUTPUT) -> dict:
    usage = [e for e in events if e.type == "llm_usage"]
    tin = sum(e.data.get("input_tokens", 0) for e in usage)
    tout = sum(e.data.get("output_tokens", 0) for e in usage)
    by_day: dict[str, int] = defaultdict(int)
    by_market: dict[str, int] = defaultdict(int)
    by_model: dict[str, int] = defaultdict(int)
    by_component: dict[str, int] = defaultdict(int)
    for e in usage:
        tot = e.data.get("total_tokens") or (e.data.get("input_tokens", 0) + e.data.get("output_tokens", 0))
        by_day[_day(e.ts)] += tot
        by_market[e.market or "?"] += tot
        by_model[e.data.get("model") or "default"] += tot
        by_component[e.data.get("component") or "?"] += tot
    est_cost = tin / 1_000_000 * price_in_1m + tout / 1_000_000 * price_out_1m
    return {
        "calls": len(usage), "input_tokens": tin, "output_tokens": tout,
        "total_tokens": tin + tout, "est_cost_usd": round(est_cost, 4),
        "by_day": dict(by_day), "by_market": dict(by_market),
        "by_model": dict(by_model), "by_component": dict(by_component),
    }


# --- ops: QA trend + failure taxonomy (D22/D23) --------------------------------
def _qa_reasons(qa: QAResult) -> list[str]:
    reasons = []
    if not qa.language_ok:
        reasons.append("language")
    if not qa.forbidden_ok:
        reasons.append("forbidden")
    if not qa.guardrail_ok:
        reasons.extend(f"guardrail:{c}" for c in (qa.guardrail_categories or ["?"]))
    if not qa.must_ok:
        reasons.append("must")
    if not qa.format_ok:
        reasons.append("format")
    if not qa.regression_ok:
        reasons.append("regression")
    return reasons


def qa_over_time(events: list[Event]) -> dict:
    qas = [QAResult.model_validate(e.data) for e in events if e.type == "qa_result"]
    per_day_total: dict[str, int] = defaultdict(int)
    per_day_pass: dict[str, int] = defaultdict(int)
    taxonomy: Counter = Counter()
    for e, qa in zip((e for e in events if e.type == "qa_result"), qas):
        d = _day(e.ts)
        per_day_total[d] += 1
        per_day_pass[d] += int(qa.passed)
        if not qa.passed:
            taxonomy.update(_qa_reasons(qa))
    n = len(qas)
    return {
        "n": n,
        "pass_rate": round(sum(q.passed for q in qas) / n, 4) if n else None,
        "pass_rate_by_day": {d: round(per_day_pass[d] / per_day_total[d], 4) for d in per_day_total},
        "failure_taxonomy": dict(taxonomy.most_common()),
    }


# --- ops: feedback (D22) -------------------------------------------------------
def feedback_stats(events: list[Event]) -> dict:
    fb = [e for e in events if e.type == "user_feedback"]
    up = sum(1 for e in fb if e.data.get("rating") == "up")
    down = sum(1 for e in fb if e.data.get("rating") == "down")
    by_market: dict[str, dict] = defaultdict(lambda: {"up": 0, "down": 0})
    for e in fb:
        by_market[e.market or "?"][e.data.get("rating", "?")] = \
            by_market[e.market or "?"].get(e.data.get("rating", "?"), 0) + 1
    return {"n": len(fb), "up": up, "down": down,
            "up_ratio": round(up / (up + down), 4) if (up + down) else None,
            "by_market": {k: dict(v) for k, v in by_market.items()}}


# --- DS/ML: review outcomes, flag precision, override rate (D23) ---------------
def review_stats(events: list[Event]) -> dict:
    revs = [e for e in events if e.type == "review_decision"]
    counts = Counter(e.data.get("decision") for e in revs)
    n = len(revs)
    agreed = counts.get("reject", 0) + counts.get("edit", 0)   # human agreed the flag was warranted
    by_reviewer = Counter(e.data.get("reviewer") for e in revs)
    return {
        "n": n,
        "approve": counts.get("approve", 0),
        "reject": counts.get("reject", 0),
        "edit": counts.get("edit", 0),
        # of items the QA gate flagged, how often the human agreed it was a real problem:
        "flag_precision": round(agreed / n, 4) if n else None,
        # false-positive rate of the automated gate (human overturned the flag):
        "override_rate": round(counts.get("approve", 0) / n, 4) if n else None,
        "by_reviewer": dict(by_reviewer),
    }


# --- DS/ML: inter-reviewer agreement (Cohen's kappa) (D23) ---------------------
def cohen_kappa(pairs: list[tuple[int, int]]) -> float | None:
    """Cohen's kappa for paired binary labels. None if undefined (no pairs)."""
    n = len(pairs)
    if n == 0:
        return None
    po = sum(1 for a, b in pairs if a == b) / n
    pa1 = sum(a for a, _ in pairs) / n
    pb1 = sum(b for _, b in pairs) / n
    pe = pa1 * pb1 + (1 - pa1) * (1 - pb1)
    if pe == 1:
        return 1.0 if po == 1 else 0.0
    return round((po - pe) / (1 - pe), 4)


def inter_reviewer_agreement(events: list[Event]) -> dict:
    """Agreement between reviewers who reviewed the same item (approve=0 vs reject/edit=1)."""
    by_item: dict[str, dict[str, int]] = defaultdict(dict)
    for e in (e for e in events if e.type == "review_decision"):
        iid, reviewer = e.data.get("item_id"), e.data.get("reviewer")
        if iid and reviewer:
            by_item[iid][reviewer] = 0 if e.data.get("decision") == "approve" else 1
    pairs: list[tuple[int, int]] = []
    multi = 0
    for labels in by_item.values():
        if len(labels) >= 2:
            multi += 1
            for r1, r2 in combinations(sorted(labels), 2):
                pairs.append((labels[r1], labels[r2]))
    return {
        "items_multi_reviewed": multi,
        "n_pairs": len(pairs),
        "raw_agreement": round(sum(1 for a, b in pairs if a == b) / len(pairs), 4) if pairs else None,
        "cohen_kappa": cohen_kappa(pairs),
    }


# --- DS/ML: labeled-dataset export (D23) ---------------------------------------
def labeled_dataset(events: list[Event]) -> list[dict]:
    """Join review decisions back to their QA result → a supervised dataset row per reviewed item.

    Row: {item_id, market, intent, response, reasons, decision, corrected_text}. `edit` rows carry a
    human-written target (corrected_text) — a golden set for eval / fine-tuning a quality/moderation model.
    """
    qa_by_id: dict[str, QAResult] = {}
    for e in (e for e in events if e.type == "qa_result"):
        qa = QAResult.model_validate(e.data)
        qa_by_id[item_id(qa.market, qa.intent, qa.response)] = qa
    rows: list[dict] = []
    for e in (e for e in events if e.type == "review_decision"):
        iid = e.data.get("item_id")
        qa = qa_by_id.get(iid)
        rows.append({
            "item_id": iid,
            "market": e.market or (qa.market if qa else None),
            "intent": e.intent or (qa.intent if qa else None),
            "response": qa.response if qa else None,
            "reasons": e.data.get("reasons", []),
            "decision": e.data.get("decision"),
            "corrected_text": e.data.get("corrected_text"),
        })
    return rows


def export_labeled_dataset(events: list[Event], path: str | Path) -> Path:
    rows = labeled_dataset(events)
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    return p


# --- DS/ML: cost efficiency (D23) ----------------------------------------------
def cost_efficiency(events: list[Event]) -> dict:
    tc = token_cost(events)
    qa = qa_over_time(events)
    n_cases = qa["n"]
    passed = round((qa["pass_rate"] or 0) * n_cases) if n_cases else 0
    return {
        "tokens_per_case": round(tc["total_tokens"] / n_cases, 1) if n_cases else None,
        "tokens_per_passed_case": round(tc["total_tokens"] / passed, 1) if passed else None,
        "est_cost_usd": tc["est_cost_usd"],
        "n_cases": n_cases,
    }


def summary(events: list[Event]) -> dict:
    """Everything the dashboard/CLI needs, in one call."""
    return {
        "token_cost": token_cost(events),
        "qa": qa_over_time(events),
        "feedback": feedback_stats(events),
        "review": review_stats(events),
        "agreement": inter_reviewer_agreement(events),
        "cost_efficiency": cost_efficiency(events),
        "labeled_rows": len(labeled_dataset(events)),
    }
