"""Regression gates for submitted research inputs and generated artifacts."""

import json
from hashlib import sha256
from pathlib import Path

import pandas as pd
import pyarrow.dataset as ds
import pytest

from rebuild_data import ensure_final_chain, ensure_liquidity_diagnostics
from rebuild_data import main as rebuild_main
from src.brindco_wheel import benchmark_acquisition, final_runner
from src.brindco_wheel.rebuild_daily import rebuild_daily
from src.brindco_wheel.research_inputs import final_chain_matches_frozen, require_research_input

ROOT = Path(__file__).resolve().parents[1]


def test_missing_curated_research_input_has_actionable_error(tmp_path):
    path = tmp_path / "dividend_evidence.csv"
    with pytest.raises(
        RuntimeError, match="Missing required research input.*dividend_evidence.csv"
    ):
        require_research_input(path, ["symbol", "ex_date"], "csv")


def test_partial_window_cannot_replace_frozen_artifacts():
    with pytest.raises(ValueError, match="frozen submission rebuild supports only"):
        rebuild_main(pd.Timestamp("2023-06-15"), pd.Timestamp("2023-06-15"))


@pytest.mark.reconstruction
def test_canonical_cash_rebuild_uses_original_flat_zip(tmp_path):
    date = pd.Timestamp("2022-08-08")
    output = tmp_path / "cash.parquet"
    rebuild_daily("cash", [date], ROOT / "data/raw", output, date, date, expected_rows=2377)
    rebuilt = pd.read_parquet(output)
    frozen = (
        ds.dataset(str(ROOT / "data/processed/cash_bhavcopy_2020_2026.parquet"), format="parquet")
        .to_table(filter=ds.field("trade_date") == date)
        .to_pandas()
    )
    keys = ["trade_date", "symbol", "series"]
    pd.testing.assert_frame_equal(
        rebuilt.sort_values(keys).reset_index(drop=True),
        frozen.sort_values(keys).reset_index(drop=True),
    )


@pytest.mark.reconstruction
@pytest.mark.parametrize("day", ["2020-02-01", "2023-06-15", "2024-07-08"])
def test_canonical_fo_rebuild_preserves_legacy_special_and_udiff_rows(tmp_path, day):
    date = pd.Timestamp(day)
    frozen = (
        ds.dataset(str(ROOT / "data/processed/fo_bhavcopy_2020_2026.parquet"), format="parquet")
        .to_table(filter=ds.field("trade_date") == date)
        .to_pandas()
    )
    output = tmp_path / "fo.parquet"
    rebuild_daily("fo", [date], ROOT / "data/raw", output, date, date, expected_rows=len(frozen))
    rebuilt = pd.read_parquet(output)
    keys = ["trade_date", "instrument", "symbol", "expiry", "strike", "option_type"]
    pd.testing.assert_frame_equal(
        rebuilt.sort_values(keys).reset_index(drop=True),
        frozen.sort_values(keys).reset_index(drop=True),
    )


@pytest.mark.reconstruction
def test_missing_liquidity_artifact_rebuilds_to_frozen_70_of_70(tmp_path):
    fo = ROOT / "data/processed/fo_bhavcopy_2020_2026.parquet"
    reference = pd.read_csv(ROOT / "data/metadata/universe_frozen_reference.csv")
    output = tmp_path / "liquidity_diagnostics.parquet"
    rebuilt = ensure_liquidity_diagnostics(output, fo, reference)
    frozen = pd.read_parquet(ROOT / "data/processed/universe/liquidity_diagnostics.parquet")
    assert len(rebuilt) == 1023
    keys = ["year", "symbol"]
    pd.testing.assert_frame_equal(
        rebuilt.sort_values(keys).reset_index(drop=True),
        frozen.sort_values(keys).reset_index(drop=True),
    )


def test_normal_runner_requires_frozen_point_in_time_chain(monkeypatch):
    assert final_chain_matches_frozen(final_runner.FINAL_CHAIN)
    monkeypatch.setattr(
        final_runner, "FINAL_CHAIN", ROOT / "data/processed/options/dynamic_option_chain.parquet"
    )
    with pytest.raises(RuntimeError, match="point-in-time option chain differs"):
        final_runner.load_inputs()


def test_final_chain_semantic_fingerprint_survives_parquet_reencoding(tmp_path):
    original = final_runner.FINAL_CHAIN
    reencoded = tmp_path / "point_in_time_option_chain.parquet"
    pd.read_parquet(original).to_parquet(reencoded, index=False, compression="zstd")
    assert sha256(original.read_bytes()).digest() != sha256(reencoded.read_bytes()).digest()
    assert final_chain_matches_frozen(reencoded)


def test_final_chain_semantic_fingerprint_rejects_material_change(tmp_path):
    changed = tmp_path / "changed_point_in_time_option_chain.parquet"
    frame = pd.read_parquet(final_runner.FINAL_CHAIN)
    frame.loc[0, "iv"] += 0.0001
    frame.to_parquet(changed, index=False)
    assert not final_chain_matches_frozen(changed)


