"""Baseline smoke tests verifying the scaffolded project structure."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_core_directories_exist() -> None:
    """Ensure the primary deliverable directories are present."""
    for name in ("scripts", "docs", "assets", "data"):
        assert (ROOT / name).is_dir(), f"Missing directory: {name}"
