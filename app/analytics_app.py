"""Streamlit analytics dashboard (D22/D23) — a THIN layer over scripts/analytics.

Ops metrics (QA pass rate, token cost, feedback) + DS/ML collaboration metrics (flag precision,
override rate, inter-reviewer Cohen's κ, failure taxonomy, cost efficiency, labeled-dataset export).
All computation lives in the tested `scripts/analytics` core; this file only renders it.

Run:  streamlit run app/analytics_app.py
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # bundled with streamlit
import streamlit as st

from app.demo import banner
from config.settings import EVENT_STORE
from scripts import analytics

STORE = os.getenv("MBC_EVENT_STORE", EVENT_STORE)

st.set_page_config(page_title="Market-Bot Analytics", layout="wide")
st.title("Market-Bot Analytics — ops + DS/ML collaboration")
banner()

events = analytics.load(STORE)
if not events:
    st.info("No events yet. Run `main.py qa-report <locale> --record`, use the reviewer, then refresh.")
    st.stop()

tc = analytics.token_cost(events)
qa = analytics.qa_over_time(events)
fb = analytics.feedback_stats(events)
rv = analytics.review_stats(events)
ag = analytics.inter_reviewer_agreement(events)
eff = analytics.cost_efficiency(events)

st.header("Operations")
c1, c2, c3, c4 = st.columns(4)
c1.metric("QA pass rate", f"{(qa['pass_rate'] or 0) * 100:.0f}%", help=f"n={qa['n']}")
c2.metric("Total tokens", f"{tc['total_tokens']:,}")
c3.metric("Est. cost (USD)", f"${tc['est_cost_usd']:.4f}", help="tokens × configurable rate")
c4.metric("User 👍 ratio", "n/a" if fb["up_ratio"] is None else f"{fb['up_ratio'] * 100:.0f}%",
          help=f"n={fb['n']}")

if qa["pass_rate_by_day"]:
    st.caption("QA pass rate by day")
    st.bar_chart(pd.Series(qa["pass_rate_by_day"]).sort_index())
if tc["by_day"]:
    st.caption("Tokens by day")
    st.bar_chart(pd.Series(tc["by_day"]).sort_index())

st.header("Data-science collaboration")
d1, d2, d3, d4 = st.columns(4)
d1.metric("QA-flag precision", "n/a" if rv["flag_precision"] is None else f"{rv['flag_precision'] * 100:.0f}%",
          help=f"reviewer agreed the flag was real · n={rv['n']}")
d2.metric("Override rate", "n/a" if rv["override_rate"] is None else f"{rv['override_rate'] * 100:.0f}%",
          help="human overturned the automated flag (false-positive rate)")
d3.metric("Inter-reviewer κ", "n/a" if ag["cohen_kappa"] is None else f"{ag['cohen_kappa']:.2f}",
          help=f"Cohen's kappa · {ag['items_multi_reviewed']} multi-reviewed items")
d4.metric("Tokens / passed case",
          "n/a" if eff["tokens_per_passed_case"] is None else f"{eff['tokens_per_passed_case']:.0f}")

if qa["failure_taxonomy"]:
    st.caption("Failure-reason taxonomy (what QA catches)")
    st.bar_chart(pd.Series(qa["failure_taxonomy"]).sort_values(ascending=False))

colA, colB = st.columns(2)
with colA:
    st.caption("Tokens by model")
    st.dataframe(pd.Series(tc["by_model"], name="tokens").rename_axis("model").reset_index(),
                 use_container_width=True, hide_index=True)
with colB:
    st.caption("Tokens by component")
    st.dataframe(pd.Series(tc["by_component"], name="tokens").rename_axis("component").reset_index(),
                 use_container_width=True, hide_index=True)

st.header("Labeled dataset (reviewer golden set)")
rows = analytics.labeled_dataset(events)
st.caption(f"{len(rows)} labeled row(s) — export with `main.py export-dataset`")
if rows:
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
