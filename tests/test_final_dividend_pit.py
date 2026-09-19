from pathlib import Path

import numpy as np
import pandas as pd

from src.brindco_wheel import baseline_v4 as wheel
from src.brindco_wheel.dividend_pit import rebuild_point_in_time_chain

ROOT = Path(__file__).resolve().parents[1]


def test_dated_dividend_rule_includes_only_supported_information():
    trade_dates = [pd.Timestamp("2021-01-01"), pd.Timestamp("2021-01-04")]
    symbols = ["KNOWN", "LATER", "UNRESOLVED", "NO_PROOF"]
    rows, dividends = [], []
    ex_date, expiry = pd.Timestamp("2021-01-25"), pd.Timestamp("2021-01-28")
    for symbol in symbols:
        dividends.append(dict(symbol=symbol, ex_date=ex_date, dividend_per_share=2.0))
        for day in trade_dates:
            pv = 2.0 * np.exp(-0.06 * (ex_date - day).days / 365)
            rows.append(
                dict(
                    trade_date=day,
                    symbol=symbol,
                    expiry=expiry,
                    pv_dividends=pv,
                    n_dividends=1,
                    spot=100.0,
                    spot_adjusted=100.0 - pv,
                    close=3.0,
                    strike=95.0,
                    time_to_expiry=(expiry - day).days / 365,
                    option_type="PE",
                    iv=0.25,
                    delta=-0.25,
                    abs_delta=0.25,
                )
            )
    evidence = pd.DataFrame(
        [
            dict(
                symbol="KNOWN",
                ex_date=ex_date,
                selection_date=trade_dates[0],
                announcement_date=pd.Timestamp("2020-12-25"),
                entitlement_public_date=pd.Timestamp("2020-12-26"),
                information_status="KNOWN_AS_OF_TRADE",
                primary_source="dated",
                entitlement_source="dated",
            ),
            dict(
                symbol="LATER",
                ex_date=ex_date,
                selection_date=trade_dates[0],
                announcement_date=pd.Timestamp("2021-01-02"),
                entitlement_public_date=pd.NaT,
                information_status="NOT_KNOWN_AS_OF_TRADE",
                primary_source="dated",
                entitlement_source="",
            ),
            dict(
                symbol="UNRESOLVED",
                ex_date=ex_date,
                selection_date=trade_dates[0],
                announcement_date=pd.Timestamp("2020-12-25"),
                entitlement_public_date=pd.NaT,
                information_status="UNRESOLVED",
                primary_source="dated",
                entitlement_source="",
            ),
        ]
    )
    corrected, summary, changed = rebuild_point_in_time_chain(
        pd.DataFrame(rows), pd.DataFrame(dividends), evidence
    )
    for symbol, day, expected in [
        ("KNOWN", trade_dates[0], True),
        ("LATER", trade_dates[0], False),
        ("LATER", trade_dates[1], True),
        ("UNRESOLVED", trade_dates[0], False),
        ("UNRESOLVED", trade_dates[1], False),
        ("NO_PROOF", trade_dates[0], False),
    ]:
        row = corrected.loc[corrected.symbol.eq(symbol) & corrected.trade_date.eq(day)].iloc[0]
        assert bool(row.pv_dividends > 0) is expected
        assert row.n_dividends == int(expected)
    assert changed == 5
    assert summary.information_status.value_counts().to_dict() == {
        "KNOWN_AS_OF_TRADE": 1,
        "NOT_KNOWN_AS_OF_TRADE": 1,
        "UNRESOLVED": 1,
        "NO_DATED_EVIDENCE": 1,
    }


def test_real_itc_put_selection_moves_after_withholding_after_close_announcement():
    date = pd.Timestamp("2020-06-26")
    old = pd.read_parquet(ROOT / "data/processed/options/dynamic_option_chain.parquet")
    final = pd.read_parquet(ROOT / "data/processed/options/point_in_time_option_chain.parquet")
    state = {"ITC": wheel.make_wheel_state("ITC")}

    def choose(chain):
        day = chain.loc[chain.trade_date.eq(date) & chain.symbol.eq("ITC")]
        return wheel.get_portfolio_csp_candidates(day, state, date).iloc[0]

    previous, corrected = choose(old), choose(final)
    assert previous.strike == 175.0
    assert corrected.strike == 180.0
    assert previous.pv_dividends > 0
    assert corrected.pv_dividends == 0


def test_final_path_retains_adjusted_bharti_call():
    events = pd.read_csv(ROOT / "outputs/audits/final_baseline/final_events.csv")
    adjusted = events.loc[events.event.eq("OPTION_ADJUSTED_RIGHTS")]
    assert len(adjusted) == 1
    assert adjusted.iloc[0].strike == 628.20
    assert adjusted.iloc[0].lot_size == 1886
    called = events.loc[
        events.symbol.eq("BHARTIARTL")
        & events.event.eq("CALL_AWAY")
        & events.trade_date.eq("2021-09-30")
    ]
    assert len(called) == 1
    assert called.iloc[0].shares == 1886
    claim = events.loc[
        events.symbol.eq("BHARTIARTL") & events.event.eq("RIGHTS_ENTITLEMENT_ACCRUED")
    ]
    assert len(claim) == 1
    assert claim.iloc[0].shares == 132
    assert np.isclose(claim.iloc[0].rights_theoretical_value, 132 * 14 * 13.626667)
