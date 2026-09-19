"""Explicit scenario costs, estimated margin and cash interest.

These are stated approximations, not reconstructed historical broker statements.
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class CostRates:
    brokerage_per_option_order: float = 20.0
    exchange_option_premium_rate: float = 0.0003503
    sebi_turnover_rate: float = 0.000001
    gst_rate: float = 0.18
    stock_delivery_stt_rate: float = 0.001
    stock_purchase_stamp_rate: float = 0.00015


def option_sale_stt_rate(date) -> float:
    """STT on sale of options, applied to option premium."""
    date = pd.Timestamp(date)

    if date >= pd.Timestamp("2026-04-01"):
        return 0.0015  # 0.15%

    if date >= pd.Timestamp("2024-10-01"):
        return 0.0010  # 0.10%

    if date >= pd.Timestamp("2023-04-01"):
        return 0.000625  # 0.0625%

    return 0.0005  # 0.05%


def cost_ledger(
    events: pd.DataFrame, slippage_bps: float = 0.0, rates: CostRates = CostRates()
) -> pd.DataFrame:
    x = events[["trade_date", "symbol", "event", "premium_cashflow", "stock_cashflow"]].copy()
    option_sale = x.event.isin(["SELL_CSP", "SELL_COVERED_CALL"])
    delivery = x.event.isin(["PUT_ASSIGNED", "CALL_AWAY", "PARTIAL_CALL_AWAY"])
    option_turnover = x.premium_cashflow.where(option_sale, 0).clip(lower=0)
    stock_turnover = x.stock_cashflow.abs().where(delivery, 0)
    x["brokerage"] = np.where(option_sale, rates.brokerage_per_option_order, 0.0)
    x["exchange_charges"] = option_turnover * rates.exchange_option_premium_rate
    x["sebi_fees"] = (option_turnover + stock_turnover) * rates.sebi_turnover_rate
    x["gst"] = (x.brokerage + x.exchange_charges + x.sebi_fees) * rates.gst_rate
    x["stamp_duty"] = (
        stock_turnover.where(x.event.eq("PUT_ASSIGNED"), 0) * rates.stock_purchase_stamp_rate
    )
    x["stt_option_sale"] = [
        v * option_sale_stt_rate(d) for v, d in zip(option_turnover, x.trade_date)
    ]
    x["stt_stock_delivery"] = stock_turnover * rates.stock_delivery_stt_rate
    x["stt"] = x.stt_option_sale + x.stt_stock_delivery
    x["slippage_cost"] = option_turnover * slippage_bps / 10000
    cols = [
        "brokerage",
        "exchange_charges",
        "sebi_fees",
        "gst",
        "stamp_duty",
        "stt",
        "slippage_cost",
    ]
    x["total_cost"] = x[cols].sum(axis=1)
    return x


def cost_ledger_v4(
    events: pd.DataFrame,
    cash_market: pd.DataFrame,
    slippage_bps: float = 0.0,
    rates: CostRates = CostRates(),
) -> pd.DataFrame:
    """V4: use observed EQ market VWAP for physical-delivery STT.

    The public bhavcopy turnover/volume is a market VWAP proxy. Member/client
    settlement STT reports are unavailable; this is not an invoice-level figure.
    Other V3 rates and bases remain unchanged. Single assumed spot executions
    (rights coverage and entitlement sale) use their recorded execution price.
    """
    x = cost_ledger(events, slippage_bps, rates)
    deliver = x.event.isin(["PUT_ASSIGNED", "CALL_AWAY", "PARTIAL_CALL_AWAY"])
    normal = x.event.isin(["RIGHTS_COVERAGE_BUY", "RIGHTS_ENTITLEMENT_SOLD"])
    market = cash_market.loc[
        cash_market.series.eq("EQ"), ["trade_date", "symbol", "volume", "turnover"]
    ].copy()
    if market.duplicated(["trade_date", "symbol"]).any():
        raise ValueError("Duplicate cash-market VWAP keys")
    market["delivery_vwap"] = market.turnover / market.volume.replace(0, np.nan)
    x = x.merge(
        market[["trade_date", "symbol", "delivery_vwap"]],
        on=["trade_date", "symbol"],
        how="left",
        validate="many_to_one",
    )
    if x.loc[deliver, "delivery_vwap"].isna().any() or (x.loc[deliver, "delivery_vwap"] <= 0).any():
        raise ValueError("Missing delivery VWAP for physical stock settlement")
    shares = events.shares.reset_index(drop=True)
    x["delivery_quantity"] = np.where(deliver | normal, shares, 0).astype(int)
    x["stt_delivery_base"] = np.where(deliver, x.delivery_quantity * x.delivery_vwap, 0.0)
    x.loc[normal, "delivery_vwap"] = events.loc[normal, "spot"].to_numpy()
    x.loc[normal, "stt_delivery_base"] = x.loc[normal, "stock_cashflow"].abs().to_numpy()
    x["stt_stock_delivery"] = x.stt_delivery_base * rates.stock_delivery_stt_rate
    # NSE classifies on-market rights-entitlement sales under the STT entry
    # STT entry for sale of an option in securities. The dated rate schedule
    # in option_sale_stt_rate() is applied to the recorded sale date.
    # The sale remains a cash-market security transaction for other charges.
    rights_sale = x.event.eq("RIGHTS_ENTITLEMENT_SOLD")
    x.loc[rights_sale, "stt_stock_delivery"] = [
        value * option_sale_stt_rate(date)
        for value, date in zip(
            x.loc[rights_sale, "stt_delivery_base"], x.loc[rights_sale, "trade_date"]
        )
    ]
    x["stt"] = x.stt_option_sale + x.stt_stock_delivery
    # Retain V3's non-STT delivery bases; include the two new cash equity events.
    x.loc[normal, "sebi_fees"] = x.loc[normal, "stock_cashflow"].abs() * rates.sebi_turnover_rate
    x.loc[normal, "stamp_duty"] = np.where(
        x.loc[normal, "event"].eq("RIGHTS_COVERAGE_BUY"),
        x.loc[normal, "stock_cashflow"].abs() * rates.stock_purchase_stamp_rate,
        0.0,
    )
    x["gst"] = (x.brokerage + x.exchange_charges + x.sebi_fees) * rates.gst_rate
    cols = [
        "brokerage",
        "exchange_charges",
        "sebi_fees",
        "gst",
        "stamp_duty",
        "stt",
        "slippage_cost",
    ]
    x["total_cost"] = x[cols].sum(axis=1)
    return x


@dataclass(frozen=True)
class MarginRates:
    span_like_rate: float = 0.15
    exposure_rate: float = 0.035
    covered_call_risk_rate: float = 0.05
    delivery_escalation_rate: float = 0.20
    delivery_window_trading_days: int = 4


def margin_daily(
    positions: pd.DataFrame, nav: pd.DataFrame, rates: MarginRates = MarginRates()
) -> pd.DataFrame:
    p = positions.loc[
        positions.option_type.notna(),
        [
            "trade_date",
            "symbol",
            "option_type",
            "option_strike",
            "option_expiry",
            "option_lot_size",
            "option_lots",
        ],
    ].copy()
    p["notional"] = p.option_strike * p.option_lot_size * p.option_lots
    p["span_like_margin"] = p.notional * np.where(
        p.option_type.eq("PE"), rates.span_like_rate, rates.covered_call_risk_rate
    )
    p["exposure_margin"] = p.notional * rates.exposure_rate
    dates = pd.DatetimeIndex(nav.trade_date)
    p["sessions_to_expiry"] = [
        int(dates.searchsorted(expiry, side="right") - dates.searchsorted(date, side="right"))
        for date, expiry in zip(p.trade_date, p.option_expiry)
    ]
    p["calendar_days_to_expiry"] = (p.option_expiry - p.trade_date).dt.days
    near_expiry = p.sessions_to_expiry.le(
        rates.delivery_window_trading_days
    ) & p.calendar_days_to_expiry.le(7)
    p["delivery_margin"] = np.where(near_expiry, p.notional * rates.delivery_escalation_rate, 0.0)
    m = p.groupby("trade_date", as_index=False)[
        ["span_like_margin", "exposure_margin", "delivery_margin"]
    ].sum()
    m = (
        nav[["trade_date", "assignment_reserve", "gross_nav"]]
        .merge(m, on="trade_date", how="left")
        .fillna(0)
    )
    m["estimated_exchange_margin"] = m.span_like_margin + m.exposure_margin
    m["total_estimated_margin"] = m.estimated_exchange_margin + m.delivery_margin
    m["margin_utilisation"] = m.total_estimated_margin / m.gross_nav
    if (m[["assignment_reserve", "total_estimated_margin"]] < 0).any().any():
        raise AssertionError("Negative margin")
    return m


def capital_utilisation_daily(
    positions: pd.DataFrame,
    nav: pd.DataFrame,
    margin: pd.DataFrame,
    operating_buffer: float = 1_000_000.0,
) -> pd.DataFrame:
    """Construct the daily economic capital-utilisation ledger.

    CSP assignment reserve represents the full cash commitment for open puts.
    Stock market value represents capital deployed after assignment.

    Estimated exchange margin is reported separately and is not added to
    deployed capital, avoiding double counting of cash-secured puts and
    covered-call stock exposure.
    """

    stock = positions.groupby("trade_date", as_index=False).agg(
        stock_market_value=("stock_market_value", "sum")
    )

    x = nav[
        [
            "trade_date",
            "economic_cash",
            "assignment_reserve",
            "gross_nav",
        ]
    ].copy()

    x = x.merge(
        stock,
        on="trade_date",
        how="left",
        validate="one_to_one",
    )

    x = x.merge(
        margin[
            [
                "trade_date",
                "span_like_margin",
                "exposure_margin",
                "delivery_margin",
                "estimated_exchange_margin",
                "total_estimated_margin",
            ]
        ],
        on="trade_date",
        how="left",
        validate="one_to_one",
    )

    numeric = [
        "stock_market_value",
        "span_like_margin",
        "exposure_margin",
        "delivery_margin",
        "estimated_exchange_margin",
        "total_estimated_margin",
    ]

    x[numeric] = x[numeric].fillna(0.0)

    # Cash remaining after reserving enough to take delivery on every CSP.
    x["free_cash_before_buffer"] = x["economic_cash"] - x["assignment_reserve"]

    # Operating liquidity buffer.
    x["operating_buffer"] = np.minimum(
        operating_buffer,
        x["free_cash_before_buffer"].clip(lower=0.0),
    )

    x["free_cash"] = (x["free_cash_before_buffer"] - x["operating_buffer"]).clip(lower=0.0)

    # Economic capital deployed in Wheel positions.
    #
    # Do not add estimated option margin here:
    # - CSPs are already represented by full assignment reserve.
    # - Covered calls are already represented by stock exposure.
    x["capital_deployed"] = x["assignment_reserve"] + x["stock_market_value"]

    x["capital_committed"] = x["capital_deployed"] + x["operating_buffer"]

    x["idle_capital"] = (x["gross_nav"] - x["capital_committed"]).clip(lower=0.0)

    x["capital_utilisation_pct"] = np.where(
        x["gross_nav"] > 0,
        x["capital_deployed"] / x["gross_nav"],
        np.nan,
    )

    x["capital_commitment_pct"] = np.where(
        x["gross_nav"] > 0,
        x["capital_committed"] / x["gross_nav"],
        np.nan,
    )

    # Sanity checks.
    if (x["assignment_reserve"] < 0).any():
        raise AssertionError("Negative CSP assignment reserve")

    if (x["stock_market_value"] < 0).any():
        raise AssertionError("Negative stock market value")

    if (x["capital_deployed"] < 0).any():
        raise AssertionError("Negative deployed capital")

    if (x["capital_utilisation_pct"] < 0).any():
        raise AssertionError("Negative capital utilisation")

    return x


def accrue_cash_yield(
    nav: pd.DataFrame,
    annual_rate: float = 0.05,
    reserved_earns_yield: bool = False,
    operating_buffer: float = 0.0,
) -> pd.DataFrame:
    """Accrue interest on genuinely idle cash.

    Base-case assumption:
    - fixed ex-ante annual cash yield;
    - CSP assignment reserve earns no yield;
    - operating liquidity buffer earns no yield;
    - accrual uses actual calendar-day gaps between trading dates.

    This is a scenario assumption, not reconstructed historical T-bill income.
    """

    x = nav[["trade_date", "economic_cash", "assignment_reserve"]].copy()

    x["interest_eligible_cash"] = 0.0
    x["interest_cashflow"] = 0.0

    cumulative_interest = 0.0
    prior_date = None
    prior_cash = None
    prior_reserve = None

    for idx, row in x.iterrows():
        if prior_date is not None:
            days = (row.trade_date - prior_date).days

            reserve = 0.0 if reserved_earns_yield else prior_reserve

            eligible_cash = max(
                0.0,
                prior_cash + cumulative_interest - reserve - operating_buffer,
            )

            interest = eligible_cash * annual_rate * days / 365.25

            x.at[idx, "interest_eligible_cash"] = eligible_cash
            x.at[idx, "interest_cashflow"] = interest

            cumulative_interest += interest

        prior_date = row.trade_date
        prior_cash = row.economic_cash
        prior_reserve = row.assignment_reserve

    x["cumulative_interest"] = x["interest_cashflow"].cumsum()

    return x[
        [
            "trade_date",
            "interest_eligible_cash",
            "interest_cashflow",
            "cumulative_interest",
        ]
    ]
