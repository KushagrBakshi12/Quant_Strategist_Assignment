"""Shared test fixtures and collection rules.

Reconstruction tests rebuild the research data from raw NSE archives. Those
archives are deliberately not bundled with the compact submission, so the
tests are skipped rather than failed when their inputs are absent — a missing
input by design is not a defect.

The gate is artifact availability, not the marker alone, so the tests
self-activate for anyone who does materialise the raw data.
"""

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

# Inputs every reconstruction test needs; both are gitignored by design.
RECONSTRUCTION_ARTIFACTS = (
    ROOT / "data/raw",
    ROOT / "data/processed/fo_bhavcopy_2020_2026.parquet",
)


@pytest.fixture(scope="session")
def repo_root() -> Path:
    """Absolute path to the repository root."""
    return ROOT


def pytest_collection_modifyitems(config, items):
    """Skip reconstruction tests when their unbundled inputs are missing."""
    missing = [p for p in RECONSTRUCTION_ARTIFACTS if not p.exists()]
    if not missing:
        return

    names = ", ".join(p.relative_to(ROOT).as_posix() for p in missing)
    skip = pytest.mark.skip(
        reason=(
            f"requires unbundled reconstruction artifacts (missing: {names}); "
            "run `python3 rebuild_data.py` to materialise them"
        )
    )
    for item in items:
        if "reconstruction" in item.keywords:
            item.add_marker(skip)
