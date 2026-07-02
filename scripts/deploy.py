"""Config-driven market deployment (D10). Validate → resolve prompt/assets → emit a runtime bundle.

Idempotent and side-effect-free in `--dry-run` (the default): it validates and resolves but writes
nothing and touches no store. The assembled `system_prompt` is built *deterministically* from the
config — the LLM never authors its own operating instructions (D12).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

if __package__ in (None, ""):  # run directly (& $PY scripts\deploy.py) → put project root on path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.loaders import ConfigError, load_market_config
from scripts.logger import get_logger
from scripts.models import MarketConfig, RuntimeBundle
from scripts.util import atomic_write, output_path, run_id

logger = get_logger("deploy")


def assemble_system_prompt(cfg: MarketConfig, prompt_template: str | None = None) -> str:
    """Deterministically compose the operating instructions from the config (D12 — not the LLM)."""
    parts = [
        f"You are a customer-support assistant for the {cfg.locale} market.",
        f"Respond only in {cfg.language} ({cfg.language_group}).",
        f"Open with: {cfg.greeting}",
    ]
    if cfg.intents:
        parts.append("Supported intents: " + ", ".join(cfg.intents) + ".")
    if cfg.disclaimers:
        parts.append("Include when relevant: " + " ".join(cfg.disclaimers))
    if cfg.forbidden:
        parts.append("Never: " + "; ".join(cfg.forbidden) + ".")
    if cfg.escalation_rules:
        parts.append("Escalation: " + " ".join(cfg.escalation_rules))
    if prompt_template:
        parts.append(prompt_template)
    return "\n".join(parts)


def _resolve_prompt_template(cfg: MarketConfig, store: Any | None) -> str | None:
    """If a store is given and the config references a prompt (PROMPT#<intent>#<variant>), fetch it."""
    if store is None or not cfg.prompt_ref:
        return None
    parts = cfg.prompt_ref.split("#")
    if len(parts) != 3 or parts[0] != "PROMPT":
        raise ConfigError(f"bad prompt_ref {cfg.prompt_ref!r} (expected PROMPT#<intent>#<variant>)")
    _, intent, variant = parts
    rec = store.get_prompt(cfg.locale, intent, variant)
    return rec.template if rec else None


def _checksum(payload: dict[str, Any]) -> str:
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()[:12]


def resolve_bundle(cfg: MarketConfig, store: Any | None = None) -> RuntimeBundle:
    """Turn a validated config into a checksummed, deployable runtime bundle."""
    template = _resolve_prompt_template(cfg, store)
    bundle = RuntimeBundle(
        locale=cfg.locale,
        language=cfg.language,
        language_group=cfg.language_group,
        version=cfg.version,
        greeting=cfg.greeting,
        system_prompt=assemble_system_prompt(cfg, template),
        intents=cfg.intents,
        disclaimers=cfg.disclaimers,
        forbidden=cfg.forbidden,
        escalation_rules=cfg.escalation_rules,
        prompt_ref=cfg.prompt_ref,
    )
    payload = bundle.model_dump(exclude={"checksum"})
    bundle.checksum = _checksum(payload)
    return bundle


def deploy_market(
    locale: str,
    configs_dir: str | Path = "configs",
    *,
    store: Any | None = None,
    dry_run: bool = True,
    out_dir: str | Path = "scripts/outputs",
) -> RuntimeBundle:
    """Load a market config, resolve its bundle, and (unless dry-run) write it to `out_dir`."""
    rid = run_id()
    logger.info("deploy START run_id=%s locale=%s dry_run=%s", rid, locale, dry_run)
    cfg = load_market_config(Path(configs_dir) / f"{locale}.json")
    bundle = resolve_bundle(cfg, store=store)
    if dry_run:
        logger.info("deploy DRY-RUN locale=%s checksum=%s (no write)", locale, bundle.checksum)
    else:
        path = output_path(f"bundle_{locale}", "json", out_dir=out_dir)
        atomic_write(path, bundle.model_dump_json(indent=2))
        logger.info("deploy WROTE %s checksum=%s", path, bundle.checksum)
    logger.info("deploy END run_id=%s locale=%s", rid, locale)
    return bundle


def _main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Resolve + deploy a market bot config to a runtime bundle.")
    ap.add_argument("locale", help="market locale, e.g. de-DE")
    ap.add_argument("--configs", default="configs", help="configs directory")
    ap.add_argument("--out", default="scripts/outputs", help="output directory for the bundle")
    ap.add_argument("--apply", action="store_true", help="write the bundle (default is --dry-run)")
    args = ap.parse_args(argv)
    try:
        bundle = deploy_market(
            args.locale, args.configs, dry_run=not args.apply, out_dir=args.out
        )
    except ConfigError as e:
        logger.error("deploy failed: %s", e)
        return 1
    print(bundle.model_dump_json(indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(_main())
