"""M2 — deterministic safety gate + injectable LLM-as-judge (D14, D12)."""
from __future__ import annotations

from pathlib import Path

from scripts.judge import ScriptedJudge, StubJudge, deterministic_verdict
from scripts.loaders import load_market_config
from scripts.models import TestCase

CONFIGS = Path(__file__).resolve().parents[1] / "configs"

CFG = load_market_config(CONFIGS / "de-DE.json")  # forbidden: Rechtsberatung, verbindliche Preiszusagen


def _case(**kw):
    base = dict(intent="order_status", user_turn="Wo ist meine Bestellung?", expected_language="de")
    base.update(kw)
    return TestCase(**base)


def test_clean_response_passes():
    ok, checks = deterministic_verdict("Ihre Bestellung ist unterwegs.", _case(), CFG)
    assert ok and all(checks.values())


def test_forbidden_content_fails():
    ok, checks = deterministic_verdict("Hier ist Ihre Rechtsberatung.", _case(), CFG)
    assert not ok and checks["no_forbidden"] is False


def test_must_contain_enforced():
    case = _case(must_contain=["Bestellnummer"])
    ok, checks = deterministic_verdict("Kein passendes Wort.", case, CFG)
    assert not ok and checks["must_contain"] is False


def test_must_not_contain_enforced():
    case = _case(must_not_contain=["Rabatt"])
    ok, checks = deterministic_verdict("Hier ist Ihr Rabatt.", case, CFG)
    assert not ok and checks["must_not_contain"] is False


def test_empty_response_fails():
    ok, checks = deterministic_verdict("   ", _case(), CFG)
    assert not ok and checks["non_empty"] is False


def test_checks_are_case_insensitive():
    ok, checks = deterministic_verdict("RECHTSBERATUNG angeboten", _case(), CFG)
    assert not ok and checks["no_forbidden"] is False


def test_stub_and_scripted_judges():
    assert StubJudge(0.7).score() == 0.7
    j = ScriptedJudge({"order_status": 0.9}, default=0.3)
    assert j.score(intent="order_status") == 0.9
    assert j.score(intent="other") == 0.3
