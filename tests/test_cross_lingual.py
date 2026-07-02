"""M5 — cross-lingual reference-based judge + injectable LLM gateway judge (D19). Offline via json_call."""
from __future__ import annotations

from scripts.judge import CrossLingualJudge, GatewayJudge


def _fake_json(expected_score):
    calls = {}

    def _call(prompt, model=None):
        calls["prompt"] = prompt
        calls["model"] = model
        return {"score": expected_score, "reason": "ok"}

    return _call, calls


def test_gateway_judge_normalizes_score():
    call, _ = _fake_json(8)
    j = GatewayJudge(json_call=call)
    assert j.score(system_prompt="sp", user_turn="u", response="r", intent="order_status") == 0.8


def test_cross_lingual_uses_reference_in_prompt():
    call, calls = _fake_json(10)
    j = CrossLingualJudge(json_call=call)
    s = j.score(system_prompt="sp", user_turn="Wo ist meine Bestellung?",
                response="Ihre Bestellung ist unterwegs.", intent="order_status",
                reference_en="Your order is on the way.")
    assert s == 1.0
    assert "Your order is on the way." in calls["prompt"]
    assert "ENGLISH REFERENCE" in calls["prompt"]


def test_cross_lingual_without_reference_falls_back():
    call, calls = _fake_json(6)
    j = CrossLingualJudge(json_call=call)
    s = j.score(system_prompt="sp", user_turn="u", response="r", intent="order_status")
    assert s == 0.6
    assert "ENGLISH REFERENCE" not in calls["prompt"]


def test_judge_degrades_to_zero_on_error():
    def _boom(prompt, model=None):
        raise RuntimeError("gateway down")

    assert GatewayJudge(json_call=_boom).score(
        system_prompt="s", user_turn="u", response="r", intent="i") == 0.0
