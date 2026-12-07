"""Run the Brindco NSE single-stock Wheel from cached research artifacts.

Edit the constants in this section, then run: python strategies/wheel_strategy.py
"""
# ============================== BACKTEST ==============================
START_DATE = "2020-03-02"
END_DATE = "2026-06-30"
INITIAL_CAPITAL = 20_000_000
# ============================== CONTRACTS =============================
PUT_TARGET_DELTA = 0.25
PUT_DELTA_MIN, PUT_DELTA_MAX = 0.20, 0.30
CALL_TARGET_DELTA = 0.25
CALL_DELTA_MIN, CALL_DELTA_MAX = 0.20, 0.30
MIN_DTE, MAX_DTE = 20, 35
PUT_LOTS = 1
CALL_STRIKE_ABOVE_COST_BASIS = True
# ============================== CAPITAL ===============================
CASH_BUFFER_PCT = 0.05
# ============================== EXECUTION =============================
INCLUDE_COSTS = True
SLIPPAGE_BPS = 5.0
# ZERO reproduces the notebook; FIXED is an explicit ex-ante scenario.
CASH_YIELD_MODE = "FIXED"
ASSUMED_CASH_RATE = 0.05
RESERVED_CASH_EARNS_YIELD = False
# ============================== OUTPUT ================================
SAVE_CHARTS = True

from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
import json,logging
import os
from datetime import datetime
from dataclasses import asdict
import numpy as np
import pandas as pd
from src.brindco_wheel.config import Config
from src.brindco_wheel.baseline import run_baseline,reconstruct_portfolio_positions
from src.brindco_wheel.valuation import dividend_ledger,load_contract_marks,mark_positions,daily_nav
from src.brindco_wheel.economics import cost_ledger,margin_daily,accrue_cash_yield
from src.brindco_wheel.analytics import performance,wheel_diagnostics,attribution,stress_episode,drawdown_episodes
from src.brindco_wheel.benchmarks import nifty_tri_nav,universe_buy_hold


def stage(number,label):
    logging.info("[%s/9] %s",number,label)


def load_inputs(config):
    base=ROOT/"data/processed"
    paths={"options":base/"options/dynamic_option_chain.parquet",
           "cash":base/"cash_bhavcopy_2020_2026.parquet",
           "corporate_actions":ROOT/"data/metadata/corporate_actions/corporate_actions.parquet",
           "dividends":base/"dividends_2020_2026.parquet",
           "universe":base/"universe/universe_schedule.parquet",
           "tri":base/"benchmarks/nifty50_tri_2020_2026.parquet",
           "vix":base/"benchmarks/india_vix_2020_2026.parquet"}
    missing=[str(p) for p in paths.values() if not p.exists()]
    if missing:raise FileNotFoundError("Missing required artifacts; run python rebuild_data.py: "+", ".join(missing))
    options=pd.read_parquet(paths["options"])
    cash=pd.read_parquet(paths["cash"],columns=["trade_date","symbol","series","close"])
    cash_eq=cash.loc[cash.series.eq("EQ"),["trade_date","symbol","close"]].sort_values(["trade_date","symbol"]).reset_index(drop=True)
    actions=pd.read_parquet(paths["corporate_actions"])
    actions=actions.loc[actions.action_type.isin(["split","bonus"])].sort_values(["symbol","ex_date"])
    dividends=pd.read_parquet(paths["dividends"])
    universe=pd.read_parquet(paths["universe"])
    tri=pd.read_parquet(paths["tri"])
    vix=pd.read_parquet(paths["vix"])
    start,end=pd.Timestamp(config.start_date),pd.Timestamp(config.end_date)
    if options.trade_date.min()>start or options.trade_date.max()<end:raise ValueError("Option chain lacks requested coverage")
    if cash_eq.trade_date.min()>start or cash_eq.trade_date.max()<end:raise ValueError("Cash data lacks requested coverage")
    if tri.date.min()>start or tri.date.max()<end:raise ValueError("Official NIFTY TRI lacks requested coverage")
    if options.duplicated(["trade_date","symbol","expiry","strike","option_type"]).any():raise ValueError("Duplicate option-chain contract keys")
    if cash_eq.duplicated(["trade_date","symbol"]).any():raise ValueError("Duplicate EQ keys")
    if options.lot_size.isna().any() or (options.lot_size<=0).any():raise ValueError("Invalid historical lot mapping")
    logging.info("Validated %s option rows, %s EQ rows, %s TRI rows",len(options),len(cash_eq),len(tri))
    return options,cash_eq,actions,dividends,universe,tri,vix


