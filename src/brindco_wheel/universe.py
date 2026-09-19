"""Lagged liquidity universe reconstructed from saved diagnostics and source bhavcopy.

2020 uses Jan–Feb warm-up; later years use the preceding full year.
"""

from pathlib import Path

import pandas as pd
import pyarrow.dataset as ds


def liquidity_diagnostics(
    fo_path: Path, start, end, min_coverage: float = 0.80, active_grace_days: int = 20
) -> pd.DataFrame:
    start, end = pd.Timestamp(start), pd.Timestamp(end)
    source = ds.dataset(str(fo_path), format="parquet")
    x = source.to_table(
        columns=[
            "trade_date",
            "instrument",
            "symbol",
            "contracts",
            "turnover_lakh",
            "open_interest",
        ],
        filter=(ds.field("instrument") == "OPTSTK")
        & (ds.field("trade_date") >= start)
        & (ds.field("trade_date") <= end),
    ).to_pandas()
    dates = x.trade_date.nunique()
    daily = x.groupby(["trade_date", "symbol"], as_index=False).agg(
        contracts=("contracts", "sum"),
        turnover_lakh=("turnover_lakh", "sum"),
        open_interest=("open_interest", "sum"),
        active_contracts=("contracts", "size"),
    )
    g = daily.groupby("symbol", as_index=False).agg(
        trading_days=("trade_date", "nunique"),
        median_daily_contracts=("contracts", "median"),
        mean_daily_contracts=("contracts", "mean"),
        median_daily_turnover_lakh=("turnover_lakh", "median"),
        mean_daily_turnover_lakh=("turnover_lakh", "mean"),
        median_daily_oi=("open_interest", "median"),
        mean_daily_oi=("open_interest", "mean"),
        median_active_contracts=("active_contracts", "median"),
        last_trade=("trade_date", "max"),
    )
    g["market_trading_days"] = dates
    g["coverage_ratio"] = g.trading_days / dates
    # Full-year saved diagnostics use >=80% coverage. The separate Jan-Feb
    # 2020 formation window uses >=90%, preserving the frozen warm-up.
    g = g.loc[g.coverage_ratio >= min_coverage].copy()
    for source_col, out_col in [
        ("median_daily_contracts", "contracts_pct"),
        ("median_daily_turnover_lakh", "turnover_pct"),
        ("median_daily_oi", "oi_pct"),
    ]:
        g[out_col] = g[source_col].rank(pct=True)
    g["liquidity_score"] = g[["contracts_pct", "turnover_pct", "oi_pct"]].mean(axis=1)
    g["active_at_period_end"] = g.last_trade.ge(
        daily.trade_date.max() - pd.Timedelta(days=active_grace_days)
    )
    return g


def full_year_diagnostics(fo_path: Path) -> pd.DataFrame:
    """Reproduce the six frozen formation-year diagnostic tables from F&O."""
    parts = []
    for year in range(2020, 2026):
        x = liquidity_diagnostics(fo_path, f"{year}-01-01", f"{year}-12-31")
        x = (
            x.loc[x.active_at_period_end]
            .rename(columns={"active_at_period_end": "active_at_year_end"})
            .drop(columns=["last_trade"])
        )
        x.insert(0, "year", year)
        x["year"] = x["year"].astype("int32")
        parts.append(x)
    return pd.concat(parts, ignore_index=True)


def annual_schedule(
    fo_path: Path,
    start_year: int,
    end_year: int,
    saved_diagnostics: pd.DataFrame | None = None,
    size: int = 10,
) -> pd.DataFrame:
    parts = []
    for year in range(start_year, end_year + 1):
        formation = year if year == 2020 else year - 1
        if year == 2020:
            g = liquidity_diagnostics(
                fo_path, "2020-01-01", "2020-02-29", min_coverage=0.90, active_grace_days=0
            )
            label = "2020-01-01 to 2020-02-29"
        elif saved_diagnostics is not None and formation in set(saved_diagnostics.year):
            g = saved_diagnostics.loc[saved_diagnostics.year.eq(formation)].copy()
            label = f"{formation} full year"
        else:
            g = liquidity_diagnostics(fo_path, f"{formation}-01-01", f"{formation}-12-31")
            label = f"{formation} full year"
        if "active_at_year_end" in g.columns:
            g = g.loc[g.active_at_year_end]
        else:
            g = g.loc[g.active_at_period_end]
        top = (
            g.sort_values(["liquidity_score", "symbol"], ascending=[False, True])
            .head(size)[["symbol", "liquidity_score"]]
            .copy()
        )
        if len(top) != size:
            raise ValueError(f"Only {len(top)} candidates for {year}")
        top["backtest_year"] = year
        top["formation_year"] = formation
        top["formation_period"] = label
        parts.append(top)
    return pd.concat(parts, ignore_index=True)
