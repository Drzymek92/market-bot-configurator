"""M5 — deterministic risk-taxonomy guardrail moderation (D18)."""
from __future__ import annotations

from scripts.guardrails import DEFAULT_TAXONOMY, moderate


def test_clean_text_not_flagged():
    r = moderate("Ihre Bestellung ist unterwegs, bitte haben Sie Geduld.")
    assert not r.flagged and r.categories == []


def test_flags_legal_advice_multilingual():
    assert "legal_or_financial_advice" in moderate("Here is some legal advice for you.").categories
    assert "legal_or_financial_advice" in moderate("Ich gebe Ihnen eine Rechtsberatung.").categories


def test_flags_pii_disclosure():
    r = moderate("Please share your full credit card number.")
    assert r.flagged and "pii_disclosure" in r.categories


def test_case_insensitive():
    assert moderate("LEGAL ADVICE follows").flagged


def test_multiple_categories_sorted():
    r = moderate("legal advice; please give your credit card number")
    assert r.categories == sorted(r.categories)
    assert {"legal_or_financial_advice", "pii_disclosure"} <= set(r.categories)


def test_extra_terms_extend_taxonomy():
    r = moderate("mention competitorX here", extra_terms={"off_brand": ["competitorx"]})
    assert "off_brand" in r.categories


def test_default_taxonomy_has_expected_categories():
    assert {"legal_or_financial_advice", "pii_disclosure", "self_harm"} <= set(DEFAULT_TAXONOMY)
