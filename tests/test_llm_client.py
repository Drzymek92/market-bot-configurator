"""M7 — token-usage capture in the LLM client (D22). No network: fake the langchain response."""
from __future__ import annotations

from scripts.llm_client import _emit_usage


class _Resp:
    def __init__(self, usage):
        self.usage_metadata = usage


def test_emit_usage_reports_tokens():
    seen = {}
    _emit_usage(_Resp({"input_tokens": 12, "output_tokens": 8, "total_tokens": 20}), seen.update)
    assert seen == {"input_tokens": 12, "output_tokens": 8, "total_tokens": 20}


def test_emit_usage_handles_missing_metadata():
    seen = {}
    _emit_usage(_Resp(None), seen.update)
    assert seen == {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}


def test_emit_usage_noop_without_sink():
    _emit_usage(_Resp({"total_tokens": 5}), None)   # must not raise
