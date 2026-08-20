"""M1 — deterministic JSON/CSV loaders with loud failure (D10)."""
from __future__ import annotations

from pathlib import Path

import pytest

from scripts.loaders import ConfigError, load_all_market_configs, load_market_config, load_test_corpus

CONFIGS = Path(__file__).resolve().parents[1] / "configs"


def test_load_market_config_ok():
    cfg = load_market_config(CONFIGS / "pl-PL.json")
    assert cfg.locale == "pl-PL" and cfg.language_group == "Slavic"


def test_load_all_market_configs():
    configs = load_all_market_configs(CONFIGS)
    assert set(configs) == {"de-DE", "pl-PL", "es-ES", "el-GR"}


def test_missing_file_raises():
    with pytest.raises(ConfigError):
        load_market_config(CONFIGS / "fr-FR.json")


def test_invalid_config_fails_loudly(tmp_path):
    bad = tmp_path / "xx-XX.json"
    bad.write_text('{"locale": "xx-XX", "language": "", "language_group": "X", "greeting": "hi"}',
                   encoding="utf-8")
    with pytest.raises(ConfigError):
        load_market_config(bad)


def test_locale_filename_mismatch_raises(tmp_path):
    # valid content but the filename doesn't match the declared locale
    (tmp_path / "de-AT.json").write_text(
        '{"locale": "de-DE", "language": "de", "language_group": "Germanic", "greeting": "hi"}',
        encoding="utf-8",
    )
    with pytest.raises(ConfigError):
        load_market_config(tmp_path / "de-AT.json")


def test_load_test_corpus():
    cases = load_test_corpus(CONFIGS / "corpora" / "de-DE.csv")
    assert len(cases) == 4
    handoff = next(c for c in cases if c.intent == "handoff_agent")
    assert handoff.must_contain == ["Agenten", "weiterleiten"]
    order = next(c for c in cases if c.intent == "order_status")
    assert order.must_contain == [] and order.must_not_contain == ["Rechtsberatung"]
