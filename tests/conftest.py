import pytest
from pathlib import Path
from unittest.mock import MagicMock

# ── paths ────────────────────────────────────────────────
@pytest.fixture
def fixtures_dir() -> Path:
    return Path(__file__).parent / "fixtures"

# ── env vars ─────────────────────────────────────────────
@pytest.fixture(autouse=True)
def mock_env(monkeypatch):
    monkeypatch.setenv("GDRIVE_SA_KEY_PATH", "fake/path/key.json")
    monkeypatch.setenv("GDRIVE_FOLDER_ID", "fake_folder_id")

# ── gdrive client ─────────────────────────────────────────
@pytest.fixture
def mock_gdrive():
    return MagicMock()
