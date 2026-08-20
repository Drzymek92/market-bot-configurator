"""Demo deployment wiring (landing page + page wrappers + synthetic seed).

The hosted build is the artifact a reader actually clicks, so its scaffolding is covered like any
other surface: the seed must be valid and non-empty, every page must render without an exception,
and the honesty banner must be present on all three -- clause 4 of the deployment brief.
"""
from __future__ import annotations

import shutil
from pathlib import Path

import pytest

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402

from app.demo import BANNER, SEED_FILE  # noqa: E402
from scripts.analytics import load, summary  # noqa: E402
from scripts.review import queue_from_store  # noqa: E402

APP_DIR = Path(__file__).resolve().parents[1] / "app"
LANDING = str(APP_DIR / "streamlit_app.py")
REVIEWER_PAGE = str(APP_DIR / "pages" / "1_Reviewer_queue.py")
ANALYTICS_PAGE = str(APP_DIR / "pages" / "2_Analytics_dashboard.py")
RUN_TIMEOUT = 30

BANNER_MARK = "Portfolio demo"


@pytest.fixture()
def store(tmp_path, monkeypatch) -> Path:
    """A writable copy of the shipped seed, so a test run never mutates the repository file."""
    p = tmp_path / "events.jsonl"
    shutil.copyfile(SEED_FILE, p)
    monkeypatch.setenv("MBC_EVENT_STORE", str(p))
    return p


# --- the seed itself -----------------------------------------------------------
def test_seed_is_shipped_and_parses():
    assert SEED_FILE.is_file(), "the demo seed must be committed, not generated at deploy time"
    events = load(SEED_FILE)
    assert len(events) > 100
    assert {e.type for e in events} == {"qa_result", "llm_usage", "user_feedback", "review_decision"}


def test_seed_populates_every_dashboard_metric():
    """A metric that renders 'n/a' on the demo is worse than no demo -- assert each one resolves."""
    s = summary(load(SEED_FILE))
    assert s["qa"]["pass_rate"] is not None
    assert s["feedback"]["up_ratio"] is not None
    assert s["review"]["flag_precision"] is not None
    assert s["review"]["override_rate"] is not None
    assert s["agreement"]["cohen_kappa"] is not None
    assert s["cost_efficiency"]["tokens_per_passed_case"] is not None
    assert s["qa"]["failure_taxonomy"], "the taxonomy chart needs at least one failure reason"
    assert s["labeled_rows"] > 0


def test_seed_leaves_a_non_empty_review_queue():
    assert len(queue_from_store(SEED_FILE)) >= 3, "the reviewer page must open with work to do"


def test_seed_carries_no_real_market_or_person():
    """Guard against a future edit seeding the demo from anything but the sample configs."""
    markets = {e.market for e in load(SEED_FILE) if e.market}
    assert markets == {"de-DE", "pl-PL", "es-ES", "el-GR"}
    reviewers = {e.data.get("reviewer") for e in load(SEED_FILE) if e.type == "review_decision"}
    assert reviewers == {"reviewer_ana", "reviewer_ben"}


# --- the pages -----------------------------------------------------------------
def test_landing_page_renders_with_banner(store):
    at = AppTest.from_file(LANDING).run(timeout=RUN_TIMEOUT)
    assert not at.exception
    assert "Market-Bot Configurator" in at.title[0].value
    assert any(BANNER_MARK in w.value for w in at.warning)


def test_reviewer_page_wrapper_renders_with_banner(store):
    at = AppTest.from_file(REVIEWER_PAGE).run(timeout=RUN_TIMEOUT)
    assert not at.exception
    assert "Reviewer" in at.title[0].value
    assert any(BANNER_MARK in w.value for w in at.warning)
    assert int(at.metric[0].value) >= 3          # the seeded queue came through the wrapper


def test_analytics_page_wrapper_renders_with_banner(store):
    at = AppTest.from_file(ANALYTICS_PAGE).run(timeout=RUN_TIMEOUT)
    assert not at.exception
    assert "Analytics" in at.title[0].value
    assert any(BANNER_MARK in w.value for w in at.warning)
    labels = [m.label for m in at.metric]
    assert "QA pass rate" in labels and "Inter-reviewer κ" in labels


def test_working_copy_path_tracks_the_seed_contents(tmp_path, monkeypatch):
    """A redeploy with new data must not keep serving the old story from a warm container.

    The working copy is only created when absent, so a fixed filename would pin the app to whatever
    seed it saw first -- observed live: the reviewer kept rendering a superseded queue after the
    seed was regenerated.
    """
    from app import demo

    monkeypatch.setattr(demo.tempfile, "gettempdir", lambda: str(tmp_path))
    monkeypatch.delenv("MBC_EVENT_STORE", raising=False)
    first = demo.demo_store()

    altered = tmp_path / "altered_seed.jsonl"
    altered.write_bytes(SEED_FILE.read_bytes() + b'{"type":"user_feedback","ts":"2026-08-04",'
                                                 b'"market":"de-DE","data":{"rating":"up"}}\n')
    monkeypatch.setattr(demo, "SEED_FILE", altered)
    monkeypatch.delenv("MBC_EVENT_STORE", raising=False)
    second = demo.demo_store()

    assert first != second
    assert Path(second).read_bytes() == altered.read_bytes()


def test_banner_names_it_a_demo_on_synthetic_data():
    lowered = BANNER.lower()
    assert "portfolio demo" in lowered and "synthetic data" in lowered
