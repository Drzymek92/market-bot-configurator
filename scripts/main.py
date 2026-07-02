"""Unified CLI for market-bot-configurator.

    validate [locale]        # load + schema-validate configs (all, or one) — offline
    deploy <locale> [--apply]# resolve a market config to a runtime bundle (dry-run default)
    test-prompts <locale>    # evaluate the market's prompt over its corpus (live LLM gateway)
    qa-report <locale>       # generate responses (live) + multilingual QA report (Markdown+CSV)
    review-queue             # list the pending human-review (Inspector) queue — offline
    analytics                # ops + DS/ML metrics over the event store — offline
    export-dataset           # export the reviewer-labeled dataset (JSONL) — offline
    smoke                    # one tiny live LLM gateway call to check connectivity

Run: `& $PY scripts\\main.py <command> ...` (see agent/project.md → Key Commands).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

if __package__ in (None, ""):  # run directly (& $PY scripts\main.py) → put project root on path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.deploy import assemble_system_prompt, deploy_market
from scripts.loaders import ConfigError, load_all_market_configs, load_market_config, load_test_corpus
from scripts.logger import get_logger

logger = get_logger("main")


def _cmd_validate(args: argparse.Namespace) -> int:
    if args.locale:
        cfg = load_market_config(Path(args.configs) / f"{args.locale}.json")
        print(f"OK {cfg.locale} ({cfg.language_group}, {cfg.status})")
    else:
        configs = load_all_market_configs(args.configs)
        for loc, cfg in configs.items():
            print(f"OK {loc} ({cfg.language_group}, {cfg.status})")
        print(f"{len(configs)} config(s) valid")
    return 0


def _cmd_deploy(args: argparse.Namespace) -> int:
    bundle = deploy_market(args.locale, args.configs, dry_run=not args.apply, out_dir=args.out)
    print(bundle.model_dump_json(indent=2))
    return 0


def _cmd_test_prompts(args: argparse.Namespace) -> int:
    # Live path: real responder + judge via the LLM gateway (needs LLM_* creds).
    from scripts.judge import GatewayJudge
    from scripts.prompt_lab import GatewayResponder, evaluate_prompt

    cfg = load_market_config(Path(args.configs) / f"{args.locale}.json")
    corpus = load_test_corpus(Path(args.configs) / "corpora" / f"{args.locale}.csv")
    responder = GatewayResponder(model=args.model,
                                usage_sink=_usage_sink("responder", args.locale, args.model))
    judge = GatewayJudge(model=args.model, usage_sink=_usage_sink("judge", args.locale, args.model))
    score, results = evaluate_prompt(cfg, None, corpus, responder, judge, label=f"{args.locale}:baseline")
    print(score.model_dump_json(indent=2))
    for r in results:
        flag = "PASS" if r.deterministic_passed else "FAIL"
        print(f"  [{flag}] {r.intent} q={r.quality:.2f}  {r.response[:80]!r}")
    return 0


def _usage_sink(component: str, market: str, model: str | None):
    """Return a callback that records one `llm_usage` event per LLM call (token cost — D22)."""
    from scripts.events import append_event
    from scripts.models import Event
    from scripts.util import iso_now

    def sink(usage: dict) -> None:
        append_event(Event(type="llm_usage", ts=iso_now(), market=market,
                           data={"component": component, "model": model or "default", **usage}))

    return sink


def _cmd_qa_report(args: argparse.Namespace) -> int:
    # Live: generate responses via the LLM gateway, then run deterministic multilingual QA (no LLM in QA).
    from scripts.prompt_lab import GatewayResponder
    from scripts.qa import load_snapshot, run_qa, save_snapshot, write_report
    from scripts.review import record_qa_results

    cfg = load_market_config(Path(args.configs) / f"{args.locale}.json")
    corpus = load_test_corpus(Path(args.configs) / "corpora" / f"{args.locale}.csv")
    system_prompt = assemble_system_prompt(cfg, None)
    responder = GatewayResponder(model=args.model,
                                usage_sink=_usage_sink("responder", args.locale, args.model))
    pairs = [(c, responder.respond(system_prompt=system_prompt, user_turn=c.user_turn)) for c in corpus]
    results = run_qa(cfg, pairs, snapshot=load_snapshot(args.locale))
    md, csv_p = write_report(results)
    print(f"{sum(r.passed for r in results)}/{len(results)} passed -> {md} , {csv_p}")
    if args.record:
        record_qa_results(results)
        print(f"recorded {len(results)} qa_result event(s) → review queue")
    if args.update_snapshot:
        save_snapshot(args.locale, pairs)
    return 0


def _cmd_review_queue(_args: argparse.Namespace) -> int:
    # Read-only: show the pending Inspector queue (acting on it happens in the Streamlit app).
    from scripts.review import queue_from_store

    queue = queue_from_store()
    print(f"{len(queue)} pending review(s):")
    for i in queue:
        print(f"  [{i.priority:>3}] {i.market}/{i.intent}  reasons={','.join(i.reasons)}")
    return 0


def _cmd_analytics(_args: argparse.Namespace) -> int:
    # Offline: aggregate the event store (ops + DS/ML metrics).
    import json as _json

    from scripts.analytics import load, summary

    print(_json.dumps(summary(load()), indent=2, ensure_ascii=False))
    return 0


def _cmd_export_dataset(args: argparse.Namespace) -> int:
    # Offline: export the reviewer-labeled dataset (golden set) as JSONL.
    from scripts.analytics import export_labeled_dataset, load

    p = export_labeled_dataset(load(), args.out)
    print(f"exported labeled dataset → {p}")
    return 0


def _cmd_smoke(_args: argparse.Namespace) -> int:
    from scripts.llm_client import smoke_test

    print("connectivity:", smoke_test())
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="market-bot-configurator", description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="command", required=True)

    v = sub.add_parser("validate", help="load + validate configs (offline)")
    v.add_argument("locale", nargs="?", help="one locale, e.g. de-DE; omit for all")
    v.add_argument("--configs", default="configs")
    v.set_defaults(func=_cmd_validate)

    d = sub.add_parser("deploy", help="resolve a market config to a runtime bundle")
    d.add_argument("locale")
    d.add_argument("--configs", default="configs")
    d.add_argument("--out", default="scripts/outputs")
    d.add_argument("--apply", action="store_true", help="write the bundle (default: dry-run)")
    d.set_defaults(func=_cmd_deploy)

    t = sub.add_parser("test-prompts", help="evaluate a market's prompt over its corpus (live)")
    t.add_argument("locale")
    t.add_argument("--configs", default="configs")
    t.add_argument("--model", default=None, help="override the LLM model tier")
    t.set_defaults(func=_cmd_test_prompts)

    q = sub.add_parser("qa-report", help="generate responses (live) + run multilingual QA → report")
    q.add_argument("locale")
    q.add_argument("--configs", default="configs")
    q.add_argument("--model", default=None, help="override the LLM model tier")
    q.add_argument("--update-snapshot", action="store_true", help="save current responses as the regression baseline")
    q.add_argument("--record", action="store_true", help="persist QA results as events → the review queue")
    q.set_defaults(func=_cmd_qa_report)

    rq = sub.add_parser("review-queue", help="list the pending human-review queue (read-only)")
    rq.set_defaults(func=_cmd_review_queue)

    an = sub.add_parser("analytics", help="aggregate the event store (ops + DS/ML metrics) — offline")
    an.set_defaults(func=_cmd_analytics)

    ed = sub.add_parser("export-dataset", help="export the reviewer-labeled dataset (JSONL) — offline")
    ed.add_argument("--out", default="scripts/outputs/labeled_dataset.jsonl")
    ed.set_defaults(func=_cmd_export_dataset)

    s = sub.add_parser("smoke", help="one tiny live LLM gateway connectivity check")
    s.set_defaults(func=_cmd_smoke)
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except ConfigError as e:
        logger.error("%s", e)
        return 1
    except Exception:
        logger.exception("command failed")
        return 1


if __name__ == "__main__":
    sys.exit(main())
