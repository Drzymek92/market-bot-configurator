"""M0 — DynamoDB config store, full read/write path, offline via moto (D11, D15)."""
from __future__ import annotations

from pathlib import Path

import pytest
from botocore.exceptions import ClientError
from moto import mock_aws

from scripts.config_store import ConfigStore
from scripts.models import MarketConfig, PromptRecord

CONFIGS = Path(__file__).resolve().parents[1] / "configs"
SEED = ("de-DE", "pl-PL", "es-ES", "el-GR")


def _load(locale: str) -> MarketConfig:
    return MarketConfig.model_validate_json((CONFIGS / f"{locale}.json").read_text(encoding="utf-8"))


@pytest.fixture
def store():
    with mock_aws():
        s = ConfigStore(table_name="test_market_bot_config", region="eu-central-1")
        s.create_table()
        for loc in SEED:
            s.put_config(_load(loc))
        yield s


# --- get_item ------------------------------------------------------------------
def test_get_config_roundtrip(store):
    cfg = store.get_config("de-DE")
    assert cfg is not None
    assert cfg.greeting.startswith("Hallo")
    assert cfg.language_group == "Germanic"
    assert cfg == _load("de-DE")   # exact round-trip through the JSON body


def test_get_config_absent_returns_none(store):
    assert store.get_config("fr-FR") is None


# --- query + begins_with -------------------------------------------------------
def test_list_config_versions(store):
    v2 = _load("de-DE").model_copy(update={"version": "v2", "greeting": "Servus!"})
    store.put_config(v2)
    versions = {c.version for c in store.list_config_versions("de-DE")}
    assert versions == {"v1", "v2"}


# --- GSI query -----------------------------------------------------------------
def test_query_by_language_group(store):
    cs = MarketConfig(
        locale="cs-CZ", language="cs", language_group="Slavic", greeting="Dobrý den!"
    )
    store.put_config(cs)
    locales = {c.locale for c in store.query_by_language_group("Slavic")}
    assert locales == {"pl-PL", "cs-CZ"}


# --- scan + FilterExpression ---------------------------------------------------
def test_scan_by_language(store):
    got = store.scan_by_language("es")
    assert [c.locale for c in got] == ["es-ES"]


# --- update_item ---------------------------------------------------------------
def test_update_status_promotes(store):
    assert store.get_config("pl-PL").status == "draft"
    store.update_status("pl-PL", "v1", "active")
    assert store.get_config("pl-PL").status == "active"


def test_update_status_missing_config_raises(store):
    with pytest.raises(ClientError):
        store.update_status("fr-FR", "v1", "active")


def test_update_status_bad_value_raises(store):
    with pytest.raises(ValueError):
        store.update_status("pl-PL", "v1", "live")


# --- PartiQL (execute_statement) -----------------------------------------------
def test_partiql_versions(store):
    got = store.partiql_versions("el-GR")
    assert [c.locale for c in got] == ["el-GR"]


# --- prompt records (multi-entity single table) --------------------------------
def test_prompt_roundtrip(store):
    store.put_prompt("de-DE", PromptRecord(intent="order_status", template="Frage: {q}"))
    store.put_prompt("de-DE", PromptRecord(intent="return_request", template="Rückgabe: {q}"))
    assert store.get_prompt("de-DE", "order_status").template == "Frage: {q}"
    intents = {p.intent for p in store.list_prompts("de-DE")}
    assert intents == {"order_status", "return_request"}
    # prompts must not leak into the config queries (SK namespace separation)
    assert {c.locale for c in store.list_config_versions("de-DE")} == {"de-DE"}
