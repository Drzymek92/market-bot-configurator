"""Validation contract for the config models (D10)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from scripts.models import MarketConfig, PromptRecord

CONFIGS = Path(__file__).resolve().parents[1] / "configs"


@pytest.mark.parametrize("locale", ["de-DE", "pl-PL", "es-ES", "el-GR"])
def test_sample_configs_are_valid(locale: str):
    cfg = MarketConfig.model_validate_json((CONFIGS / f"{locale}.json").read_text(encoding="utf-8"))
    assert cfg.locale == locale
    assert cfg.language_group in {"Germanic", "Slavic", "Latin", "Greek"}


def test_bad_locale_rejected():
    with pytest.raises(ValidationError):
        MarketConfig(locale="German", language="de", language_group="Germanic", greeting="hi")


def test_empty_greeting_rejected():
    with pytest.raises(ValidationError):
        MarketConfig(locale="de-DE", language="de", language_group="Germanic", greeting="  ")


def test_bad_status_rejected():
    with pytest.raises(ValidationError):
        MarketConfig(
            locale="de-DE", language="de", language_group="Germanic", greeting="hi", status="live"
        )


def test_prompt_requires_template():
    with pytest.raises(ValidationError):
        PromptRecord(intent="order_status", template="  ")
