# market-bot-configurator

> A production-minded harness for **configuring, testing, deploying, and QA-ing a multilingual
> LLM-powered conversational AI across multiple markets** — per-market configs backed by AWS
> DynamoDB + S3, a prompt evaluation loop with a safety-gated promotion decision, and a
> cross-language QA report.

![Python](https://img.shields.io/badge/python-3.11%2B-blue)
![License: MIT](https://img.shields.io/badge/license-MIT-green)
![Tests](https://img.shields.io/badge/tests-110%20passing-brightgreen)

Modelled on a real **"Configurator / Market Deployment Specialist"** role: take an existing
rule-based chatbot to an LLM-powered one, then roll it out and keep its quality under control across
markets and languages. Built to production standards — typed, tested offline, observable, governed
by explicit design decisions, and safe by construction.

---

## Why it's shaped this way

Moving a deterministic rule-bot to an LLM is risky: the model can drift, hallucinate policy, or
answer in the wrong language per market. The core design choice addresses that head-on:

> **The LLM never decides policy.** A market's behaviour — greeting, supported intents, disclaimers,
> forbidden topics, escalation rules — is **data** (a validated config). A response that violates
> the config fails a **deterministic gate** regardless of how good an LLM judge thinks it is.

So the LLM drafts *within* bounds; code owns the decisions.

## Architecture

```
configs/<locale>.json ──► loaders ──► MarketConfig (validated, pydantic)
        │                                   │
        │                          deploy ──┴─► deterministic system_prompt ──► RuntimeBundle (checksummed)
        ▼                                                                             │
  AWS DynamoDB  ◄── config_store (boto3: get/query/GSI/scan/PartiQL) ── S3 assets ────┘
        │
  prompt_lab ──► [deterministic safety gate] ──► [LLM-as-judge quality] ──► promotion_gate
                   (must/forbidden/format)          (0–1, injectable)         (safety + quality + cost)
```

Single-table DynamoDB design (`MARKET#<locale>` / `CONFIG#<version>` | `PROMPT#<intent>#<variant>`,
plus a `by_language_group` GSI so you can pull "every Slavic-group market" without a scan).

## Quickstart

```bash
git clone https://github.com/Drzymek92/market-bot-configurator.git
cd market-bot-configurator

python -m venv .venv
.venv\Scripts\activate                                # Windows  (source .venv/bin/activate on macOS/Linux)
pip install -r requirements.txt -r requirements-dev.txt
cp config/.env.example config/.env                    # fill in LLM_* / AWS_* for live use

pytest -q                                             # 95 tests, fully offline (moto + stubs)

python scripts/main.py validate                       # validate all market configs
python scripts/main.py deploy pl-PL                    # dry-run: print the resolved runtime bundle
python scripts/main.py deploy pl-PL --apply            # write the bundle to scripts/outputs/
python scripts/main.py test-prompts de-DE             # live: score the prompt over its corpus (LLM gateway)
python scripts/main.py qa-report de-DE --record       # live: replies + QA report, recorded to the event store
python scripts/main.py review-queue                   # offline: pending human-review (Inspector) queue
python scripts/main.py analytics                      # offline: ops + DS/ML metrics over the event store
python scripts/main.py export-dataset                 # offline: reviewer-labeled golden set (JSONL)
python scripts/main.py smoke                          # live: LLM gateway connectivity check

# Optional UIs (Streamlit): pip install -r requirements-app.txt
streamlit run app/reviewer_app.py                     # human-in-the-loop Inspector review
streamlit run app/analytics_app.py                    # ops + DS/ML analytics dashboard

# Both UIs behind one entrypoint, pre-loaded with synthetic data (what the hosted demo runs):
python demo_data/generate.py                          # regenerate the seed (deterministic)
streamlit run app/streamlit_app.py
```

The LLM is reached through **any OpenAI-compatible gateway**, configured by `LLM_BASE_URL` /
`LLM_MODEL` / `LLM_API_KEY` — no vendor SDK is imported, so swapping providers is a config change.

## Testing & verification

- **95 tests, network-free.** AWS is mocked with `moto`; the LLM responder/judge and the language
  detector are injectable and stubbed. A reviewer with no cloud/LLM credentials can run the whole suite.
  Installing the optional app deps (`requirements-app.txt`) adds 15 Streamlit UI tests (AppTest) — 110 total.
- **Safety rail is proven by test:** a reply containing a forbidden term fails the deterministic
  gate and the judge is skipped *even when stubbed to score 1.0*.
- **Live path verified** against a live OpenAI-compatible gateway: a real `de-DE` reply was generated
  (`pass_rate=1.0`), and a live `qa-report de-DE` scored **4/4** with every reply detected as German.

## Human-in-the-loop & analytics

Automated QA doesn't sign off alone (multi-agent systems have systematic failure modes; a human
"Inspector" recovers most errors). Failed/uncertain cases form a **severity-ranked review queue**
(non-English markets prioritised); a reviewer **approves / rejects / edits** each. Both **end-user
thumbs** and **reviewer decisions** land in one append-only event store — the dual feedback loop.

An analytics layer turns that store into metrics for **both operators and data scientists**:

| Ops | Data-science / ML collaboration |
|---|---|
| QA pass-rate trend, feedback ratio | **QA-flag precision & override rate** (automated vs human) |
| **Token cost** by day / market / model / component | **Inter-reviewer agreement** (Cohen's κ) |
| Failure-reason taxonomy | **Cost efficiency** (tokens per passed case) |
| | **Labeled-dataset export** — reviewer edits = a golden set for eval / fine-tuning |

Every rate is reported with its sample size. The Streamlit dashboard is a thin layer over a tested
core; token counts come from real `usage_metadata` on live calls (USD is a configurable rate).

## Design decisions

The build is driven by a small set of explicit, stable design decisions:

- **Config-driven per-market behaviour** — greeting/intents/disclaimers/forbidden topics are data.
- **DynamoDB store + S3 assets** via boto3 (single-table design + a language-group GSI).
- **The LLM never decides policy** — a deterministic gate owns pass/fail; the LLM judge only ranks quality.
- **Prompt-lifecycle promotion gate** — a new prompt ships only if it clears safety + quality + cost.
- **Deterministic-first QA** — language match + forbidden/format + regression snapshots, no LLM in the loop.
- **Offline-testable by default** — `moto` + injectable stubs; the whole suite runs with no credentials.
- **Guardrail moderation taxonomy** + **cross-lingual reference eval** for non-English replies.
- **Human-in-the-loop** inspector, **dual user+reviewer feedback**, and **metrics + token-cost analytics**.

## Scope & honesty

- **Chatbot (text) only** for now; voicebot is a planned extension.
- **Synthetic data only** — a fictional multi-market retail assistant. No real company or client data.
- The AWS DynamoDB/S3 work is self-directed practice, not a hosted production deployment.
- Every performance number here comes from an actual run of the harness — none are illustrative.

See [LIMITATIONS.md](LIMITATIONS.md) for the full scope-and-limits statement.

## Roadmap

- ✅ M0 config store · ✅ M1 config + deploy · ✅ M2 prompt lab (**MVP**)
- ✅ M3 multilingual QA (language detection + forbidden/format + regression snapshots)
- ✅ M5 guardrail moderation + cross-lingual reference eval
- ✅ M6 human-in-the-loop reviewer + dual feedback loop (Streamlit + AppTest)
- ✅ M7 analytics: ops + DS/ML metrics (κ, flag precision, taxonomy, token cost, labeled-dataset export)

## License

MIT — see [LICENSE](LICENSE).
