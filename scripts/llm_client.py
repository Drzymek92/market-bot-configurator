"""LLM connection — the only supported way to call an LLM in this project.

The model is reached through any OpenAI-compatible gateway, configured entirely by env vars
(LLM_BASE_URL / LLM_MODEL / LLM_API_KEY) via langchain_openai.ChatOpenAI. No vendor SDK is called
directly, so swapping gateways is a config change, not a code change.
"""

import os
from pathlib import Path

from langchain_openai import ChatOpenAI
from langchain_core.messages import SystemMessage, HumanMessage
from langchain_core.output_parsers import JsonOutputParser

from config.settings import LLM_MAX_RETRIES, LLM_TIMEOUT_S
from scripts.logger import get_logger

logger = get_logger("llm_client")

DEFAULT_TEMPERATURE = 0.0

# Load env from config/.env if present. dotenv does NOT override vars already set in the
# environment, so an explicitly-exported var still wins.
try:
    from dotenv import load_dotenv

    load_dotenv(Path("config") / ".env")
except Exception:
    pass


def _require(name: str) -> str:
    val = os.environ.get(name)
    if not val:
        raise RuntimeError(
            f"{name} not set. Add it to config/.env (see config/.env.example)."
        )
    return val


def _api_key() -> str:
    key = os.environ.get("LLM_API_KEY") or os.environ.get("OPENAI_API_KEY")
    if not key:
        raise RuntimeError(
            "LLM API key not set. Add LLM_API_KEY to config/.env (see config/.env.example)."
        )
    return key


def get_llm(model: str | None = None, temperature: float = DEFAULT_TEMPERATURE, **kwargs) -> ChatOpenAI:
    # Bound the call so a stalled gateway can't hang a live run (fail-safe). Caller kwargs win.
    kwargs.setdefault("timeout", LLM_TIMEOUT_S)
    kwargs.setdefault("max_retries", LLM_MAX_RETRIES)
    return ChatOpenAI(
        model=model or _require("LLM_MODEL"),
        base_url=_require("LLM_BASE_URL"),
        api_key=_api_key(),
        temperature=temperature,
        **kwargs,
    )


def _emit_usage(resp, usage_sink) -> None:
    """Report token usage (input/output/total) from a langchain response to an optional sink."""
    if usage_sink is None:
        return
    um = getattr(resp, "usage_metadata", None) or {}
    usage_sink({
        "input_tokens": int(um.get("input_tokens", 0) or 0),
        "output_tokens": int(um.get("output_tokens", 0) or 0),
        "total_tokens": int(um.get("total_tokens", 0) or 0),
    })


def llm_call(prompt: str, system: str | None = None, model: str | None = None,
             temperature: float = DEFAULT_TEMPERATURE, usage_sink=None, **kwargs) -> str:
    llm = get_llm(model=model, temperature=temperature, **kwargs)
    messages = []
    if system:
        messages.append(SystemMessage(content=system))
    messages.append(HumanMessage(content=prompt))
    resp = llm.invoke(messages)
    _emit_usage(resp, usage_sink)
    return resp.content


def llm_json(prompt: str, system: str | None = None, model: str | None = None,
             temperature: float = DEFAULT_TEMPERATURE, usage_sink=None, **kwargs) -> dict:
    # invoke (not a chain) so we can read usage_metadata off the raw response, then parse.
    llm = get_llm(model=model, temperature=temperature, **kwargs)
    messages = []
    if system:
        messages.append(SystemMessage(content=system))
    messages.append(HumanMessage(content=prompt))
    resp = llm.invoke(messages)
    _emit_usage(resp, usage_sink)
    return JsonOutputParser().parse(resp.content)


def smoke_test(model: str | None = None) -> str:
    """One tiny live call to verify gateway connectivity + credentials."""
    return llm_call("Reply with exactly: ok", model=model)