@pytest.mark.slow
def test_missing_final_point_in_time_chain_rebuilds_from_evidence(tmp_path):
    output = tmp_path / "point_in_time_option_chain.parquet"
    ensure_final_chain(
        ROOT / "data/processed/options/dynamic_option_chain.parquet",
        ROOT / "data/processed/dividends_2020_2026.parquet",
        output,
        ROOT / "data/metadata/dividend_evidence.csv",
    )
    assert final_chain_matches_frozen(output)


@pytest.mark.slow
def test_canonical_runner_reproduces_frozen_final_outputs(tmp_path):
    summary, events, nav, folder = final_runner.run(tmp_path / "run")
    frozen = json.loads((ROOT / "outputs/audits/final_baseline/freeze_manifest.json").read_text())
    assert len(events) == frozen["events"] == 896
    assert nav.gross_nav.iloc[-1] == frozen["gross_final_nav_inr"] == 28_387_988.25
    assert abs(summary["total_return"] - 0.4193994125) < 1e-12
    assert abs(summary["cagr"] - 0.05691461100268391) < 1e-12
    assert abs(summary["max_drawdown"] + 0.09722826413065887) < 1e-12
    assert abs(json.loads((folder / "summary.json").read_text())["terminal_reconciliation"]) < 1e-6
    outputs = frozen["frozen_outputs_sha256"]
    assert (
        sha256((folder / "events.csv").read_bytes()).hexdigest()
        == outputs["results/final_baseline/events.csv"]
    )
    assert (
        sha256((folder / "daily_nav.csv").read_bytes()).hexdigest()
        == outputs["results/final_baseline/daily_nav.csv"]
    )


def test_submitted_contract_marks_cover_delta_sensitivities():
    path = ROOT / "data/processed/options/contract_marks.parquet"

    marks = pd.read_parquet(
        path,
        columns=[
            "mark_date",
            "symbol",
            "option_type",
            "option_strike",
            "option_expiry",
            "option_mark",
        ],
    )

    contract_columns = [
        "symbol",
        "option_type",
        "option_strike",
        "option_expiry",
    ]

    assert len(marks) == 69_832
    assert len(marks[contract_columns].drop_duplicates()) == 1_237
    assert not marks["option_mark"].isna().any()
    assert not marks.duplicated(["mark_date", *contract_columns]).any()


def test_freeze_manifest_is_self_consistent():
    """Every hash the manifest pins must resolve to a file that matches it."""
    import subprocess
    import sys

    result = subprocess.run(
        [sys.executable, str(ROOT / "tools/verify_manifest.py")], capture_output=True, text=True
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_tri_recovers_interior_required_session(tmp_path, monkeypatch):
    dates = pd.to_datetime(["2023-06-14", "2023-06-15", "2023-06-16"])
    path = tmp_path / "tri.parquet"
    pd.DataFrame(
        {
            "date": dates[[0, 2]],
            "index_name": ["Nifty 50"] * 2,
            "tri": [100.0, 102.0],
            "ntr": [1.0, 1.0],
        }
    ).to_parquet(path, index=False)
    requested = []

    class Client:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

    def fake_chunk(client, start, end):
        requested.append((start, end))
        return pd.DataFrame(
            {"date": [dates[1]], "index_name": ["Nifty 50"], "tri": [101.0], "ntr": [1.0]}
        )

    monkeypatch.setattr(benchmark_acquisition, "session", lambda: Client())
    monkeypatch.setattr(benchmark_acquisition, "get_tri_chunk", fake_chunk)
    result = benchmark_acquisition.ensure_tri(path, dates[0], dates[2], required_dates=dates)
    assert requested == [(dates[1], dates[1])]
    assert pd.DatetimeIndex(result.date).equals(pd.DatetimeIndex(dates))


def test_vix_recovers_interior_required_session(tmp_path, monkeypatch):
    # yfinance is a network client; its absence must not fail an offline test.
    yf = pytest.importorskip("yfinance")
    dates = pd.to_datetime(["2023-06-14", "2023-06-15", "2023-06-16"])
    path = tmp_path / "vix.parquet"
    pd.DataFrame(
        {
            "date": dates[[0, 2]],
            "open": [10.0, 12.0],
            "high": [11.0, 13.0],
            "low": [9.0, 11.0],
            "close": [10.0, 12.0],
        }
    ).to_parquet(path, index=False)
    requested = []

    def fake_download(ticker, start, end, auto_adjust, progress):
        requested.append((ticker, start, end))
        frame = pd.DataFrame(
            {"Open": [11.0], "High": [12.0], "Low": [10.0], "Close": [11.0]},
            index=pd.DatetimeIndex([dates[1]], name="Date"),
        )
        return frame

    monkeypatch.setattr(yf, "download", fake_download)
    result = benchmark_acquisition.ensure_vix(path, dates[0], dates[2], required_dates=dates)
    assert requested == [("^INDIAVIX", "2023-06-15", "2023-06-16")]
    assert pd.DatetimeIndex(result.date).equals(pd.DatetimeIndex(dates))
