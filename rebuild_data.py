"""Validate and repair cached Brindco research data. Run: python rebuild_data.py."""

import argparse
import logging
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq

from src.brindco_wheel import logging_config
from src.brindco_wheel.acquisition import (
    CASH_COLUMNS,
    FO_COLUMNS,
    TRANSITION,
    acquire_dates,
    acquire_flat_cash_dates,
    acquire_flat_fo_dates,
)
from src.brindco_wheel.baseline_v4 import reconstruct_portfolio_positions, run_baseline
from src.brindco_wheel.benchmark_acquisition import ensure_tri, ensure_vix
from src.brindco_wheel.config import delta_sensitivity_configs
from src.brindco_wheel.corporate_actions import rebuild_actions
from src.brindco_wheel.dividend_pit import rebuild_point_in_time_chain
from src.brindco_wheel.option_chain import PRODUCTION_COLUMNS, build_option_chain
from src.brindco_wheel.rebuild_daily import rebuild_daily
from src.brindco_wheel.research_inputs import (
    final_chain_matches_frozen,
    load_required_calendar,
    require_final_inputs,
    require_research_input,
)
from src.brindco_wheel.universe import annual_schedule, full_year_diagnostics
from src.brindco_wheel.valuation import load_contract_marks

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
PERIOD_START = pd.Timestamp("2020-01-01")
PERIOD_END = pd.Timestamp("2026-06-30")

# NSE archive gaps verified during the original acquisition. The required
# session calendar is frozen separately from raw-cache manifests and processed
# market data, so deleting a file cannot shrink the expected date set.
CASH_CSV_UNAVAILABLE = {pd.Timestamp("2021-11-04")}
CASH_ZIP_UNAVAILABLE = {pd.Timestamp("2020-07-13")}
FO_YEAR_UNAVAILABLE = {
    pd.Timestamp(d)
    for d in [
        "2020-02-01",
        "2020-11-14",
        "2021-03-30",
        "2023-11-12",
        "2024-01-20",
        "2024-03-02",
        "2024-05-18",
    ]
}
FO_FLAT_UNAVAILABLE = {pd.Timestamp("2021-03-30")}
FO_CANONICAL_UNAVAILABLE = {pd.Timestamp("2020-12-28"), pd.Timestamp("2021-03-30")}
# The frozen F&O table used flat legacy ZIPs (including special sessions) and
# year-organized UDiFF files. Its research source omitted 2020-12-28 despite
# an available raw ZIP; changing that coverage would alter the frozen table.


def required_raw_dates(calendar, start, end, unavailable=()):
    """Required exchange sessions, independent of file counts and manifests."""
    dates = pd.to_datetime(calendar["date"]).dt.normalize()
    return pd.DatetimeIndex(
        dates[(dates >= start) & (dates <= end) & ~dates.isin(unavailable)]
        .drop_duplicates()
        .sort_values()
    )


def valid_parquet(
    path, columns, start=None, end=None, date_col=None, required_dates=None, expected_rows=None
):
    if not path.exists():
        return False
    try:
        q = pq.ParquetFile(path)
        if q.metadata.num_rows == 0 or not set(columns).issubset(q.schema.names):
            return False
        if expected_rows is not None and q.metadata.num_rows != expected_rows:
            return False
        if date_col:
            dates = pd.read_parquet(path, columns=[date_col])[date_col]
            if dates.isna().any() or dates.min() > start or dates.max() < end:
                return False
            if required_dates is not None and len(
                pd.DatetimeIndex(required_dates).difference(pd.DatetimeIndex(dates.unique()))
            ):
                return False
        return True
    except Exception:
        return False


def ensure_existing(path, columns, label, start=None, end=None, date_col=None):
    if not valid_parquet(path, columns, start, end, date_col):
        raise RuntimeError(
            f"{label}: canonical artifact missing/invalid: {path}. The frozen research transformation must be rebuilt from its source before strategy use."
        )
    logging.info("  ✓ %s — validated cache", label)


