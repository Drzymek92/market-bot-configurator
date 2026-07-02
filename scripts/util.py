"""Small shared utilities: run ids (TRK), timestamped output paths, atomic writes."""
from __future__ import annotations

import os
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path


def run_id() -> str:
    """UTC timestamp + short uuid — one per run, logged at START/END (TRK)."""
    return f"{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}-{uuid.uuid4().hex[:8]}"


def timestamp() -> str:
    """Local `YYYYMMDD_HHMMSS` for output filenames (same per run)."""
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def iso_now() -> str:
    """UTC ISO-8601 timestamp (seconds) for event records."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def output_path(report_type: str, ext: str, out_dir: str | Path = "scripts/outputs",
                stamp: str | None = None) -> Path:
    """`scripts/outputs/<report_type>_<YYYYMMDD>_<HHMMSS>.<ext>` (dir created if missing)."""
    d = Path(out_dir)
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{report_type}_{stamp or timestamp()}.{ext}"


def atomic_write(path: str | Path, text: str) -> Path:
    """Write-temp-then-rename so a crash never leaves a half-written file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return path
