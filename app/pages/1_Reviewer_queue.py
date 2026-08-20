"""Demo page wrapper: point the reviewer at the synthetic store, then run it unmodified.

The app is executed rather than imported so `app/reviewer_app.py` stays a standalone Streamlit
script -- the same file the offline AppTest suite exercises, with no demo-only branching inside it.
"""
from __future__ import annotations

import runpy
import sys
from pathlib import Path

APP_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP_DIR.parent))

from app.demo import demo_store  # noqa: E402

demo_store()
runpy.run_path(str(APP_DIR / "reviewer_app.py"), run_name="__main__")
