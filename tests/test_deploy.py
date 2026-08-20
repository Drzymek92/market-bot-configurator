"""M1 — config-driven deploy: resolve → checksummed bundle; dry-run has no side effects (D10)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from moto import mock_aws

from scripts.config_store import ConfigStore
from scripts.deploy import assemble_system_prompt, deploy_market, resolve_bundle
from scripts.loaders import ConfigError, load_market_config
from scripts.models import MarketConfig, PromptRecord, RuntimeBundle

CONFIGS = Path(__file__).resolve().parents[1] / "configs"


def _cfg(locale="de-DE") -> MarketConfig:
    return load_market_config(CONFIGS / f"{locale}.json")


# --- deterministic assembly ----------------------------------------------------
def test_system_prompt_is_deterministic_and_grounded():
    cfg = _cfg()
    p1 = assemble_system_prompt(cfg)
    p2 = assemble_system_prompt(cfg)
    assert p1 == p2                                  # no LLM, no randomness (D12)
    assert cfg.language in p1 and cfg.greeting in p1
    assert "Never:" in p1                            # forbidden rules rendered


def test_resolve_bundle_checksum_stable():
    a = resolve_bundle(_cfg())
    b = resolve_bundle(_cfg())
    assert isinstance(a, RuntimeBundle)
    assert a.checksum and a.checksum == b.checksum


def test_resolve_bundle_checksum_changes_with_content():
    base = resolve_bundle(_cfg())
    tweaked = resolve_bundle(_cfg().model_copy(update={"greeting": "Servus!"}))
    assert base.checksum != tweaked.checksum


# --- dry-run vs apply ----------------------------------------------------------
def test_dry_run_writes_nothing(tmp_path):
    bundle = deploy_market("de-DE", CONFIGS, dry_run=True, out_dir=tmp_path)
    assert bundle.locale == "de-DE"
    assert list(tmp_path.iterdir()) == []            # no side effects


def test_apply_writes_valid_bundle(tmp_path):
    bundle = deploy_market("de-DE", CONFIGS, dry_run=False, out_dir=tmp_path)
    files = list(tmp_path.glob("bundle_de-DE_*.json"))
    assert len(files) == 1
    written = json.loads(files[0].read_text(encoding="utf-8"))
    assert written["checksum"] == bundle.checksum
    assert written["locale"] == "de-DE"


def test_deploy_missing_locale_raises(tmp_path):
    with pytest.raises(ConfigError):
        deploy_market("fr-FR", CONFIGS, dry_run=True, out_dir=tmp_path)


# --- prompt resolution from the store -----------------------------------------
def test_prompt_ref_resolved_from_store():
    with mock_aws():
        store = ConfigStore(table_name="t", region="eu-central-1")
        store.create_table()
        store.put_prompt("de-DE", PromptRecord(intent="order_status",
                                               template="STANDARD_ORDER_STATUS_TEMPLATE"))
        bundle = deploy_market("de-DE", CONFIGS, store=store, dry_run=True)
        assert "STANDARD_ORDER_STATUS_TEMPLATE" in bundle.system_prompt


def test_bad_prompt_ref_raises():
    class _Store:
        def get_prompt(self, *a, **k):  # pragma: no cover - should not be reached
            return None

    cfg = _cfg().model_copy(update={"prompt_ref": "not-a-valid-ref"})
    with pytest.raises(ConfigError):
        resolve_bundle(cfg, store=_Store())
