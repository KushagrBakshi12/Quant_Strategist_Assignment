import pandas as pd
import pytest

from src.brindco_wheel import baseline_v4 as b
from src.brindco_wheel.economics import (
    accrue_cash_yield,
    cost_ledger,
    margin_daily,
    option_sale_stt_rate,
)


def test_hdfc_open_put_bonus_preserves_notional():
    s = b.make_wheel_state("HDFCBANK")
    s.update(
        state="SHORT_PUT",
        option_type="PE",
        option_strike=1960.0,
        option_expiry=pd.Timestamp("2025-08-28"),
        option_lot_size=550,
        option_lots=1,
        option_entry_price=20.0,
        cycle_premium_per_share=20.0,
    )
    a = pd.Series(dict(action_type="bonus", bonus_old=1, bonus_new=1))
    b.apply_open_option_corporate_action(s, a)
    assert s["option_strike"] == 980 and s["option_lot_size"] == 1100
    assert s["option_strike"] * s["option_lot_size"] == 1_078_000
    cash = pd.DataFrame(
        dict(trade_date=pd.to_datetime(["2025-08-28"]), symbol=["HDFCBANK"], close=[957.8])
    )
    s, record = b.settle_short_put_expiry(s, cash)
    assert record["event"] == "PUT_ASSIGNED" and record["shares"] == 1100
    assert record["stock_cashflow"] == -1_078_000


def test_partial_call_away_preserves_residual_shares():
    s = b.make_wheel_state("TEST")
    s.update(
        state="SHORT_CALL",
        shares=1200,
        share_entry_price=100.0,
        effective_cost_basis=90.0,
        option_type="CE",
        option_strike=120.0,
        option_expiry=pd.Timestamp("2025-01-30"),
        option_lot_size=500,
        option_lots=2,
    )
    cash = pd.DataFrame(
        dict(trade_date=pd.to_datetime(["2025-01-30"]), symbol=["TEST"], close=[130.0])
    )
    s, record = b.settle_short_call_expiry(s, cash)
    assert record["event"] == "PARTIAL_CALL_AWAY"
    assert record["stock_cashflow"] == 120_000
    assert s["state"] == "SHARES" and s["shares"] == 200


def test_cost_events_and_rate_boundaries():
    assert option_sale_stt_rate("2024-09-30") == 0.000625
    assert option_sale_stt_rate("2024-10-01") == 0.001
    assert option_sale_stt_rate("2026-04-01") == 0.0015
    events = pd.DataFrame(
        [
            dict(
                trade_date=pd.Timestamp("2025-01-02"),
                symbol="X",
                event="SELL_CSP",
                premium_cashflow=1000.0,
                stock_cashflow=0.0,
            ),
            dict(
                trade_date=pd.Timestamp("2025-01-30"),
                symbol="X",
                event="PUT_ASSIGNED",
                premium_cashflow=0.0,
                stock_cashflow=-100000.0,
            ),
        ]
    )
    cost = cost_ledger(events, 5)
    assert cost.iloc[0].stt_option_sale == 1.0
    assert cost.iloc[0].slippage_cost == 0.5
    assert cost.iloc[1].stamp_duty == pytest.approx(15.0)
    assert cost.iloc[1].stt_stock_delivery == 100.0


def test_yield_and_margin_are_nonnegative():
    nav = pd.DataFrame(
        dict(
            trade_date=pd.to_datetime(["2025-01-01", "2025-01-02"]),
            economic_cash=[1000.0, 1000.0],
            assignment_reserve=[200.0, 200.0],
            gross_nav=[1000.0, 1000.0],
        )
    )
    interest = accrue_cash_yield(nav, 0.05, False)
    assert interest.interest_cashflow.iloc[0] == 0
    assert interest.interest_cashflow.iloc[1] == pytest.approx(800 * 0.05 / 365.25)
    pos = pd.DataFrame(
        dict(
            trade_date=[pd.Timestamp("2025-01-01")],
            symbol=["X"],
            option_type=["PE"],
            option_strike=[10.0],
            option_expiry=[pd.Timestamp("2025-01-30")],
            option_lot_size=[20],
            option_lots=[1],
        )
    )
    margin = margin_daily(pos, nav)
    assert (margin.total_estimated_margin >= 0).all()
    assert margin.delivery_margin.eq(0).all()  # A far-dated option cannot be in delivery week.
