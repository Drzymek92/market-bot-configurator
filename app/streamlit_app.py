"""Landing page for the hosted demo -- the entrypoint Streamlit Community Cloud runs.

Deliberately thin: it introduces the project, states what the data is, and hands off to the two
real surfaces in `pages/`. The apps themselves (`reviewer_app.py`, `analytics_app.py`) remain
independently runnable, exactly as before.
"""
from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import streamlit as st  # noqa: E402

from app.demo import banner, demo_store  # noqa: E402

st.set_page_config(page_title="Market-Bot Configurator - demo", layout="wide")
demo_store()

st.title("Market-Bot Configurator")
banner()

st.markdown(
    """
A harness for **configuring, testing, deploying and QA-ing a multilingual LLM chatbot across
markets**. The design commitment it exists to demonstrate:

> **The LLM never decides policy.** A market's behaviour -- greeting, supported intents,
> disclaimers, forbidden topics, escalation rules -- is *data* (a validated config). A response
> that violates the config fails a **deterministic gate**, regardless of how highly an LLM judge
> scored it.

### What to look at

- **Reviewer queue** -- the human-in-the-loop surface. QA failures arrive prioritised (safety
  reasons outrank cosmetic ones; non-English markets break ties), and a reviewer approves,
  rejects, or rewrites each one. Decisions are appended to an event log, never overwritten.
- **Analytics dashboard** -- what that loop produces: QA pass rate over time, a failure taxonomy,
  token cost, and the collaboration metrics that tell you whether the *automated gate* is any
  good -- flag precision, override rate, and inter-reviewer Cohen's kappa.

### How it is built

Four sample market configs (`de-DE`, `pl-PL`, `es-ES`, `el-GR`) drive a deterministic prompt
assembly and a safety gate. All logic lives in `scripts/`, covered by an offline test suite; these
pages are a thin rendering layer over it and hold no business logic.
"""
)

st.divider()
c1, c2 = st.columns(2)
c1.page_link("pages/1_Reviewer_queue.py", label="Open the reviewer queue")
c2.page_link("pages/2_Analytics_dashboard.py", label="Open the analytics dashboard")

st.caption(
    "Source: https://github.com/Drzymek92/market-bot-configurator  |  "
    "Scope and known limits: LIMITATIONS.md in the repository."
)
