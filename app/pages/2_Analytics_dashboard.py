"""Demo page wrapper: point the dashboard at the synthetic store, then run it unmodified.

See `1_Reviewer_queue.py` -- same rationale: the demo wraps the app, it does not fork it.
"""
from __future__ import annotations

import runpy
import sys
from pathlib import Path

APP_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP_DIR.parent))

from app.demo import demo_store  # noqa: E402

demo_store()
runpy.run_path(str(APP_DIR / "analytics_app.py"), run_name="__main__")
