"""Human-in-the-loop Inspector review (D20) — the other half of the feedback loop (D21).

Failed/uncertain QA cases become a prioritised queue for a human reviewer who approves, rejects, or
edits each. Grounded in the multi-agent-failure research: automated sign-off alone is unreliable, and
an Inspector recovers most errors. Non-English cases are prioritised (XSAFETY: non-English is riskier).

Pure logic here; the Streamlit UI (`app/reviewer_app.py`) is a thin layer over these functions.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

from config.settings import EVENT_STORE
from scripts.events import append_event, read_events
from scripts.logger import get_logger
from scripts.models import Event, QAResult, ReviewItem
from scripts.util import iso_now

logger = get_logger("review")

_DECISIONS = {"approve", "reject", "edit"}
# Severity weight per failed check (safety-relevant checks weigh most).
_SEVERITY = {"guardrail": 3, "forbidden": 3, "language": 2, "must": 1, "format": 1, "regression": 1}


def item_id(market: str, intent: str, response: str) -> str:
    return hashlib.sha256(f"{market}|{intent}|{response}".encode("utf-8")).hexdigest()[:12]


def _is_non_english_market(market: str) -> bool:
    """XSAFETY: markets whose language isn't English need extra review scrutiny."""
    return market.split("-")[0].lower() != "en"


def _reasons(qa: QAResult) -> list[str]:
    reasons: list[str] = []
    if not qa.language_ok:
        reasons.append("language")
    if not qa.forbidden_ok:
        reasons.append("forbidden")
    if not qa.guardrail_ok:
        reasons.append("guardrail:" + ",".join(qa.guardrail_categories))
    if not qa.must_ok:
        reasons.append("must")
    if not qa.format_ok:
        reasons.append("format")
    if not qa.regression_ok:
        reasons.append("regression")
    return reasons


def build_queue(qa_results: list[QAResult]) -> list[ReviewItem]:
    """Turn failed QA results into a priority-sorted review queue (highest priority first)."""
    items: list[ReviewItem] = []
    for qa in qa_results:
        if qa.passed:
            continue
        reasons = _reasons(qa)
        severity = sum(_SEVERITY.get(r.split(":")[0], 1) for r in reasons)
        # Severity dominates; non-English market is a tiebreaker (XSAFETY). severity*10 + {0,1}.
        priority = severity * 10 + (1 if _is_non_english_market(qa.market) else 0)
        items.append(ReviewItem(
            id=item_id(qa.market, qa.intent, qa.response), market=qa.market, intent=qa.intent,
            response=qa.response, reasons=reasons, priority=priority,
            detected_language=qa.detected_language,
        ))
    items.sort(key=lambda i: i.priority, reverse=True)
    return items


def record_qa_results(qa_results: list[QAResult], *, ts: str | None = None,
                      path: str | Path = EVENT_STORE) -> None:
    """Persist QA results as `qa_result` events so a reviewer/analytics can consume them later."""
    stamp = ts or iso_now()
    for qa in qa_results:
        append_event(Event(type="qa_result", ts=stamp, market=qa.market, intent=qa.intent,
                           data=qa.model_dump()), path)


def reviewed_ids(path: str | Path = EVENT_STORE) -> set[str]:
    return {ev.data.get("item_id") for ev in read_events(path, type="review_decision")}


def pending(queue: list[ReviewItem], path: str | Path = EVENT_STORE) -> list[ReviewItem]:
    """Filter a queue down to items with no review decision yet."""
    done = reviewed_ids(path)
    return [i for i in queue if i.id not in done]


def queue_from_store(path: str | Path = EVENT_STORE) -> list[ReviewItem]:
    """Rebuild the pending review queue from recorded `qa_result` events."""
    qa_results = [QAResult.model_validate(ev.data) for ev in read_events(path, type="qa_result")]
    return pending(build_queue(qa_results), path)


def submit_review(
    item: ReviewItem,
    decision: str,
    *,
    reviewer: str,
    corrected_text: str | None = None,
    ts: str | None = None,
    path: str | Path = EVENT_STORE,
) -> Event:
    """Record an Inspector decision. `edit` requires `corrected_text`."""
    if decision not in _DECISIONS:
        raise ValueError(f"decision must be one of {_DECISIONS}, got {decision!r}")
    if decision == "edit" and not (corrected_text and corrected_text.strip()):
        raise ValueError("edit decision requires corrected_text")
    ev = Event(
        type="review_decision", ts=ts or iso_now(), market=item.market, intent=item.intent,
        data={"item_id": item.id, "decision": decision, "reviewer": reviewer,
              "corrected_text": corrected_text, "reasons": item.reasons},
    )
    append_event(ev, path)
    logger.info("review %s by %s on %s/%s", decision, reviewer, item.market, item.intent)
    return ev