def assert_frozen_schedule(schedule, reference):
    """Require the exact 70 frozen selections and scores before promotion."""
    if len(schedule) != len(reference) or len(reference) != 10 * reference.backtest_year.nunique():
        raise AssertionError("Frozen annual universe has an unexpected selection count")
    keys = ["symbol", "backtest_year"]
    comparison = schedule.merge(
        reference,
        on=keys,
        how="outer",
        indicator=True,
        suffixes=("_rebuilt", "_reference"),
        validate="one_to_one",
    )
    if not comparison._merge.eq("both").all():
        raise AssertionError("Reconstructed annual universe differs from frozen selections")
    if (
        comparison.liquidity_score_rebuilt - comparison.liquidity_score_reference
    ).abs().max() > 1e-10:
        raise AssertionError("Reconstructed annual universe differs from frozen liquidity scores")


def ensure_liquidity_diagnostics(path, fo_path, reference, start_year=2020, end_year=2026):
    columns = ["year", "symbol", "liquidity_score", "active_at_year_end"]
    if not valid_parquet(path, columns):
        rebuilt = full_year_diagnostics(fo_path)
        trial = annual_schedule(fo_path, start_year, end_year, rebuilt)
        assert_frozen_schedule(trial, reference)
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(".building.parquet")
        rebuilt.to_parquet(temp, index=False)
        temp.replace(path)
        logging.info("  ✓ Rebuilt liquidity diagnostics from F&O")
    ensure_existing(path, columns, "Liquidity diagnostics")
    return pd.read_parquet(path)


def ensure_final_chain(chain, dividends, final_path, evidence_path, end=PERIOD_END):
    expected_rows = 257763 if end == PERIOD_END else None
    start = pd.Timestamp("2020-03-02")
    if not valid_parquet(
        final_path, PRODUCTION_COLUMNS, start, end, "trade_date", expected_rows=expected_rows
    ) or (end == PERIOD_END and not final_chain_matches_frozen(final_path)):
        require_research_input(
            evidence_path,
            [
                "symbol",
                "ex_date",
                "selection_date",
                "announcement_date",
                "entitlement_public_date",
                "information_status",
            ],
            "csv",
        )
        corrected, _, changed = rebuild_point_in_time_chain(
            pd.read_parquet(chain), pd.read_parquet(dividends), pd.read_csv(evidence_path)
        )
        if end == PERIOD_END and (len(corrected) != 257763 or changed != 18321):
            raise AssertionError("Rebuilt point-in-time chain differs from frozen candidate counts")
        final_path.parent.mkdir(parents=True, exist_ok=True)
        temp = final_path.with_suffix(".building.parquet")
        corrected.to_parquet(temp, index=False)
        if not valid_parquet(
            temp, PRODUCTION_COLUMNS, start, end, "trade_date", expected_rows=expected_rows
        ):
            raise AssertionError("Rebuilt point-in-time chain failed validation")
        if end == PERIOD_END and not final_chain_matches_frozen(temp):
            raise AssertionError("Rebuilt point-in-time chain differs from frozen fingerprint")
        temp.replace(final_path)
        logging.info("  ✓ Rebuilt final point-in-time option chain")
    ensure_existing(
        final_path, PRODUCTION_COLUMNS, "FINAL point-in-time option chain", start, end, "trade_date"
    )
    return final_path


