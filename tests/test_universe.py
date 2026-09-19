"""Universe construction gates."""

from pathlib import Path

import pandas as pd
import pytest

from src.brindco_wheel.universe import annual_schedule

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.reconstruction
def test_lagged_universe_reconstructs_saved_schedule():
    data = ROOT / "data/processed"
    diagnostics = pd.read_parquet(data / "universe/liquidity_diagnostics.parquet")
    schedule = annual_schedule(data / "fo_bhavcopy_2020_2026.parquet", 2020, 2026, diagnostics)
    saved = pd.read_parquet(data / "universe/universe_schedule.parquet")
    pd.testing.assert_frame_equal(schedule.reset_index(drop=True), saved.reset_index(drop=True))