def plot_outputs(run_dir,nav,tri_nav,universe_nav):
    os.environ.setdefault("MPLCONFIGDIR",str(ROOT/"outputs/.matplotlib"))
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.style.use("seaborn-v0_8-whitegrid")
    fig,ax=plt.subplots(figsize=(11,5))
    ax.plot(nav.trade_date,nav.gross_nav,label="Wheel gross")
    ax.plot(nav.trade_date,nav.net_nav,label="Wheel net")
    ax.plot(tri_nav.trade_date,tri_nav.nav,label="NIFTY 50 TRI")
    ax.plot(universe_nav.trade_date,universe_nav.nav,label="Annual universe buy and hold")
    ax.set_ylabel("Portfolio value (INR)");ax.legend(frameon=False,ncol=2);fig.tight_layout()
    fig.savefig(run_dir/"equity_curve.png",dpi=160);plt.close(fig)
    fig,ax=plt.subplots(figsize=(11,3));ax.fill_between(nav.trade_date,nav.net_nav/nav.net_nav.cummax()-1,0,color="#b94848")
    ax.set_ylabel("Net drawdown");fig.tight_layout();fig.savefig(run_dir/"drawdown.png",dpi=160);plt.close(fig)
    fig,ax=plt.subplots(figsize=(11,3));ax.plot(nav.trade_date,nav.assignment_reserve/nav.net_nav,label="CSP reserve / NAV");ax.plot(nav.trade_date,nav.stock_market_value/nav.net_nav,label="Stock / NAV")
    ax.legend(frameon=False);fig.tight_layout();fig.savefig(run_dir/"capital_utilisation.png",dpi=160);plt.close(fig)
    fig,ax=plt.subplots(figsize=(11,4))
    for label,frame,col in [("Wheel net",nav,"net_nav"),("NIFTY TRI",tri_nav,"nav"),("Annual universe",universe_nav,"nav")]:
        ax.plot(frame.trade_date,frame[col]/frame[col].iloc[0],label=label)
    ax.set_ylabel("Growth of initial capital");ax.legend(frameon=False);fig.tight_layout()
    fig.savefig(run_dir/"benchmark_equity_curve.png",dpi=160);plt.close(fig)


