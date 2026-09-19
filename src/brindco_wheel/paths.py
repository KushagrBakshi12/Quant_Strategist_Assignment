"""Central filesystem locations.

Single source of truth for every path in the project. Previously two modules
anchored the repo root independently and ~35 path literals were scattered
across the codebase.

The root is found by walking up for a marker file rather than counting
directory levels. `Path(__file__).resolve().parents[2]` silently resolved to
the wrong place under a non-editable install, where the package no longer sits
two levels below the repo.

Set BRINDCO_REPO_ROOT to override, e.g. when running against a copy of the
data tree.
"""

from __future__ import annotations

import os
from pathlib import Path

_MARKERS = ("pyproject.toml", ".git")


def _discover_root() -> Path:
    override = os.environ.get("BRINDCO_REPO_ROOT")
    if override:
        return Path(override).resolve()
    for candidate in Path(__file__).resolve().parents:
        if any((candidate / marker).exists() for marker in _MARKERS):
            return candidate
    return Path.cwd()


REPO_ROOT: Path = _discover_root()

DATA = REPO_ROOT / "data"
RAW = DATA / "raw"
PROCESSED = DATA / "processed"
METADATA = DATA / "metadata"
OPTIONS = PROCESSED / "options"
UNIVERSE = PROCESSED / "universe"
BENCHMARKS = PROCESSED / "benchmarks"
LOT_SIZES = PROCESSED / "lot_sizes"
CORP_ACTIONS = METADATA / "corporate_actions"

OUTPUTS = REPO_ROOT / "outputs"
RUNS = OUTPUTS / "runs"
AUDITS = OUTPUTS / "audits"
FINAL_BASELINE_AUDIT = AUDITS / "final_baseline"
FREEZE_MANIFEST = FINAL_BASELINE_AUDIT / "freeze_manifest.json"

RESULTS = REPO_ROOT / "results"
NOTEBOOKS = REPO_ROOT / "notebooks"

# Named frozen artifacts referenced by the reproduction contract.
FINAL_CHAIN = OPTIONS / "point_in_time_option_chain.parquet"
DYNAMIC_CHAIN = OPTIONS / "dynamic_option_chain.parquet"
CASH_BHAVCOPY = PROCESSED / "cash_bhavcopy_2020_2026.parquet"
FO_BHAVCOPY = PROCESSED / "fo_bhavcopy_2020_2026.parquet"
CONTRACT_MARKS = OPTIONS / "contract_marks.parquet"
DIVIDENDS = PROCESSED / "dividends_2020_2026.parquet"
CORPORATE_ACTIONS = CORP_ACTIONS / "corporate_actions.parquet"
NSE_CORPORATE_ACTIONS_RAW = CORP_ACTIONS / "nse_corporate_actions_raw.parquet"
RIGHTS_ADJUSTMENTS = CORP_ACTIONS / "option_rights_adjustments.csv"
DIVIDEND_EVIDENCE = METADATA / "dividend_evidence.csv"
REQUIRED_RAW_SESSIONS = METADATA / "required_raw_sessions.csv"
REQUIRED_VIX_SESSIONS = METADATA / "required_vix_sessions.csv"

__all__ = [name for name in dir() if name.isupper() and not name.startswith("_")]
