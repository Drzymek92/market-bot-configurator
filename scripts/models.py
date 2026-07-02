"""Config data contracts (D10). Validated on load; the store round-trips these as JSON bodies.

Kept deliberately small for M0 — the config store's contract. Prompt-eval (PromptVariant/TestCase)
and QA (QAResult) models arrive with their milestones (M2/M3).
"""
from __future__ import annotations

import re

from pydantic import BaseModel, Field, field_validator

_LOCALE_RE = re.compile(r"^[a-z]{2}-[A-Z]{2}$")  # e.g. de-DE, pl-PL


class PromptRecord(BaseModel):
    """A versioned prompt template for one intent (single-table SK = PROMPT#<intent>#<variant>)."""

    intent: str
    template: str
    variant: str = "v1"
    version: str = "v1"

    @field_validator("intent", "template")
    @classmethod
    def _non_empty(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("must be non-empty")
        return v


class TestCase(BaseModel):
    """One conversational test turn (CSV corpus row). Feeds prompt-lab (M2) / QA (M3)."""

    __test__ = False  # not a pytest test class despite the name

    intent: str
    user_turn: str
    expected_language: str
    must_contain: list[str] = Field(default_factory=list)
    must_not_contain: list[str] = Field(default_factory=list)
    reference_en: str | None = None  # English reference answer for cross-lingual scoring (D19)

    @field_validator("intent", "user_turn", "expected_language")
    @classmethod
    def _non_empty(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("must be non-empty")
        return v


class RuntimeBundle(BaseModel):
    """The deployable artifact `deploy` emits for one market — a resolved, checksummed config.

    The `system_prompt` is assembled deterministically from the config (D12: the LLM never writes
    its own operating instructions). `checksum` is over the content only, for reproducible deploys.
    """

    locale: str
    language: str
    language_group: str
    version: str
    greeting: str
    system_prompt: str
    intents: list[str] = Field(default_factory=list)
    disclaimers: list[str] = Field(default_factory=list)
    forbidden: list[str] = Field(default_factory=list)
    escalation_rules: list[str] = Field(default_factory=list)
    prompt_ref: str | None = None
    checksum: str = ""


class EvalResult(BaseModel):
    """Scoring of one bot response against one test case (M2)."""

    intent: str
    response: str
    deterministic_passed: bool
    checks: dict[str, bool] = Field(default_factory=dict)
    quality: float = 0.0            # 0.0–1.0 (LLM-as-judge; 0.0 if deterministic gate failed)


class PromptScore(BaseModel):
    """Aggregate score for a prompt variant across a corpus (M2)."""

    label: str
    n_cases: int
    det_pass_rate: float            # fraction passing the deterministic safety gate (D14)
    mean_quality: float             # mean judge quality over all cases
    llm_calls: int                  # cost proxy (responder + judge calls)


class QAResult(BaseModel):
    """Per-response multilingual QA outcome (M3, D14)."""

    market: str
    intent: str
    detected_language: str
    language_ok: bool
    forbidden_ok: bool
    format_ok: bool
    must_ok: bool                   # must_contain + must_not_contain
    regression_ok: bool
    guardrail_ok: bool = True       # risk-taxonomy moderation (D18)
    guardrail_categories: list[str] = Field(default_factory=list)
    passed: bool
    response: str


class PromotionDecision(BaseModel):
    """Whether a candidate prompt beats the baseline enough to ship (D13)."""

    promoted: bool
    quality_delta: float
    reasons: list[str] = Field(default_factory=list)


class Event(BaseModel):
    """One record in the append-only event store (D21, D22).

    `type` ∈ {qa_result, user_feedback, review_decision, llm_usage}. `data` carries the type-specific
    payload (kept a free dict so the store schema is additive, not migration-bound).
    """

    type: str
    ts: str
    market: str | None = None
    intent: str | None = None
    data: dict = Field(default_factory=dict)


class ReviewItem(BaseModel):
    """A case queued for human (Inspector) review (D20). Higher `priority` = more urgent."""

    id: str
    market: str
    intent: str
    response: str
    reasons: list[str] = Field(default_factory=list)
    priority: int = 0
    detected_language: str = ""


class MarketConfig(BaseModel):
    """Per-market chatbot behaviour — data, not code (D10). One record per (locale, version)."""

    locale: str                         # BCP-47-ish, e.g. "de-DE"
    language: str                       # ISO-639-1, e.g. "de"
    language_group: str                 # e.g. "Germanic" | "Slavic" | "Latin" | "Greek"
    greeting: str
    version: str = "v1"
    status: str = "draft"               # draft | active
    intents: list[str] = Field(default_factory=list)
    disclaimers: list[str] = Field(default_factory=list)
    forbidden: list[str] = Field(default_factory=list)
    escalation_rules: list[str] = Field(default_factory=list)
    prompt_ref: str | None = None

    @field_validator("locale")
    @classmethod
    def _valid_locale(cls, v: str) -> str:
        if not _LOCALE_RE.match(v):
            raise ValueError(f"locale must look like 'de-DE', got {v!r}")
        return v

    @field_validator("language", "language_group", "greeting")
    @classmethod
    def _non_empty(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("must be non-empty")
        return v

    @field_validator("status")
    @classmethod
    def _valid_status(cls, v: str) -> str:
        if v not in {"draft", "active"}:
            raise ValueError(f"status must be 'draft' or 'active', got {v!r}")
        return v
