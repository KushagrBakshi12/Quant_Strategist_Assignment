"""Rebuild the validated monthly Wheel candidate chain from canonical data."""

import logging
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.dataset as ds
from scipy.optimize import brentq
from scipy.stats import norm
from tqdm import tqdm

logger = logging.getLogger(__name__)

PRODUCTION_COLUMNS = [
    "trade_date",
    "symbol",
    "backtest_year",
    "is_universe_member",
    "spot",
    "spot_adjusted",
    "expiry",
    "dte",
    "option_type",
    "strike",
    "moneyness",
    "open",
    "high",
    "low",
    "close",
    "settlement_price",
    "contracts",
    "turnover_lakh",
    "open_interest",
    "change_in_oi",
    "lot_size",
    "pv_dividends",
    "n_dividends",
    "time_to_expiry",
    "iv",
    "delta",
    "abs_delta",
    "lot_source",
    "lot_confidence",
    "lot_confidence_score",
]


def bs_price(spot, strike, time_to_expiry, rate, sigma, option_type):
    if spot <= 0 or strike <= 0 or time_to_expiry <= 0 or sigma <= 0:
        return np.nan
    sqrt_t = np.sqrt(time_to_expiry)
    d1 = (np.log(spot / strike) + (rate + 0.5 * sigma**2) * time_to_expiry) / (sigma * sqrt_t)
    d2 = d1 - sigma * sqrt_t
    if option_type == "CE":
        return spot * norm.cdf(d1) - strike * np.exp(-rate * time_to_expiry) * norm.cdf(d2)
    if option_type == "PE":
        return strike * np.exp(-rate * time_to_expiry) * norm.cdf(-d2) - spot * norm.cdf(-d1)
    return np.nan


def solve_iv(market_price, spot, strike, time_to_expiry, rate, option_type):
    if market_price <= 0 or spot <= 0 or strike <= 0 or time_to_expiry <= 0:
        return np.nan

    def objective(sigma):
        return bs_price(spot, strike, time_to_expiry, rate, sigma, option_type) - market_price

    try:
        return brentq(objective, 1e-4, 5.0, xtol=1e-8, maxiter=100)
    except (ValueError, RuntimeError):
        return np.nan


def bs_delta(spot, strike, time_to_expiry, rate, sigma, option_type):
    if pd.isna(sigma) or spot <= 0 or strike <= 0 or time_to_expiry <= 0:
        return np.nan
    d1 = (np.log(spot / strike) + (rate + 0.5 * sigma**2) * time_to_expiry) / (
        sigma * np.sqrt(time_to_expiry)
    )
    if option_type == "CE":
        return norm.cdf(d1)
    if option_type == "PE":
        return norm.cdf(d1) - 1
    return np.nan


def canonical_expiries(options: pd.DataFrame):
    history = (
        options[["trade_date", "symbol", "expiry"]]
        .drop_duplicates()
        .assign(expiry_month=lambda x: x.expiry.dt.to_period("M"))
        .groupby(["symbol", "expiry_month", "expiry"], as_index=False)
        .agg(observed_trading_days=("trade_date", "nunique"))
    )
    history = history.sort_values(
        ["symbol", "expiry_month", "observed_trading_days", "expiry"],
        ascending=[True, True, False, False],
    )
    return history.drop_duplicates(["symbol", "expiry_month"])[["symbol", "expiry"]]


def load_fo_options(path: Path, symbols: list[str], start, end):
    source = ds.dataset(str(path), format="parquet")
    table = source.to_table(
        columns=[
            "trade_date",
            "instrument",
            "symbol",
            "expiry",
            "strike",
            "option_type",
            "open",
            "high",
            "low",
            "close",
            "settlement_price",
            "contracts",
            "turnover_lakh",
            "open_interest",
            "change_in_oi",
        ],
        filter=(ds.field("instrument") == "OPTSTK")
        & ds.field("symbol").isin(symbols)
        & (ds.field("trade_date") >= pd.Timestamp(start))
        & (ds.field("trade_date") <= pd.Timestamp(end)),
    )
    return table.to_pandas()


