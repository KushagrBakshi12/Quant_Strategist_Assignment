from pathlib import Path
import pandas as pd
import pytest
from src.brindco_wheel.config import Config
from src.brindco_wheel.baseline import run_baseline,reconstruct_portfolio_positions
from src.brindco_wheel.valuation import dividend_ledger,load_contract_marks,mark_positions,daily_nav
from src.brindco_wheel.universe import annual_schedule

ROOT=Path(__file__).resolve().parents[1]


@pytest.mark.slow
@pytest.mark.reconstruction
def test_full_frozen_v3_gross_regression():
    data=ROOT/"data/processed"
    options=pd.read_parquet(data/"options/dynamic_option_chain.parquet")
    cash=pd.read_parquet(data/"cash_bhavcopy_2020_2026.parquet",columns=["trade_date","symbol","series","close"])
    cash=cash.loc[cash.series.eq("EQ"),["trade_date","symbol","close"]].sort_values(["trade_date","symbol"]).reset_index(drop=True)
    actions=pd.read_parquet(ROOT/"data/metadata/corporate_actions/corporate_actions.parquet")
    actions=actions.loc[actions.action_type.isin(["split","bonus"])]
    result,calendar=run_baseline(Config(),options,cash,actions)
    events=pd.DataFrame(result["trade_log"])
    assert len(calendar)==1568 and len(events)==892
    assert result["portfolio_state"]["cash"]==pytest.approx(19_311_397.15,abs=.01)
    assert result["portfolio_state"]["reserved_cash"]==0
    settled=events.loc[events.event.isin(["PUT_EXPIRED_OTM","PUT_ASSIGNED","CALL_EXPIRED_OTM","CALL_AWAY","PARTIAL_CALL_AWAY"]),["trade_date","symbol"]]
    opened=events.loc[events.event.isin(["SELL_CSP","SELL_COVERED_CALL"]),["trade_date","symbol"]]
    assert settled.merge(opened,on=["trade_date","symbol"]).empty
    assert result["wheel_states"]["ICICIBANK"]["state"]=="SHORT_CALL"
    assert result["wheel_states"]["TATAPOWER"]["state"]=="CASH"
    positions=reconstruct_portfolio_positions(events,calendar,sorted(options.symbol.unique()))
    div=dividend_ledger(positions,pd.read_parquet(data/"dividends_2020_2026.parquet"))
    assert len(div)==52 and div.dividend_cashflow.sum()==pytest.approx(405_149.25,abs=.01)
    raw=load_contract_marks(positions,[data/"fo_bhavcopy_2020_2026.parquet"])
    marked,fallback=mark_positions(positions,cash,raw)
    assert len(fallback)==17 and (fallback.mark_date<fallback.trade_date).all()
    nav=daily_nav(marked,events,div,20_000_000)
    assert nav.gross_nav.iloc[-1]==pytest.approx(28_385_726.40,abs=.01)


@pytest.mark.reconstruction
def test_lagged_universe_reconstructs_saved_schedule():
    data=ROOT/"data/processed"
    diagnostics=pd.read_parquet(data/"universe/liquidity_diagnostics.parquet")
    schedule=annual_schedule(data/"fo_bhavcopy_2020_2026.parquet",2020,2026,diagnostics)
    saved=pd.read_parquet(data/"universe/universe_schedule.parquet")
    pd.testing.assert_frame_equal(schedule.reset_index(drop=True),saved.reset_index(drop=True))
