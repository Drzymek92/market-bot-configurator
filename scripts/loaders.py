"""Deterministic loaders (D10): JSON market configs + CSV test corpora → validated models.

Loud failure is the contract — a malformed config or a schema violation raises with the offending
path, never silently yields a partial object.
"""
from __future__ import annotations

import csv
from pathlib import Path

from pydantic import ValidationError

from scripts.logger import get_logger
from scripts.models import MarketConfig, TestCase

logger = get_logger("loaders")

_LIST_SEP = "|"  # multi-value cells in the CSV corpus, e.g. "refund|voucher"


class ConfigError(ValueError):
    """A config/corpus file was missing, unparseable, or failed validation."""


def load_market_config(path: str | Path) -> MarketConfig:
    """Load + validate one market config JSON. Raises ConfigError on any problem."""
    path = Path(path)
    if not path.is_file():
        raise ConfigError(f"market config not found: {path}")
    try:
        cfg = MarketConfig.model_validate_json(path.read_text(encoding="utf-8"))
    except ValidationError as e:
        raise ConfigError(f"invalid market config {path}: {e}") from e
    if cfg.locale != path.stem:
        raise ConfigError(f"locale {cfg.locale!r} does not match filename {path.name!r}")
    logger.info("loaded config %s (%s, %s)", cfg.locale, cfg.language_group, cfg.status)
    return cfg


def load_all_market_configs(configs_dir: str | Path = "configs") -> dict[str, MarketConfig]:
    """Load every `<locale>.json` in a directory → {locale: MarketConfig}."""
    configs_dir = Path(configs_dir)
    out: dict[str, MarketConfig] = {}
    for p in sorted(configs_dir.glob("*.json")):
        cfg = load_market_config(p)
        out[cfg.locale] = cfg
    logger.info("loaded %d market config(s) from %s", len(out), configs_dir)
    return out


def load_test_corpus(path: str | Path) -> list[TestCase]:
    """Load a CSV corpus of test turns. Columns: intent, user_turn, expected_language,
    must_contain, must_not_contain (the last two are `|`-separated)."""
    path = Path(path)
    if not path.is_file():
        raise ConfigError(f"corpus not found: {path}")
    cases: list[TestCase] = []
    with path.open(encoding="utf-8", newline="") as f:
        for i, row in enumerate(csv.DictReader(f), start=2):  # row 1 is the header
            try:
                cases.append(
                    TestCase(
                        intent=(row.get("intent") or "").strip(),
                        user_turn=(row.get("user_turn") or "").strip(),
                        expected_language=(row.get("expected_language") or "").strip(),
                        must_contain=_split(row.get("must_contain")),
                        must_not_contain=_split(row.get("must_not_contain")),
                    )
                )
            except ValidationError as e:
                raise ConfigError(f"invalid corpus row {i} in {path}: {e}") from e
    logger.info("loaded %d test case(s) from %s", len(cases), path)
    return cases


def _split(cell: str | None) -> list[str]:
    return [x.strip() for x in (cell or "").split(_LIST_SEP) if x.strip()]
