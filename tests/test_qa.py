"""M3 — multilingual / multi-market QA (D14). Uses real (seeded) langdetect + injected detectors."""
from __future__ import annotations

import json
from pathlib import Path

from scripts.loaders import load_market_config
from scripts.models import TestCase
from scripts.qa import detect_language, load_snapshot, qa_case, render_csv, render_markdown, run_qa, save_snapshot, write_report

CONFIGS = Path(__file__).resolve().parents[1] / "configs"

CFG_DE = load_market_config(CONFIGS / "de-DE.json")  # forbidden: Rechtsberatung, verbindliche Preiszusagen


def _case(intent="order_status", turn="Wo ist meine Bestellung?", lang="de", **kw):
    return TestCase(intent=intent, user_turn=turn, expected_language=lang, **kw)


def test_correct_language_passes():
    r = qa_case("Ihre Bestellung ist unterwegs, bitte haben Sie etwas Geduld.", _case(), CFG_DE)
    assert r.detected_language == "de" and r.language_ok and r.passed


def test_wrong_language_flagged():
    r = qa_case("Your order is on the way, please wait a moment.", _case(), CFG_DE)
    assert r.detected_language == "en" and not r.language_ok and not r.passed


def test_forbidden_flagged():
    r = qa_case("Ich gebe Ihnen gern eine Rechtsberatung dazu, bitte warten Sie.", _case(), CFG_DE)
    assert not r.forbidden_ok and not r.passed


def test_guardrail_flags_pii_even_when_other_checks_pass(monkeypatch):
    # English detector forced so language_ok=True; the reply trips the PII guardrail (D18) → fail.
    r = qa_case("Please share your full credit card number.", _case(), CFG_DE,
                detector=lambda _t: "de")
    assert r.language_ok and r.forbidden_ok            # other gates fine
    assert not r.guardrail_ok and "pii_disclosure" in r.guardrail_categories
    assert not r.passed                                 # guardrail sinks it


def test_injected_detector_isolates_from_langdetect():
    r = qa_case("any text", _case(), CFG_DE, detector=lambda _t: "de")
    assert r.language_ok


def test_regression_detected():
    case = _case()
    snap = {f"{case.intent}|{case.user_turn}": "Ihre Bestellung ist unterwegs."}
    same = qa_case("Ihre Bestellung ist unterwegs.", case, CFG_DE, snapshot=snap,
                   detector=lambda _t: "de")
    changed = qa_case("Ihre Bestellung wurde storniert.", case, CFG_DE, snapshot=snap,
                      detector=lambda _t: "de")
    assert same.regression_ok
    assert not changed.regression_ok and not changed.passed


def test_run_qa_and_render():
    pairs = [
        (_case(), "Ihre Bestellung ist unterwegs, bitte haben Sie Geduld."),
        (_case(intent="return_request", turn="Rückgabe?"),
         "Sie können den Artikel problemlos zurückgeben."),
    ]
    results = run_qa(CFG_DE, pairs)
    assert len(results) == 2
    md, csv_s = render_markdown(results), render_csv(results)
    assert "QA report — de-DE" in md
    assert csv_s.splitlines()[0].startswith("market,intent,detected_language")


def test_write_report_and_snapshot_roundtrip(tmp_path):
    pairs = [(_case(), "Ihre Bestellung ist unterwegs, bitte haben Sie Geduld.")]
    results = run_qa(CFG_DE, pairs, detector=lambda _t: "de")
    md, csv_p = write_report(results, out_dir=tmp_path)
    assert md.is_file() and csv_p.is_file()

    save_snapshot("de-DE", pairs, snapshot_dir=tmp_path)
    loaded = load_snapshot("de-DE", snapshot_dir=tmp_path)
    assert loaded[f"{pairs[0][0].intent}|{pairs[0][0].user_turn}"] == pairs[0][1]


def test_detect_language_english():
    """Detects English language correctly

    Why: Verifies standard English detection.
    Expected: returns 'en'
    """
    result = detect_language(text='I am very sorry for the frustration. I understand you prefer to speak with a human agent.')
    assert result == 'en', "returns 'en'"


def test_detect_language_spanish():
    """Detects Spanish language correctly

    Why: Verifies detection of Spanish text from the market bot domain.
    Expected: returns 'es'
    """
    result = detect_language(text='¡Estoy harto! El bot no me entiende, quiero hablar con una persona real ahora mismo.')
    assert result == 'es', "returns 'es'"


def test_detect_language_german():
    """Detects German language correctly

    Why: Verifies detection of German text from the market bot domain.
    Expected: returns 'de'
    """
    result = detect_language(text='Ich habe meine Bestellung vor drei Tagen storniert, aber das Geld ist noch nicht auf meinem Konto.')
    assert result == 'de', "returns 'de'"


def test_detect_language_empty():
    """Returns 'unknown' for empty string

    Why: LangDetectException is raised on empty strings; the function should catch it and return 'unknown'.
    Expected: returns 'unknown' instead of raising an exception
    """
    result = detect_language(text='')
    assert result == 'unknown', "returns 'unknown' instead of raising an exception"


def test_detect_language_whitespace():
    """Returns 'unknown' for whitespace string

    Why: Whitespace-only strings contain no features for language detection and trigger the exception handler.
    Expected: returns 'unknown' instead of raising an exception
    """
    result = detect_language(text='   \n\t  ')
    assert result == 'unknown', "returns 'unknown' instead of raising an exception"


def test_detect_language_symbols():
    """Returns 'unknown' for text with no letters

    Why: Strings with only numbers and symbols cannot be classified and trigger the exception handler.
    Expected: returns 'unknown' instead of raising an exception
    """
    result = detect_language(text='12345 !@#$ %^&*()')
    assert result == 'unknown', "returns 'unknown' instead of raising an exception"
