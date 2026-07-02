"""Non-secret runtime parameters (CFG). Precedence: env > default (CLI added in main.py at M4).

Secrets (AWS keys, LLM_API_KEY) stay in the environment / config/.env — never here.
"""
from __future__ import annotations

import os

# --- AWS / DynamoDB (D11) ---
AWS_REGION: str = os.getenv("AWS_REGION", "eu-central-1")
DDB_TABLE: str = os.getenv("MBC_DDB_TABLE", "market_bot_config")
S3_BUCKET: str = os.getenv("MBC_S3_BUCKET", "market-bot-assets")

# GSI that lets us query every market in a language group ("all Slavic-group markets").
GSI_NAME: str = "by_language_group"

# --- LLM call reliability (fail-safe): bound every gateway call so a stalled connection can't hang
# a live run. `timeout` caps a single request; `max_retries` retries transient failures. Env-overridable.
LLM_TIMEOUT_S: float = float(os.getenv("MBC_LLM_TIMEOUT_S", "30"))
LLM_MAX_RETRIES: int = int(os.getenv("MBC_LLM_MAX_RETRIES", "2"))

# --- QA (M3) ---
QA_MAX_RESPONSE_CHARS: int = int(os.getenv("MBC_QA_MAX_RESPONSE_CHARS", "2000"))
QA_SNAPSHOT_DIR: str = os.getenv("MBC_QA_SNAPSHOT_DIR", "data/qa_snapshots")

# --- Event store (M6/M7): append-only log of qa_result / user_feedback / review_decision / llm_usage ---
EVENT_STORE: str = os.getenv("MBC_EVENT_STORE", "data/events.jsonl")

# --- Token pricing (M7): USD per 1M tokens. DEPLOYMENT-SPECIFIC ASSUMPTION, not a real quote —
# tokens are the real metric; cost = tokens x these rates. Override via env for your gateway's pricing.
PRICE_PER_1M_INPUT: float = float(os.getenv("MBC_PRICE_PER_1M_INPUT", "0.15"))
PRICE_PER_1M_OUTPUT: float = float(os.getenv("MBC_PRICE_PER_1M_OUTPUT", "0.60"))