def main():
    config=Config(start_date=START_DATE,end_date=END_DATE,initial_capital=INITIAL_CAPITAL,cash_buffer_pct=CASH_BUFFER_PCT,
        put_target_delta=PUT_TARGET_DELTA,put_delta_min=PUT_DELTA_MIN,put_delta_max=PUT_DELTA_MAX,
        call_target_delta=CALL_TARGET_DELTA,call_delta_min=CALL_DELTA_MIN,call_delta_max=CALL_DELTA_MAX,
        min_dte=MIN_DTE,max_dte=MAX_DTE,put_lots=PUT_LOTS,call_strike_above_basis=CALL_STRIKE_ABOVE_COST_BASIS,
        include_costs=INCLUDE_COSTS,slippage_bps=SLIPPAGE_BPS,cash_yield_mode=CASH_YIELD_MODE,
        assumed_cash_rate=ASSUMED_CASH_RATE,reserved_cash_earns_yield=RESERVED_CASH_EARNS_YIELD)
    config.validate()
    run_id=datetime.now().strftime("%Y%m%d_%H%M%S")
    run_dir=ROOT/"outputs/runs"/run_id;run_dir.mkdir(parents=True,exist_ok=True)
    log_dir=ROOT/"outputs/logs";log_dir.mkdir(parents=True,exist_ok=True)
    logging.basicConfig(level=logging.INFO,format="%(message)s",handlers=[logging.StreamHandler(),logging.FileHandler(log_dir/f"wheel_{run_id}.log")])
    logging.info("BRINDCO — SYSTEMATIC WHEEL BACKTEST")
    logging.info("Window %s → %s; capital ₹%s; costs %s; yield %s",START_DATE,END_DATE,f"{INITIAL_CAPITAL:,.0f}",INCLUDE_COSTS,CASH_YIELD_MODE)
    stage(1,"Checking cached data")
    try:
        options,cash_eq,actions,dividends,universe,tri,vix=load_inputs(config)
    except (FileNotFoundError,ValueError):
        logging.info("Required processed coverage is missing; checking raw cache and rebuilding affected artifacts")
        from rebuild_data import main as rebuild
        rebuild(pd.Timestamp("2020-01-01"),pd.Timestamp(END_DATE))
        options,cash_eq,actions,dividends,universe,tri,vix=load_inputs(config)
    stage(2,"Validating inputs")
    stage(3,"Loading annual universe and historical lots")
    stage(4,"Loading production option chain")
    stage(5,"Running frozen V3 Wheel")
    result,calendar=run_baseline(config,options,cash_eq,actions)
    trades=pd.DataFrame(result["trade_log"])
    if (START_DATE,END_DATE,INITIAL_CAPITAL,PUT_TARGET_DELTA,CALL_TARGET_DELTA,MIN_DTE,MAX_DTE,PUT_LOTS)==("2020-03-02","2026-06-30",20_000_000,.25,.25,20,35,1):
        assert len(calendar)==1568 and len(trades)==892
        assert abs(result["portfolio_state"]["cash"]-19_311_397.15)<.01
        assert abs(result["portfolio_state"]["reserved_cash"])<.01
        logging.info("V3 event and engine-cash regression passed")
    stage(6,"Marking daily stocks and short options")
    positions=reconstruct_portfolio_positions(trades,calendar,sorted(options.symbol.unique()))
    div=dividend_ledger(positions,dividends)
    raw=load_contract_marks(positions,[ROOT/"data/processed/fo_bhavcopy_2020_2026.parquet"])
    marked,fallback=mark_positions(positions,cash_eq,raw)
    nav=daily_nav(marked,trades,div,INITIAL_CAPITAL)
    if len(calendar)==1568 and len(trades)==892:
        assert len(div)==52 and abs(div.dividend_cashflow.sum()-405_149.25)<.01
        assert abs(nav.gross_nav.iloc[-1]-28_385_726.40)<.01
        logging.info("V3 gross NAV regression passed")
    logging.info("Option marks: %s exact, %s strict-prior fallbacks, 0 unresolved",int(marked.mark_source.eq("EXACT_RAW").sum()),len(fallback))
    stage(7,"Costs, estimated margin and cash yield")
    costs=cost_ledger(trades,SLIPPAGE_BPS)
    if not INCLUDE_COSTS:costs.loc[:,["brokerage","exchange_charges","sebi_fees","gst","stamp_duty","stt_option_sale","stt_stock_delivery","stt","slippage_cost","total_cost"]]=0.0
    daily_cost=costs.groupby("trade_date").total_cost.sum()
    nav["cost_cashflow"]=nav.trade_date.map(daily_cost).fillna(0.0)
    nav["cumulative_costs"]=nav.cost_cashflow.cumsum()
    yield_base=nav.copy();yield_base["economic_cash"]-=nav.cumulative_costs
    if CASH_YIELD_MODE=="RISK_FREE":raise FileNotFoundError("Historical risk-free series has not been configured; choose ZERO or clearly labeled FIXED scenario")
    rate=ASSUMED_CASH_RATE if CASH_YIELD_MODE=="FIXED" else 0.0
    interest=accrue_cash_yield(yield_base,rate,RESERVED_CASH_EARNS_YIELD)
    nav=nav.merge(interest,on="trade_date",validate="one_to_one")
    nav["net_nav"]=nav.gross_nav-nav.cumulative_costs+nav.cumulative_interest
    nav["net_economic_cash"]=nav.economic_cash-nav.cumulative_costs+nav.cumulative_interest
    margin=margin_daily(marked,nav)
    nav=nav.merge(margin[["trade_date","estimated_exchange_margin","delivery_margin","total_estimated_margin","margin_utilisation"]],on="trade_date",validate="one_to_one")
    nav["capital_utilisation"]=(nav.assignment_reserve+nav.stock_market_value)/nav.net_nav
    nav["free_cash_after_buffer"]=nav.net_economic_cash-nav.assignment_reserve-INITIAL_CAPITAL*CASH_BUFFER_PCT
    if (nav.free_cash_after_buffer < -.01).any():logging.warning("Net-of-cost cash falls below frozen V3 operational buffer on %s days",int((nav.free_cash_after_buffer<-.01).sum()))
    stage(8,"Performance, benchmarks and stress analysis")
    tri_nav=nifty_tri_nav(calendar,tri,INITIAL_CAPITAL)
    universe_nav=universe_buy_hold(calendar,universe,cash_eq,dividends,INITIAL_CAPITAL)
    cash_comparator=calendar[["trade_date"]].copy()
    cash_comparator["nav"]=INITIAL_CAPITAL*np.exp(rate*(cash_comparator.trade_date-cash_comparator.trade_date.iloc[0]).dt.days/365.25)
    comparison=pd.DataFrame([{"strategy":name,**performance(frame,"nav" if name!="Wheel net" else "net_nav",risk_free_annual=rate,initial_capital=INITIAL_CAPITAL)} for name,frame in [("Wheel net",nav),("NIFTY 50 TRI",tri_nav),("Annual universe buy and hold",universe_nav),("Assumed fixed-rate cash",cash_comparator)]])
    gross=performance(nav.rename(columns={"gross_nav":"nav"}),"nav")
    diag=wheel_diagnostics(trades)
    attribution_table=attribution(trades,marked,div,costs,nav.cumulative_interest.iloc[-1],INITIAL_CAPITAL,nav.net_nav.iloc[-1])
    stress,stress_positions,stress_events=stress_episode(nav,marked,trades,vix)
    per_name=trades.groupby("symbol",as_index=False).agg(events=("event","count"),option_premium=("premium_cashflow","sum"),stock_cashflow=("stock_cashflow","sum"))
    terminal=marked.loc[marked.trade_date.eq(marked.trade_date.max())].set_index("symbol")
    per_name["terminal_stock_value"]=per_name.symbol.map(terminal.stock_market_value).fillna(0.)
    per_name["terminal_option_value"]=per_name.symbol.map(terminal.short_option_market_value).fillna(0.)
    per_name["dividends"]=per_name.symbol.map(div.groupby("symbol").dividend_cashflow.sum()).fillna(0.)
    per_name["costs"]=per_name.symbol.map(costs.groupby("symbol").total_cost.sum()).fillna(0.)
    per_name["contribution_ex_interest"]=per_name.option_premium+per_name.stock_cashflow+per_name.terminal_stock_value+per_name.terminal_option_value+per_name.dividends-per_name.costs
    cycles=trades.groupby(["symbol","cycle_id"],as_index=False).agg(start_date=("trade_date","min"),last_event_date=("trade_date","max"),events=("event","count"),premium=("premium_cashflow","sum"),stock_cashflow=("stock_cashflow","sum"))
    cycles["duration_days"]=(cycles.last_event_date-cycles.start_date).dt.days
    drawdown=drawdown_episodes(nav)
    summary={"gross":gross,"net":performance(nav,"net_nav",risk_free_annual=rate,initial_capital=INITIAL_CAPITAL),"wheel":diag,
             "total_costs":float(costs.total_cost.sum()),"cash_interest":float(nav.cumulative_interest.iloc[-1]),
             "average_capital_utilisation":float(nav.capital_utilisation.mean()),
             "fallback_marks":len(fallback),"v3_trade_events":len(trades),"margin_model":"parameterized approximation"}
    stage(9,"Exporting review pack")
    (run_dir/"config.json").write_text(json.dumps(asdict(config),indent=2))
    (run_dir/"summary.json").write_text(json.dumps(summary,indent=2))
    pd.json_normalize(summary).to_csv(run_dir/"summary.csv",index=False)
    nav.to_csv(run_dir/"daily_nav.csv",index=False)
    marked.to_parquet(run_dir/"daily_positions.parquet",index=False)
    costs.to_csv(run_dir/"costs.csv",index=False)
    trade_export=trades.copy()
    for column in ["brokerage","exchange_charges","sebi_fees","gst","stamp_duty","stt_option_sale","stt_stock_delivery","stt","slippage_cost","total_cost"]:
        trade_export[column]=costs[column].to_numpy()
    trade_export["net_cashflow"]=trade_export.premium_cashflow+trade_export.stock_cashflow-trade_export.total_cost
    trade_export.to_csv(run_dir/"trades.csv",index=False)
    div.to_csv(run_dir/"dividends.csv",index=False)
    margin.to_csv(run_dir/"margin_daily.csv",index=False)
    comparison.to_csv(run_dir/"benchmark_comparison.csv",index=False)
    attribution_table.to_csv(run_dir/"pnl_attribution.csv",index=False)
    per_name.to_csv(run_dir/"per_underlying.csv",index=False)
    cycles.to_csv(run_dir/"cycles.csv",index=False)
    drawdown.to_csv(run_dir/"drawdown_episodes.csv",index=False)
    nav[["trade_date","net_nav","economic_cash","net_economic_cash","assignment_reserve","stock_market_value","short_option_market_value","estimated_exchange_margin","delivery_margin","total_estimated_margin","margin_utilisation","capital_utilisation","free_cash_after_buffer"]].to_csv(run_dir/"capital_utilisation.csv",index=False)
    fallback.to_csv(run_dir/"option_mark_fallbacks.csv",index=False)
    stress.to_csv(run_dir/"stress_episode.csv",index=False)
    stress.merge(tri_nav.rename(columns={"nav":"nifty_tri_nav"}),on="trade_date",how="left").to_csv(run_dir/"stress_vs_tri.csv",index=False)
    stress_positions.to_csv(run_dir/"stress_positions.csv",index=False)
    stress_events.to_csv(run_dir/"stress_events.csv",index=False)
    if SAVE_CHARTS:plot_outputs(run_dir,nav,tri_nav,universe_nav)
    if SAVE_CHARTS:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        fig,ax=plt.subplots(figsize=(9,4));ax.barh(attribution_table.component,attribution_table.rupees)
        ax.set_xlabel("Contribution (INR)");fig.tight_layout();fig.savefig(run_dir/"pnl_attribution.png",dpi=160);plt.close(fig)
    logging.info("BACKTEST COMPLETE — gross ₹%s; net ₹%s; CAGR %.2f%%; MDD %.2f%%",f"{nav.gross_nav.iloc[-1]:,.2f}",f"{nav.net_nav.iloc[-1]:,.2f}",summary["net"]["cagr"]*100,summary["net"]["max_drawdown"]*100)
    logging.info("Output: %s",run_dir)
    return summary


if __name__=="__main__":main()
