from pathlib import Path

import pandas as pd
import pytest

from src.brindco_wheel.baseline_v4 import (
    apply_open_option_corporate_action,
    make_wheel_state,
    settle_short_call_expiry,
)
from src.brindco_wheel.economics import cost_ledger_v4
from src.brindco_wheel.valuation import mark_positions

ROOT = Path(__file__).resolve().parents[1]


def action():
    return pd.read_csv(
        ROOT / "data/metadata/corporate_actions/option_rights_adjustments.csv",
        parse_dates=["ex_date", "expiry", "right_sale_date"],
    ).iloc[0]


def open_call(shares=1851):
    state = make_wheel_state("BHARTIARTL")
    state.update(
        state="SHORT_CALL",
        shares=shares,
        share_entry_price=570.0,
        effective_cost_basis=560.0,
        option_type="CE",
        option_strike=640.0,
        option_expiry=pd.Timestamp("2021-09-30"),
        option_entry_price=8.0,
        option_lot_size=1851,
        option_lots=1,
    )
    return state


def test_rights_adjustment_and_coverage_then_call_away():
    state = apply_open_option_corporate_action(open_call(), action())
    assert state["option_strike"] == pytest.approx(628.20)
    assert state["option_lot_size"] == 1886
    assert state["rights_coverage_shortfall"] == 35
    assert state["option_entry_price"] * 1886 == pytest.approx(8.0 * 1851)
    state["shares"] += state.pop("rights_coverage_shortfall")
    cash = pd.DataFrame(
        [dict(trade_date=pd.Timestamp("2021-09-30"), symbol="BHARTIARTL", close=700.0)]
    )
    state, event = settle_short_call_expiry(state, cash)
    assert event["event"] == "CALL_AWAY"
    assert event["shares"] == 1886
    assert event["strike"] == pytest.approx(628.20)
    assert event["stock_cashflow"] == pytest.approx(1886 * 628.20)
    assert state["shares"] == 0 and state["state"] == "CASH"


def test_adjusted_call_away_leaves_only_true_residual_shares():
    state = apply_open_option_corporate_action(open_call(shares=1900), action())
    assert state["rights_coverage_shortfall"] == 0
    cash = pd.DataFrame(
        [dict(trade_date=pd.Timestamp("2021-09-30"), symbol="BHARTIARTL", close=700.0)]
    )
    state, event = settle_short_call_expiry(state, cash)
    assert event["event"] == "PARTIAL_CALL_AWAY"
    assert event["shares"] == 1886
    assert state["shares"] == 14 and state["state"] == "SHARES"
    assert state["effective_cost_basis"] == pytest.approx(560.0)


def test_adjusted_option_mark_uses_adjusted_contract_identity():
    positions = pd.DataFrame(
        [
            dict(
                trade_date=pd.Timestamp("2021-09-27"),
                symbol="BHARTIARTL",
                shares=1886,
                option_type="CE",
                option_strike=628.20,
                option_expiry=pd.Timestamp("2021-09-30"),
                option_lot_size=1886,
                option_lots=1,
            )
        ]
    )
    cash = pd.DataFrame(
        [dict(trade_date=pd.Timestamp("2021-09-27"), symbol="BHARTIARTL", close=722.55)]
    )
    raw = pd.DataFrame(
        [
            dict(
                mark_date=pd.Timestamp("2021-09-27"),
                symbol="BHARTIARTL",
                option_type="CE",
                option_strike=640.0,
                option_expiry=pd.Timestamp("2021-09-30"),
                option_mark=99.0,
            ),
            dict(
                mark_date=pd.Timestamp("2021-09-27"),
                symbol="BHARTIARTL",
                option_type="CE",
                option_strike=628.20,
                option_expiry=pd.Timestamp("2021-09-30"),
                option_mark=100.0,
            ),
        ]
    )
    marked, fallback = mark_positions(positions, cash, raw)
    assert fallback.empty
    assert marked.iloc[0].mark_source == "EXACT_RAW"
    assert marked.iloc[0].option_mark == pytest.approx(100.0)
    assert marked.iloc[0].short_option_market_value == pytest.approx(-188600.0)


def test_rights_sale_and_physical_delivery_use_distinct_stt_bases_and_rates():
    events = pd.DataFrame(
        [
            dict(
                trade_date=pd.Timestamp("2021-09-30"),
                symbol="BHARTIARTL",
                event="CALL_AWAY",
                premium_cashflow=0.0,
                stock_cashflow=1886 * 628.2,
                shares=1886,
                spot=700.0,
            ),
            dict(
                trade_date=pd.Timestamp("2021-10-05"),
                symbol="BHARTIARTL",
                event="RIGHTS_ENTITLEMENT_SOLD",
                premium_cashflow=0.0,
                stock_cashflow=132 * 204.95,
                shares=132,
                spot=204.95,
            ),
        ]
    )
    market = pd.DataFrame(
        [
            dict(
                trade_date=pd.Timestamp("2021-09-30"),
                symbol="BHARTIARTL",
                series="EQ",
                turnover=710_000.0,
                volume=1000,
            )
        ]
    )
    costs = cost_ledger_v4(events, market)
    assert costs.iloc[0].stt_stock_delivery == pytest.approx(1886 * 710 * 0.001)
    # 2021 option-sale STT rate = 0.05%.
    assert costs.iloc[1].stt_stock_delivery == pytest.approx(132 * 204.95 * 0.0005)
