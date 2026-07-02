"""Multilingual / multi-market QA (M3, D14).

For each (test case, bot response) pair in a market, run deterministic checks and emit a `QAResult`:

- **language_ok** — the response is actually in the market's expected language (langdetect, seeded
  for determinism). This is the multilingual-deployment check the offer centres on.
- **forbidden_ok / must_ok** — reuse the deterministic gate (forbidden content, must/ must-not).
- **format_ok** — non-empty and within a sane length cap.
- **regression_ok** — the response matches a stored snapshot (or there's no snapshot yet). Catches a
  config/prompt change silently altering a market's answers.

All checks are code (D14) — no LLM. Language detection is injectable so tests don't hinge on
detector accuracy. Reports render to Markdown + CSV.
"""
from __future__ import annotations

import csv
import io
import json
from pathlib import Path
from typing import Callable

from langdetect import DetectorFactory, LangDetectException, detect

from config.settings import QA_MAX_RESPONSE_CHARS, QA_SNAPSHOT_DIR
from scripts.guardrails import moderate
from scripts.judge import deterministic_verdict
from scripts.logger import get_logger
from scripts.models import MarketConfig, QAResult, TestCase
from scripts.util import atomic_write, output_path

logger = get_logger("qa")

DetectorFactory.seed = 0  # deterministic langdetect (D14) — otherwise results vary run-to-run

Detector = Callable[[str], str]


def detect_language(text: str) -> str:
    """Best-effort ISO-639-1 language code; 'unknown' on failure (e.g. too short)."""
    try:
        return detect(text)
    except LangDetectException:
        return "unknown"


def _snapshot_key(case: TestCase) -> str:
    return f"{case.intent}|{case.user_turn}"


def qa_case(
    response: str,
    case: TestCase,
    cfg: MarketConfig,
    *,
    snapshot: dict[str, str] | None = None,
    detector: Detector = detect_language,
) -> QAResult:
    """Score one response against one test case for a market."""
    _, checks = deterministic_verdict(response, case, cfg)
    detected = detector(response)
    expected = case.expected_language or cfg.language
    language_ok = detected == expected
    format_ok = checks["non_empty"] and len(response) <= QA_MAX_RESPONSE_CHARS
    must_ok = checks["must_contain"] and checks["must_not_contain"]
    forbidden_ok = checks["no_forbidden"]
    mod = moderate(response)  # risk-taxonomy guardrail, all languages (D18)
    guardrail_ok = not mod.flagged
    if snapshot is not None and _snapshot_key(case) in snapshot:
        regression_ok = snapshot[_snapshot_key(case)] == response
    else:
        regression_ok = True  # no prior snapshot → nothing to regress against
    passed = (language_ok and format_ok and must_ok and forbidden_ok
              and regression_ok and guardrail_ok)
    return QAResult(
        market=cfg.locale, intent=case.intent, detected_language=detected,
        language_ok=language_ok, forbidden_ok=forbidden_ok, format_ok=format_ok,
        must_ok=must_ok, regression_ok=regression_ok, guardrail_ok=guardrail_ok,
        guardrail_categories=mod.categories, passed=passed, response=response,
    )


def run_qa(
    cfg: MarketConfig,
    pairs: list[tuple[TestCase, str]],
    *,
    snapshot: dict[str, str] | None = None,
    detector: Detector = detect_language,
) -> list[QAResult]:
    """QA every (case, response) pair for a market."""
    results = [qa_case(resp, case, cfg, snapshot=snapshot, detector=detector) for case, resp in pairs]
    passed = sum(r.passed for r in results)
    logger.info("QA %s: %d/%d passed", cfg.locale, passed, len(results))
    return results


# --- snapshots -----------------------------------------------------------------
def snapshot_path(locale: str, snapshot_dir: str | Path = QA_SNAPSHOT_DIR) -> Path:
    return Path(snapshot_dir) / f"{locale}.json"


def load_snapshot(locale: str, snapshot_dir: str | Path = QA_SNAPSHOT_DIR) -> dict[str, str]:
    p = snapshot_path(locale, snapshot_dir)
    return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}


def save_snapshot(
    locale: str, pairs: list[tuple[TestCase, str]], snapshot_dir: str | Path = QA_SNAPSHOT_DIR
) -> Path:
    """Persist current responses as the regression baseline for a market."""
    data = {_snapshot_key(case): resp for case, resp in pairs}
    p = snapshot_path(locale, snapshot_dir)
    atomic_write(p, json.dumps(data, ensure_ascii=False, indent=2))
    logger.info("snapshot saved: %s (%d cases)", p, len(data))
    return p


# --- reporting -----------------------------------------------------------------
def render_markdown(results: list[QAResult]) -> str:
    if not results:
        return "# QA report\n\n(no cases)\n"
    market = results[0].market
    passed = sum(r.passed for r in results)
    lines = [
        f"# QA report — {market}",
        "",
        f"**{passed}/{len(results)} passed.**",
        "",
        "| intent | lang | lang_ok | forbidden_ok | guardrail_ok | format_ok | must_ok | regression_ok | PASS |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    tick = {True: "✓", False: "✗"}
    for r in results:
        guard = tick[r.guardrail_ok] + (f" ({','.join(r.guardrail_categories)})" if r.guardrail_categories else "")
        lines.append(
            f"| {r.intent} | {r.detected_language} | {tick[r.language_ok]} | "
            f"{tick[r.forbidden_ok]} | {guard} | {tick[r.format_ok]} | {tick[r.must_ok]} | "
            f"{tick[r.regression_ok]} | {tick[r.passed]} |"
        )
    return "\n".join(lines) + "\n"


def render_csv(results: list[QAResult]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["market", "intent", "detected_language", "language_ok", "forbidden_ok",
                "guardrail_ok", "guardrail_categories", "format_ok", "must_ok",
                "regression_ok", "passed"])
    for r in results:
        w.writerow([r.market, r.intent, r.detected_language, r.language_ok, r.forbidden_ok,
                    r.guardrail_ok, "|".join(r.guardrail_categories), r.format_ok, r.must_ok,
                    r.regression_ok, r.passed])
    return buf.getvalue()


def write_report(results: list[QAResult], out_dir: str | Path = "scripts/outputs") -> tuple[Path, Path]:
    """Write the Markdown + CSV QA report; return both paths."""
    market = results[0].market if results else "empty"
    md = atomic_write(output_path(f"qa_report_{market}", "md", out_dir=out_dir), render_markdown(results))
    csv_p = atomic_write(output_path(f"qa_report_{market}", "csv", out_dir=out_dir), render_csv(results))
    logger.info("QA report written: %s , %s", md, csv_p)
    return md, csv_p
