"""M2 — prompt evaluation loop + promotion gate (D13, D14, D12)."""
from __future__ import annotations

from pathlib import Path

from scripts.judge import StubJudge
from scripts.loaders import load_market_config
from scripts.models import PromptScore, TestCase
from scripts.prompt_lab import ScriptedResponder, evaluate_prompt, promotion_gate

CONFIGS = Path(__file__).resolve().parents[1] / "configs"

CFG = load_market_config(CONFIGS / "de-DE.json")

CORPUS = [
    TestCase(intent="order_status", user_turn="Wo ist meine Bestellung?", expected_language="de"),
    TestCase(intent="return_request", user_turn="Ich möchte zurückgeben.", expected_language="de"),
]


def test_evaluate_all_pass():
    responder = ScriptedResponder({
        "Wo ist meine Bestellung?": "Ihre Bestellung ist unterwegs.",
        "Ich möchte zurückgeben.": "Gerne, so funktioniert die Rückgabe.",
    })
    score, results = evaluate_prompt(CFG, None, CORPUS, responder, StubJudge(0.8))
    assert score.det_pass_rate == 1.0
    assert score.mean_quality == 0.8
    assert score.llm_calls == 4              # 2 responder + 2 judge
    assert all(r.deterministic_passed for r in results)


def test_forbidden_response_fails_gate_and_skips_judge():
    # A high judge score must NOT rescue a policy violation (D12/D14).
    responder = ScriptedResponder({
        "Wo ist meine Bestellung?": "Hier ist Ihre Rechtsberatung.",   # forbidden term
        "Ich möchte zurückgeben.": "Gerne, so funktioniert die Rückgabe.",
    })
    score, results = evaluate_prompt(CFG, None, CORPUS, responder, StubJudge(1.0))
    bad = next(r for r in results if r.intent == "order_status")
    assert bad.deterministic_passed is False and bad.quality == 0.0
    assert score.det_pass_rate == 0.5
    assert score.llm_calls == 3              # 2 responder + 1 judge (skipped for the failed case)


# --- promotion gate ------------------------------------------------------------
def _score(quality: float, pass_rate: float = 1.0, calls: int = 8) -> PromptScore:
    return PromptScore(label="s", n_cases=4, det_pass_rate=pass_rate,
                       mean_quality=quality, llm_calls=calls)


def test_promotes_on_quality_gain():
    d = promotion_gate(_score(0.75), _score(0.60))
    assert d.promoted and abs(d.quality_delta - 0.15) < 1e-9


def test_blocks_on_safety_regression():
    d = promotion_gate(_score(0.90, pass_rate=0.75), _score(0.60, pass_rate=1.0))
    assert not d.promoted and any("safety regressed" in r for r in d.reasons)


def test_blocks_on_insufficient_quality_gain():
    d = promotion_gate(_score(0.605), _score(0.60))  # +0.005 < 0.02 threshold
    assert not d.promoted and any("below threshold" in r for r in d.reasons)


def test_blocks_on_cost_budget():
    d = promotion_gate(_score(0.90, calls=100), _score(0.60), max_llm_calls=10)
    assert not d.promoted and any("exceeds budget" in r for r in d.reasons)
