# Limitations & Scope

This project is a **production-shaped reference implementation on synthetic data** — built to
demonstrate how a multilingual, LLM-powered conversational AI is configured, tested, deployed, and
QA'd across markets. It is deliberately honest about what it is and is not.

## What it is

- A **config-driven harness**: per-market bot behaviour (greeting, intents, disclaimers, forbidden
  topics, escalation) is validated `pydantic` data, not code.
- **Safe by construction**: a deterministic gate owns pass/fail; the LLM judge only ranks quality and
  can never overturn a policy decision.
- **Offline-testable**: the full core suite runs with no cloud or LLM credentials (AWS mocked with
  `moto`; the LLM responder/judge and language detector are injectable stubs).

## What it is NOT (current limitations)

- **Chatbot (text) only.** Voicebot / speech is a planned extension, not implemented.
- **Synthetic data only.** A fictional multi-market retail assistant (de-DE, pl-PL, es-ES, el-GR). No
  real company or client data, prompts, or internals are included.
- **Not a hosted production deployment.** The AWS DynamoDB single-table store + S3 asset access is
  **self-directed practice** exercised against `moto` mocks and local-fs fallbacks — there is no
  provisioned production table, autoscaling, IAM hardening, or live traffic behind it.
- **The live LLM path is exercised by manual runs, not by CI.** CI runs the offline suite only
  (`moto` + stubs). The `test-prompts` / `qa-report` / `smoke` commands require an OpenAI-compatible
  gateway (`LLM_*` env vars) and are run by hand.
- **Guardrails are a first-line deterministic rail, not a full moderation model.** The risk-taxonomy
  moderation is intentionally a code-level rail; a production deployment would add a model-based
  moderator behind the same `moderate()` interface.
- **Language detection is heuristic.** `langdetect` is seeded for reproducibility but detects short
  strings unreliably; QA runs on full replies, not fragments.
- **Not hardened for scale/security as-is.** No rate limiting, secret-manager integration, multi-region
  failover, or PII handling beyond keeping secrets in the environment — those are out of scope for a
  showcase.

## Honesty about numbers

Every performance figure published about this tool (test counts, QA pass rates, token costs) comes
from an **actual run of its own harness** — none are illustrative or fabricated. Live-LLM figures in
the README reflect real past runs against an OpenAI-compatible gateway and depend on the model and
configuration used.

## Optional dependencies

The two Streamlit UIs under `app/` are an **optional** dependency (`requirements-app.txt`); the core
in `scripts/` and the CI test suite never import Streamlit. Installing the app deps adds 5 headless
`AppTest` UI tests to the suite.