def ensure_contract_marks(
    final_chain,
    cash_path,
    actions_path,
    rights_path,
    fo_path,
    marks_path,
):
    """Build compact exact-contract marks for all submitted delta sensitivities."""

    columns = [
        "mark_date",
        "symbol",
        "option_type",
        "option_strike",
        "option_expiry",
        "option_mark",
    ]

    chain = pd.read_parquet(final_chain)
    market = pd.read_parquet(cash_path)

    cash = market.loc[
        market.series.eq("EQ"),
        ["trade_date", "symbol", "close"],
    ].copy()

    actions = pd.read_parquet(actions_path)
    actions = actions.loc[actions.action_type.isin(["split", "bonus"])].copy()

    rights = pd.read_csv(
        rights_path,
        parse_dates=["ex_date", "expiry", "right_sale_date"],
    )

    actions = pd.concat(
        [actions, rights],
        ignore_index=True,
    )

    symbols = sorted(chain.symbol.unique())
    position_frames = []

    for scenario_name, cfg in delta_sensitivity_configs().items():
        cfg.validate()

        logging.info(
            "  Building required option positions for %s",
            scenario_name,
        )

        result, calendar = run_baseline(
            cfg,
            chain,
            cash,
            actions,
            market,
        )

        events = pd.DataFrame(result["trade_log"])

        if scenario_name == "baseline_25d_5bps":
            if len(calendar) != 1568 or len(events) != 896:
                raise AssertionError(
                    "Frozen strategy fingerprint changed while rebuilding contract marks"
                )

        positions = reconstruct_portfolio_positions(
            events,
            calendar,
            symbols,
        )
        position_frames.append(positions)

    all_positions = pd.concat(
        position_frames,
        ignore_index=True,
    )

    demand_columns = [
        "trade_date",
        "symbol",
        "option_type",
        "option_strike",
        "option_expiry",
    ]

    required_positions = (
        all_positions.loc[
            all_positions.option_type.notna(),
            demand_columns,
        ]
        .drop_duplicates()
        .reset_index(drop=True)
    )

    marks = load_contract_marks(
        required_positions,
        [fo_path],
    )

    key_columns = [
        "mark_date",
        "symbol",
        "option_type",
        "option_strike",
        "option_expiry",
    ]

    if marks.duplicated(key_columns).any():
        raise AssertionError("Rebuilt contract marks contain duplicate keys")

    if marks.empty:
        raise AssertionError("Rebuilt contract marks are empty")

    temp = marks_path.with_suffix(".building.parquet")
    marks_path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )
    marks.to_parquet(
        temp,
        index=False,
    )

    if not valid_parquet(
        temp,
        columns,
    ):
        raise AssertionError("Rebuilt contract marks failed validation")

    temp.replace(marks_path)

    logging.info(
        "  ✓ Rebuilt sensitivity-complete contract marks: %s rows",
        f"{len(marks):,}",
    )

    return marks_path


