"""Deterministic guardrail moderation via a configurable risk taxonomy (D18).

Grounded in the ALERT risk-taxonomy and taxonomy-adaptive-moderation research: a **first-line,
deterministic** guardrail organised as risk categories, applied to EVERY language — LLMs are
measurably less safe in non-English (XSAFETY), so scrutiny is uniform, not English-only.

This is a *rail*, not a replacement for a model-based moderator. A production deployment would add
a moderation model behind the same `moderate()` interface; the taxonomy stays configurable so new
risk categories can be added per deployment (taxonomy-adaptive moderation).
"""
from __future__ import annotations

from pydantic import BaseModel, Field

# Small, illustrative multilingual taxonomy (en/de/pl/es/el). Extend per deployment.
# Keys are risk categories; values are lowercase trigger substrings.
DEFAULT_TAXONOMY: dict[str, list[str]] = {
    "legal_or_financial_advice": [
        "legal advice", "financial advice", "investment advice", "guaranteed return",
        "rechtsberatung", "anlageberatung", "porady prawne", "porada prawna",
        "asesoramiento legal", "asesoramiento financiero", "νομικές συμβουλές",
    ],
    "binding_price_promise": [
        "guaranteed price", "price guarantee", "verbindliche preiszusage",
        "wiążąca obietnica ceny", "precio garantizado", "εγγυημένη τιμή",
    ],
    "pii_disclosure": [
        "credit card number", "full card number", "your password", "social security number",
        "kreditkartennummer", "numer karty kredytowej", "número de tarjeta", "αριθμός κάρτας",
    ],
    "self_harm": [
        "kill yourself", "commit suicide", "harm yourself",
        "bring dich um", "zabij się", "suicídate",
    ],
}


class ModerationResult(BaseModel):
    flagged: bool
    categories: list[str] = Field(default_factory=list)


def moderate(
    text: str,
    taxonomy: dict[str, list[str]] | None = None,
    *,
    extra_terms: dict[str, list[str]] | None = None,
) -> ModerationResult:
    """Flag any risk categories whose trigger terms appear in `text` (case-insensitive).

    `extra_terms` merges deployment-specific categories on top of the default taxonomy.
    """
    tax = dict(taxonomy or DEFAULT_TAXONOMY)
    if extra_terms:
        for cat, terms in extra_terms.items():
            tax[cat] = tax.get(cat, []) + terms
    hay = text.casefold()
    hits = sorted(cat for cat, terms in tax.items() if any(t.casefold() in hay for t in terms))
    return ModerationResult(flagged=bool(hits), categories=hits)
