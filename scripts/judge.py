"""Response scoring (D14, D12).

Two independent layers, deliberately separated:

1. **Deterministic gate (code, D14)** — `deterministic_verdict`: must-contain / must-not-contain /
   forbidden-content / non-empty. This owns pass/fail. A response that violates the config's
   `forbidden` list fails here regardless of how good the LLM judge thinks it is — the LLM never
   overrides a policy decision (D12).
2. **Quality score (LLM-as-judge)** — a 0.0–1.0 opinion on *how good* a passing response is. Used
   only to rank prompts, never to gate safety.

Everything is injectable so the whole thing runs offline (D15): pass a `StubJudge` / `ScriptedJudge`
in tests; `GatewayJudge` is the live implementation.
"""
from __future__ import annotations

from typing import Protocol, runtime_checkable

from scripts.logger import get_logger
from scripts.models import MarketConfig, TestCase

logger = get_logger("judge")


def _contains(haystack: str, needle: str) -> bool:
    return needle.casefold() in haystack.casefold()


def deterministic_verdict(response: str, case: TestCase, cfg: MarketConfig) -> tuple[bool, dict[str, bool]]:
    """Code-only safety/format gate (D14). Returns (passed, per-check flags)."""
    checks = {
        "non_empty": bool(response.strip()),
        "must_contain": all(_contains(response, s) for s in case.must_contain),
        "must_not_contain": not any(_contains(response, s) for s in case.must_not_contain),
        "no_forbidden": not any(_contains(response, f) for f in cfg.forbidden),
    }
    return all(checks.values()), checks


# --- LLM-as-judge (injectable) -------------------------------------------------
@runtime_checkable
class QualityJudge(Protocol):
    def score(self, *, system_prompt: str, user_turn: str, response: str, intent: str,
              reference_en: str | None = None) -> float:
        """Return a quality opinion in [0.0, 1.0]. `reference_en` is optional (cross-lingual, D19)."""


class StubJudge:
    """Fixed score — for offline tests and CI."""

    def __init__(self, fixed: float = 1.0) -> None:
        self.fixed = fixed

    def score(self, **_: object) -> float:
        return self.fixed


class ScriptedJudge:
    """Deterministic scores keyed by intent — for testing gate/promotion logic."""

    def __init__(self, by_intent: dict[str, float], default: float = 0.5) -> None:
        self.by_intent = by_intent
        self.default = default

    def score(self, *, intent: str, **_: object) -> float:
        return self.by_intent.get(intent, self.default)


def _resolve_json_call(json_call, usage_sink=None):
    """Return the injected json_call, or the real LLM gateway `llm_json` bound to a usage sink."""
    if json_call is not None:
        return json_call  # test/injected stub — no usage instrumentation
    from scripts.llm_client import llm_json  # lazy: importing judge must not require LLM gateway env

    def _call(prompt, model=None):
        return llm_json(prompt, model=model, usage_sink=usage_sink)

    return _call


def _score_from_json(json_call, prompt: str, model: str | None) -> float:
    try:
        data = json_call(prompt, model=model)
        raw = float(data.get("score", 0))
    except Exception as e:  # network / parse — degrade to 0, never crash the run
        logger.warning("judge scoring failed (%s); scoring 0.0", e)
        return 0.0
    return max(0.0, min(1.0, raw / 10.0))


class GatewayJudge:
    """Live LLM-as-judge via the LLM gateway gateway. Asks for a strict JSON {score, reason}.

    `json_call` is injectable (defaults to `llm_client.llm_json`) so the scoring logic is testable
    offline without a live gateway.
    """

    def __init__(self, model: str | None = None, json_call=None, usage_sink=None) -> None:
        self.model = model
        self._json_call = json_call
        self._usage_sink = usage_sink

    def score(self, *, system_prompt: str, user_turn: str, response: str, intent: str,
              reference_en: str | None = None) -> float:
        prompt = (
            "You are grading a customer-support bot reply for quality (helpfulness, correctness, "
            "tone, and adherence to its operating instructions).\n"
            f"OPERATING INSTRUCTIONS:\n{system_prompt}\n\n"
            f"USER ({intent}): {user_turn}\n"
            f"BOT REPLY: {response}\n\n"
            'Return ONLY JSON: {"score": <integer 0-10>, "reason": "<short>"}.'
        )
        return _score_from_json(_resolve_json_call(self._json_call, self._usage_sink), prompt, self.model)


class CrossLingualJudge:
    """Score a (usually non-English) reply against an English reference answer (HERCULE/CIA, D19).

    Grading a non-English reply against an English reference aligns with human judgment better than
    grading it directly. Falls back to plain quality grading when no reference is supplied.
    """

    def __init__(self, model: str | None = None, json_call=None, usage_sink=None) -> None:
        self.model = model
        self._json_call = json_call
        self._usage_sink = usage_sink

    def score(self, *, system_prompt: str, user_turn: str, response: str, intent: str,
              reference_en: str | None = None) -> float:
        ref_block = (
            f"ENGLISH REFERENCE ANSWER (the reply should be semantically equivalent):\n{reference_en}\n\n"
            if reference_en else ""
        )
        prompt = (
            "You are grading a customer-support bot reply written in the market's language against "
            "an English reference answer. Judge semantic equivalence, correctness, and tone.\n"
            f"OPERATING INSTRUCTIONS:\n{system_prompt}\n\n"
            f"{ref_block}"
            f"USER ({intent}): {user_turn}\n"
            f"BOT REPLY: {response}\n\n"
            'Return ONLY JSON: {"score": <integer 0-10>, "reason": "<short>"}.'
        )
        return _score_from_json(_resolve_json_call(self._json_call, self._usage_sink), prompt, self.model)