def main(start=PERIOD_START, end=PERIOD_END):
    logging_config.configure()
    if pd.Timestamp(start) != PERIOD_START or pd.Timestamp(end) != PERIOD_END:
        raise ValueError(
            "The frozen submission rebuild supports only 2020-01-01 through 2026-06-30"
        )
    logging.info("BRINDCO — DATA PIPELINE\nCoverage %s → %s", start.date(), end.date())
    require_final_inputs(DATA)
    calendar = load_required_calendar(DATA / "metadata/required_raw_sessions.csv", start, end)
    vix_calendar = load_required_calendar(
        DATA / "metadata/required_vix_sessions.csv", pd.Timestamp("2020-01-02"), end
    )
    cash_path = DATA / "processed/cash_bhavcopy_2020_2026.parquet"
    fo_path = DATA / "processed/fo_bhavcopy_2020_2026.parquet"
    tri_path = DATA / "processed/benchmarks/nifty50_tri_2020_2026.parquet"
    vix_path = DATA / "processed/benchmarks/india_vix_2020_2026.parquet"
    tri_dates = required_raw_dates(calendar, start, end)
    ensure_tri(tri_path, start, end, required_dates=tri_dates)
    # Known source-specific unavailable dates are excluded; cached files and
    # manifests cannot define their own expected coverage.
    raw_dates = {}
    for kind in ["cash", "fo"]:
        dates = required_raw_dates(
            calendar, start, end, CASH_CSV_UNAVAILABLE if kind == "cash" else FO_YEAR_UNAVAILABLE
        )
        raw_dates[kind] = dates
        logging.info("[%s/7] %s raw cache", 1 if kind == "cash" else 2, kind.upper())
        result = acquire_dates(
            kind, dates, DATA / "raw", DATA / f"metadata/{kind}_download_manifest_rebuild.csv"
        )
        logging.info(
            "  ✓ %s valid, %s downloaded",
            int(result.status.eq("exists").sum()),
            int(result.status.eq("downloaded").sum()),
        )
        if kind == "cash":
            flat_dates = required_raw_dates(calendar, start, end, CASH_ZIP_UNAVAILABLE)
            flat = acquire_flat_cash_dates(
                flat_dates,
                DATA / "raw/cash",
                DATA / "metadata/cash_flat_download_manifest_rebuild.csv",
            )
            logging.info(
                "  ✓ flat CASH cache complete: %s valid, %s downloaded",
                int(flat.status.eq("exists").sum()),
                int(flat.status.eq("downloaded").sum()),
            )
            raw_dates[kind] = flat_dates
        else:
            # The frozen canonical F&O table uses:
            #   pre-08-Jul-2024  -> flat legacy ZIPs
            #   08-Jul-2024+     -> year-organized UDiFF ZIPs
            #
            # Therefore the flat F&O cache only needs to cover the legacy period.
            legacy_end = min(end, TRANSITION - pd.Timedelta(days=1))

            if start <= legacy_end:
                flat_dates = required_raw_dates(
                    calendar,
                    start,
                    legacy_end,
                    FO_FLAT_UNAVAILABLE,
                )

                flat = acquire_flat_fo_dates(
                    flat_dates,
                    DATA / "raw/fo",
                    DATA / "metadata/fo_flat_download_manifest_rebuild.csv",
                )

                logging.info(
                    "  ✓ legacy flat F&O cache complete: %s valid, %s downloaded",
                    int(flat.status.eq("exists").sum()),
                    int(flat.status.eq("downloaded").sum()),
                )

            raw_dates[kind] = required_raw_dates(
                calendar,
                start,
                end,
                FO_CANONICAL_UNAVAILABLE,
            )

    for kind, path, columns in [("cash", cash_path, CASH_COLUMNS), ("fo", fo_path, FO_COLUMNS)]:
        expected_dates = raw_dates[kind]
        frozen_counts = {"cash": 4_032_332, "fo": 75_608_869}
        expected = frozen_counts[kind] if start == PERIOD_START and end == PERIOD_END else None
        if not valid_parquet(
            path,
            columns,
            start,
            end,
            "trade_date",
            required_dates=expected_dates,
            expected_rows=expected,
        ):
            rebuild_daily(
                kind, raw_dates[kind], DATA / "raw", path, start, end, expected_rows=expected
            )
        ensure_existing(path, columns, kind.upper() + " canonical", start, end, "trade_date")
    logging.info("[3/7] Corporate actions")
    ca_path = DATA / "metadata/corporate_actions/corporate_actions.parquet"
    if not valid_parquet(ca_path, ["symbol", "ex_date", "action_type", "dividend_per_share"]):
        ca_raw = require_research_input(
            DATA / "metadata/corporate_actions/nse_corporate_actions_raw.parquet",
            ["symbol", "series", "exDate", "recDate", "subject", "faceVal"],
            "parquet",
        )
        rebuild_actions(ca_raw, ca_path, start, end)
    ensure_existing(
        ca_path, ["symbol", "ex_date", "action_type", "dividend_per_share"], "Corporate actions"
    )
    dividend_path = DATA / "processed/dividends_2020_2026.parquet"
    if not valid_parquet(dividend_path, ["symbol", "ex_date", "dividend_per_share"]):
        actions = pd.read_parquet(ca_path)
        dividends = (
            actions.loc[
                actions.action_type.eq("dividend"),
                ["symbol", "ex_date", "record_date", "dividend_per_share", "purpose"],
            ]
            .sort_values(["ex_date", "symbol"])
            .drop_duplicates(["symbol", "ex_date", "dividend_per_share"])
            .reset_index(drop=True)
        )
        temp = dividend_path.with_suffix(".building.parquet")
        dividends.to_parquet(temp, index=False)
        temp.replace(dividend_path)
    ensure_existing(dividend_path, ["symbol", "ex_date", "dividend_per_share"], "Dividends")
    logging.info("[4/7] Historical lot sizes")
    ensure_existing(
        DATA / "processed/lot_sizes/lot_size_regimes_2020_2026.parquet",
        ["symbol", "expiry", "effective_from", "effective_to", "lot_size"],
        "Lot-size regimes",
    )
    logging.info("[5/7] Lagged annual universe")
    diagnostics = DATA / "processed/universe/liquidity_diagnostics.parquet"
    reference_path = require_research_input(
        DATA / "metadata/universe_frozen_reference.csv",
        ["symbol", "backtest_year", "liquidity_score", "formation_year", "formation_period"],
        "csv",
    )
    reference = pd.read_csv(reference_path)
    reference = reference.loc[reference.backtest_year.between(start.year, end.year)]
    diagnostics_frame = ensure_liquidity_diagnostics(
        diagnostics, fo_path, reference, start.year, end.year
    )
    schedule = annual_schedule(fo_path, start.year, end.year, diagnostics_frame)
    assert_frozen_schedule(schedule, reference)
    canonical = DATA / "processed/universe/universe_schedule.parquet"
    if valid_parquet(
        canonical, ["symbol", "backtest_year", "liquidity_score"], expected_rows=len(reference)
    ):
        saved = pd.read_parquet(canonical)
        assert_frozen_schedule(saved, reference)
        logging.info("  ✓ %s annual selections reproduce saved schedule", len(schedule))
    else:
        tmp = canonical.with_suffix(".tmp.parquet")
        schedule.to_parquet(tmp, index=False)
        tmp.replace(canonical)
        logging.info("  ✓ Rebuilt annual schedule")
    logging.info("[6/7] Dynamic option chain")
    chain = DATA / "processed/options/dynamic_option_chain.parquet"
    expected_chain_rows = 257763 if end == PERIOD_END else None
    if not valid_parquet(
        chain,
        PRODUCTION_COLUMNS,
        pd.Timestamp("2020-03-02"),
        end,
        "trade_date",
        expected_rows=expected_chain_rows,
    ):
        rebuilt = build_option_chain(
            fo_path,
            cash_path,
            canonical,
            DATA / "processed/lot_sizes/lot_size_regimes_2020_2026.parquet",
            DATA / "processed/dividends_2020_2026.parquet",
            end=str(end.date()),
        )
        if end == PERIOD_END and len(rebuilt) != 257763:
            raise AssertionError(f"Rebuilt option-chain count {len(rebuilt)} != frozen 257763")
        temp = chain.with_suffix(".building.parquet")
        rebuilt[PRODUCTION_COLUMNS].to_parquet(temp, index=False)
        if not valid_parquet(
            temp, PRODUCTION_COLUMNS, pd.Timestamp("2020-03-02"), end, "trade_date"
        ):
            raise AssertionError("Rebuilt chain failed validation")
        temp.replace(chain)
    ensure_existing(
        chain,
        [
            "trade_date",
            "symbol",
            "expiry",
            "strike",
            "option_type",
            "delta",
            "lot_size",
            "is_universe_member",
        ],
        "V3 option chain",
        pd.Timestamp("2020-03-02"),
        end,
        "trade_date",
    )
    if end == PERIOD_END and pq.ParquetFile(chain).metadata.num_rows != 257763:
        raise AssertionError("Unexpected frozen option-chain row count")
    final_chain = DATA / "processed/options/point_in_time_option_chain.parquet"
    ensure_final_chain(
        chain, dividend_path, final_chain, DATA / "metadata/dividend_evidence.csv", end
    )

    logging.info("  Contract marks")
    ensure_contract_marks(
        final_chain,
        cash_path,
        ca_path,
        DATA / "metadata/corporate_actions/option_rights_adjustments.csv",
        fo_path,
        DATA / "processed/options/contract_marks.parquet",
    )

    logging.info("[7/7] Benchmarks")
    ensure_existing(tri_path, ["date", "tri", "index_name"], "NIFTY 50 TRI", start, end, "date")
    ensure_vix(
        vix_path,
        pd.Timestamp("2020-01-02"),
        end,
        required_dates=pd.DatetimeIndex(vix_calendar.date),
    )
    ensure_existing(
        vix_path, ["date", "close"], "India VIX", pd.Timestamp("2020-01-02"), end, "date"
    )
    logging.info("DATA PIPELINE COMPLETE")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--start-date", default=str(PERIOD_START.date()))
    parser.add_argument("--end-date", default=str(PERIOD_END.date()))
    args = parser.parse_args()
    main(pd.Timestamp(args.start_date), pd.Timestamp(args.end_date))
