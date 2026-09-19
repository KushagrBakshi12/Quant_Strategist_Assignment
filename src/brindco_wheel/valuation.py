"""Daily cash, dividend and exact-contract valuation for the Wheel."""

from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.dataset as ds

ALIASES = (("IBULHSGFIN", "SAMMAANCAP", "2024-07-26"), ("TATAMOTORS", "TMPV", "2025-10-24"))


def dividend_ledger(positions: pd.DataFrame, dividends: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for symbol, group in positions.groupby("symbol", sort=False):
        dates = pd.DatetimeIndex(group.trade_date)
        shares = group.shares.to_numpy()
        for div in dividends.loc[dividends.symbol.eq(symbol)].itertuples(index=False):
            ex_date = pd.Timestamp(div.ex_date)
            idx = dates.searchsorted(ex_date, side="left") - 1
            if idx >= 0 and shares[idx] > 0 and float(div.dividend_per_share) > 0:
                rows.append(
                    dict(
                        symbol=symbol,
                        ex_date=ex_date,
                        shares_held=int(shares[idx]),
                        dividend_per_share=float(div.dividend_per_share),
                        dividend_cashflow=int(shares[idx]) * float(div.dividend_per_share),
                        purpose=div.purpose,
                    )
                )
    return pd.DataFrame(
        rows,
        columns=[
            "symbol",
            "ex_date",
            "shares_held",
            "dividend_per_share",
            "dividend_cashflow",
            "purpose",
        ],
    )


def load_contract_marks(positions: pd.DataFrame, fo_year_paths: list[Path]) -> pd.DataFrame:
    demand = positions.loc[
        positions.option_type.notna(),
        ["trade_date", "symbol", "option_type", "option_strike", "option_expiry"],
    ].copy()
    keys = (
        demand[["symbol", "option_type", "option_strike", "option_expiry"]]
        .drop_duplicates()
        .rename(columns={"option_strike": "strike", "option_expiry": "expiry"})
    )
    symbols = sorted(keys.symbol.unique().tolist())
    tables = []
    for path in fo_year_paths:
        if not path.exists():
            raise FileNotFoundError(path)
        source = ds.dataset(str(path), format="parquet")
        settlement_col = (
            "settlement_price" if "settlement_price" in source.schema.names else "settle_price"
        )
        table = source.to_table(
            columns=[
                "trade_date",
                "instrument",
                "symbol",
                "expiry",
                "strike",
                "option_type",
                "close",
                settlement_col,
            ],
            filter=(ds.field("instrument") == "OPTSTK") & ds.field("symbol").isin(symbols),
        )
        if table.num_rows:
            tables.append(table.to_pandas().rename(columns={settlement_col: "settlement_price"}))
    if not tables:
        raise ValueError("No F&O marks for held options")
    raw = pd.concat(tables, ignore_index=True)
    raw = raw.merge(
        keys, on=["symbol", "option_type", "strike", "expiry"], how="inner", validate="many_to_one"
    )
    if raw.duplicated(["trade_date", "symbol", "option_type", "strike", "expiry"]).any():
        raise ValueError("Duplicate exact-contract F&O marks")
    raw["option_mark"] = raw["close"].where(raw["close"] > 0, raw["settlement_price"])
    raw = raw.rename(
        columns={"strike": "option_strike", "expiry": "option_expiry", "trade_date": "mark_date"}
    )
    return raw[
        ["mark_date", "symbol", "option_type", "option_strike", "option_expiry", "option_mark"]
    ]


def mark_positions(positions: pd.DataFrame, cash_eq: pd.DataFrame, raw_marks: pd.DataFrame):
    p = positions.copy()
    p["valuation_symbol"] = p.symbol
    for old, new, date in ALIASES:
        p.loc[p.symbol.eq(old) & p.trade_date.ge(pd.Timestamp(date)), "valuation_symbol"] = new
    prices = cash_eq[["trade_date", "symbol", "close"]].rename(
        columns={"symbol": "valuation_symbol", "close": "stock_close"}
    )
    p = p.merge(prices, on=["trade_date", "valuation_symbol"], how="left", validate="many_to_one")
    if p.loc[p.shares.gt(0), "stock_close"].isna().any():
        bad = p.loc[p.shares.gt(0) & p.stock_close.isna(), ["trade_date", "symbol"]]
        raise ValueError(f"Missing stock marks: {bad.head().to_dict('records')}")
    p["stock_market_value"] = p.shares * p.stock_close.fillna(0)
    key = ["symbol", "option_type", "option_strike", "option_expiry"]
    exact = raw_marks.rename(columns={"mark_date": "trade_date"})
    p = p.merge(exact, on=["trade_date"] + key, how="left", validate="one_to_one")
    p["mark_date"] = p.trade_date.where(p.option_mark.notna(), pd.NaT)
    p["mark_source"] = np.where(
        p.option_type.isna(), "NO_OPTION", np.where(p.option_mark.notna(), "EXACT_RAW", "MISSING")
    )
    missing = p.index[p.option_type.notna() & p.option_mark.isna()]
    if len(missing):
        histories = {
            k: g.sort_values("mark_date")
            for k, g in raw_marks.loc[raw_marks.option_mark.notna()].groupby(
                key, dropna=False, sort=False
            )
        }
        for idx in missing:
            row = p.loc[idx]
            group = histories.get(tuple(row[k] for k in key))
            if group is None:
                continue
            dates = pd.DatetimeIndex(group.mark_date)
            prior = dates.searchsorted(row.trade_date, side="left") - 1
            if prior >= 0:
                p.at[idx, "option_mark"] = float(group.iloc[prior].option_mark)
                p.at[idx, "mark_date"] = dates[prior]
                p.at[idx, "mark_source"] = "PRIOR_EXACT"
    unresolved = p.option_type.notna() & p.option_mark.isna()
    if unresolved.any():
        raise ValueError(
            f"Unresolved option marks: {p.loc[unresolved, ['trade_date'] + key].head().to_dict('records')}"
        )
    p["mark_age_days"] = (p.trade_date - p.mark_date).dt.days
    fallback = p.loc[p.mark_source.eq("PRIOR_EXACT")].copy()
    if not fallback.empty and not (fallback.mark_date < fallback.trade_date).all():
        raise AssertionError("Fallback must be strictly prior to required date")
    p["short_option_market_value"] = -p.option_mark.fillna(0) * p.option_lot_size * p.option_lots
    return p, fallback


def daily_nav(
    positions: pd.DataFrame, events: pd.DataFrame, dividends: pd.DataFrame, initial_capital: float
):
    daily = positions.groupby("trade_date", as_index=False).agg(
        stock_market_value=("stock_market_value", "sum"),
        short_option_market_value=("short_option_market_value", "sum"),
        open_options=("option_lots", lambda x: int((x > 0).sum())),
        shares=("shares", "sum"),
    )
    flows = events.groupby("trade_date", as_index=False)[
        ["premium_cashflow", "stock_cashflow"]
    ].sum()
    div = (
        dividends.groupby("ex_date", as_index=False)
        .dividend_cashflow.sum()
        .rename(columns={"ex_date": "trade_date"})
    )
    daily = (
        daily.merge(flows, on="trade_date", how="left")
        .merge(div, on="trade_date", how="left")
        .fillna({"premium_cashflow": 0, "stock_cashflow": 0, "dividend_cashflow": 0})
    )
    daily["economic_cash"] = (
        initial_capital
        + (daily.premium_cashflow + daily.stock_cashflow + daily.dividend_cashflow).cumsum()
    )
    daily["assignment_reserve"] = (
        positions.assign(
            reserve=np.where(
                positions.option_type.eq("PE"),
                positions.option_strike.fillna(0)
                * positions.option_lot_size
                * positions.option_lots,
                0,
            )
        )
        .groupby("trade_date")
        .reserve.sum()
        .to_numpy()
    )
    daily["gross_nav"] = (
        daily.economic_cash + daily.stock_market_value + daily.short_option_market_value
    )
    return daily