def make_candidates(options, monthly, cash_spot, lots, dividends, rate, show_progress):
    x = options.merge(monthly, on=["symbol", "expiry"], how="inner")
    x["dte"] = (x.expiry - x.trade_date).dt.days
    x = x.loc[
        x.dte.between(20, 35) & x.contracts.ge(10) & x.open_interest.gt(0) & x.close.gt(0)
    ].copy()
    x = x.merge(cash_spot, on=["trade_date", "symbol"], how="left", validate="many_to_one")
    x["moneyness"] = x.strike / x.spot
    x = x.loc[
        x.spot.gt(0)
        & x.moneyness.between(0.80, 1.20)
        & (
            ((x.option_type == "PE") & (x.strike < x.spot))
            | ((x.option_type == "CE") & (x.strike > x.spot))
        )
    ].copy()
    x = x.merge(lots, on=["symbol", "expiry"], how="left")
    x = x.loc[x.trade_date.ge(x.effective_from) & x.trade_date.le(x.effective_to)].copy()
    if x.lot_size.isna().any() or x.lot_size.le(0).any():
        raise ValueError("Missing/invalid historical lot")
    periods = x[["trade_date", "symbol", "expiry", "dte"]].drop_duplicates()
    upcoming = periods.merge(
        dividends[["symbol", "ex_date", "dividend_per_share"]], on="symbol", how="left"
    )
    upcoming = upcoming.loc[
        upcoming.ex_date.gt(upcoming.trade_date) & upcoming.ex_date.le(upcoming.expiry)
    ].copy()
    upcoming["pv_dividend"] = upcoming.dividend_per_share * np.exp(
        -rate * (upcoming.ex_date - upcoming.trade_date).dt.days / 365
    )
    adjustment = upcoming.groupby(["trade_date", "symbol", "expiry"], as_index=False).agg(
        pv_dividends=("pv_dividend", "sum"), n_dividends=("ex_date", "count")
    )
    x = x.merge(adjustment, on=["trade_date", "symbol", "expiry"], how="left")
    x["pv_dividends"] = x.pv_dividends.fillna(0.0)
    x["n_dividends"] = x.n_dividends.fillna(0).astype(int)
    x["spot_adjusted"] = x.spot - x.pv_dividends
    x["time_to_expiry"] = x.dte / 365.0
    iterable = x.itertuples(index=False)
    if show_progress:
        iterable = tqdm(iterable, total=len(x), desc="Option IV/delta", unit="contract")
    iv = []
    delta = []
    for r in iterable:
        sigma = solve_iv(r.close, r.spot_adjusted, r.strike, r.time_to_expiry, rate, r.option_type)
        iv.append(sigma)
        delta.append(
            bs_delta(r.spot_adjusted, r.strike, r.time_to_expiry, rate, sigma, r.option_type)
        )
    x["iv"] = iv
    x["delta"] = delta
    x["abs_delta"] = x.delta.abs()
    x = x.rename(
        columns={
            "source": "lot_source",
            "confidence": "lot_confidence",
            "confidence_score": "lot_confidence_score",
        }
    )
    return x[PRODUCTION_COLUMNS]


def build_option_chain(
    fo_path: Path,
    cash_path: Path,
    universe_path: Path,
    lot_path: Path,
    dividend_path: Path,
    start="2020-03-02",
    end="2026-06-30",
    show_progress=True,
):
    u = pd.read_parquet(universe_path)
    symbols = sorted(u.symbol.unique())
    fo = load_fo_options(fo_path, symbols, start, end)
    fo["backtest_year"] = fo.trade_date.dt.year
    member = fo.merge(u[["symbol", "backtest_year"]], on=["symbol", "backtest_year"], how="inner")
    member["is_universe_member"] = True
    monthly_active = canonical_expiries(member)
    cash = pd.read_parquet(cash_path, columns=["trade_date", "symbol", "series", "close"])
    spot = (
        cash.loc[cash.series.eq("EQ"), ["trade_date", "symbol", "close"]]
        .rename(columns={"close": "spot"})
        .drop_duplicates(["trade_date", "symbol"])
    )
    lots = pd.read_parquet(lot_path)
    div = pd.read_parquet(dividend_path)
    active = make_candidates(member, monthly_active, spot, lots, div, 0.06, show_progress)
    sets = {y: set(g.symbol) for y, g in u.groupby("backtest_year")}
    post = []
    for previous, current in zip(sorted(sets)[:-1], sorted(sets)[1:]):
        exited = sets[previous] - sets[current]
        post.append(fo.loc[fo.backtest_year.eq(current) & fo.symbol.isin(exited)])
    post = pd.concat(post, ignore_index=True) if post else fo.iloc[:0]
    post["is_universe_member"] = False
    # Original post-exit preparation reused expiries observed while names
    # were active. The validated V3 repair extends TATAPOWER's 2026 cycle
    # from the full F&O history. Recreate that extension from source rows.
    full_monthly = canonical_expiries(fo)
    tatapower_extension = full_monthly.loc[
        full_monthly.symbol.eq("TATAPOWER") & full_monthly.expiry.dt.year.eq(2026)
    ]
    monthly_post = pd.concat(
        [monthly_active, tatapower_extension], ignore_index=True
    ).drop_duplicates()
    after = make_candidates(post, monthly_post, spot, lots, div, 0.06, show_progress)
    result = (
        pd.concat([active, after], ignore_index=True)
        .drop_duplicates()
        .sort_values(["trade_date", "symbol", "expiry", "option_type", "strike"])
        .reset_index(drop=True)
    )
    key = ["trade_date", "symbol", "expiry", "strike", "option_type"]
    if result.duplicated(key).any():
        raise ValueError("Duplicate option-chain contract key")
    logger.info(
        "Built chain %s rows (%s active, %s post-exit)", len(result), len(active), len(after)
    )
    return result
