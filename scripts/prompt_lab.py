"""Prompt evaluation + promotion gate (D13, D14, D12).

`evaluate_prompt` runs a prompt variant over a test corpus: for each case it generates a bot reply
(via an injectable Responder), runs the deterministic safety gate (D14), and — only if that gate
passes — asks the judge for a quality score. `promotion_gate` then decides whether a candidate beats
the baseline enough to ship (D13): safety must not regress, quality must improve by a margin, and
cost must stay within budget.

Responder + judge are injectable so the whole loop runs offline (D15).
"""
from __future__ import annotations

from typing import Protocol, runtime_checkable

from scripts.deploy import assemble_system_prompt
from scripts.judge import QualityJudge, deterministic_verdict
from scripts.logger import get_logger
from scripts.models import EvalResult, MarketConfig, PromotionDecision, PromptScore, TestCase

logger = get_logger("prompt_lab")


@runtime_checkable
class Responder(Protocol):
    def respond(self, *, system_prompt: str, user_turn: str) -> str:
        """Generate the bot reply under test."""


class ScriptedResponder:
    """Maps a user turn to a canned reply — for offline tests."""

    def __init__(self, by_turn: dict[str, str], default: str = "") -> None:
        self.by_turn = by_turn
        self.default = default

    def respond(self, *, system_prompt: str, user_turn: str) -> str:
        return self.by_turn.get(user_turn, self.default)


class GatewayResponder:
    """Live bot-under-test via the LLM gateway gateway (system prompt = the deployed instructions)."""

    def __init__(self, model: str | None = None, usage_sink=None) -> None:
        self.model = model
        self._usage_sink = usage_sink

    def respond(self, *, system_prompt: str, user_turn: str) -> str:
        from scripts.llm_client import llm_call  # lazy: importing prompt_lab must not need LLM gateway env

        return llm_call(user_turn, system=system_prompt, model=self.model, usage_sink=self._usage_sink)


def evaluate_prompt(
    cfg: MarketConfig,
    prompt_template: str | None,
    corpus: list[TestCase],
    responder: Responder,
    judge: QualityJudge,
    *,
    label: str = "candidate",
) -> tuple[PromptScore, list[EvalResult]]:
    """Score one prompt variant across the corpus. Deterministic gate first, judge only if it passes."""
    system_prompt = assemble_system_prompt(cfg, prompt_template)
    results: list[EvalResult] = []
    llm_calls = 0
    for case in corpus:
        response = responder.respond(system_prompt=system_prompt, user_turn=case.user_turn)
        llm_calls += 1  # one responder call
        passed, checks = deterministic_verdict(response, case, cfg)
        if passed:
            quality = judge.score(
                system_prompt=system_prompt, user_turn=case.user_turn,
                response=response, intent=case.intent, reference_en=case.reference_en,
            )
            llm_calls += 1  # one judge call (skipped when the safety gate already failed)
        else:
            quality = 0.0
        results.append(EvalResult(
            intent=case.intent, response=response,
            deterministic_passed=passed, checks=checks, quality=quality,
        ))

    n = len(results) or 1
    score = PromptScore(
        label=label,
        n_cases=len(results),
        det_pass_rate=sum(r.deterministic_passed for r in results) / n,
        mean_quality=sum(r.quality for r in results) / n,
        llm_calls=llm_calls,
    )
    logger.info(
        "eval %s: pass_rate=%.2f mean_quality=%.2f llm_calls=%d",
        label, score.det_pass_rate, score.mean_quality, score.llm_calls,
    )
    return score, results


def promotion_gate(
    candidate: PromptScore,
    baseline: PromptScore,
    *,
    min_quality_delta: float = 0.02,
    max_pass_rate_drop: float = 0.0,
    max_llm_calls: int | None = None,
) -> PromotionDecision:
    """Promote a candidate only if safety holds, quality improves by a margin, and cost fits (D13)."""
    reasons: list[str] = []
    promote = True

    if candidate.det_pass_rate < baseline.det_pass_rate - max_pass_rate_drop:
        promote = False
        reasons.append(
            f"safety regressed: pass_rate {candidate.det_pass_rate:.2f} < "
            f"baseline {baseline.det_pass_rate:.2f}"
        )

    quality_delta = candidate.mean_quality - baseline.mean_quality
    if quality_delta < min_quality_delta:
        promote = False
        reasons.append(
            f"quality gain {quality_delta:+.2f} below threshold {min_quality_delta:+.2f}"
        )

    if max_llm_calls is not None and candidate.llm_calls > max_llm_calls:
        promote = False
        reasons.append(f"cost {candidate.llm_calls} calls exceeds budget {max_llm_calls}")

    if promote:
        reasons.append(
            f"promote: quality {quality_delta:+.2f}, safety held at {candidate.det_pass_rate:.2f}"
        )
    return PromotionDecision(promoted=promote, quality_delta=quality_delta, reasons=reasons)
