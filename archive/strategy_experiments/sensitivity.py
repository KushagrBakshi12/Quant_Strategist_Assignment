"""Parameter sweep for strike delta and option-sale slippage scenarios."""
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
import argparse,itertools
from dataclasses import replace
from datetime import datetime
import pandas as pd
from src.brindco_wheel.config import Config
from src.brindco_wheel.baseline import run_baseline,reconstruct_portfolio_positions
from src.brindco_wheel.valuation import dividend_ledger,load_contract_marks,mark_positions,daily_nav
from src.brindco_wheel.economics import cost_ledger,accrue_cash_yield
from src.brindco_wheel.analytics import performance,wheel_diagnostics
from strategies.wheel_strategy_v3 import load_inputs


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--put-deltas',type=float,nargs='+',default=[.20,.30])
    parser.add_argument('--call-deltas',type=float,nargs='+',default=[.25])
    parser.add_argument('--slippage-bps',type=float,nargs='+',default=[0.,10.])
    parser.add_argument('--delta-half-width',type=float,default=.05)
    args=parser.parse_args()
    base=Config(include_costs=True,cash_yield_mode='FIXED')
    options,cash,actions,dividends,_,_,_=load_inputs(base)
    fo_paths=[ROOT/'data/processed/fo_bhavcopy_2020_2026.parquet']
    rows=[]
    combos=list(itertools.product(args.put_deltas,args.call_deltas,args.slippage_bps))
    for i,(put_delta,call_delta,slip) in enumerate(combos,1):
        print(f'[{i}/{len(combos)}] put={put_delta:.2f}, call={call_delta:.2f}, slippage={slip:g} bps',flush=True)
        cfg=replace(base,put_target_delta=put_delta,put_delta_min=put_delta-args.delta_half_width,put_delta_max=put_delta+args.delta_half_width,
                    call_target_delta=call_delta,call_delta_min=call_delta-args.delta_half_width,call_delta_max=call_delta+args.delta_half_width,slippage_bps=slip)
        cfg.validate()
        result,calendar=run_baseline(cfg,options,cash,actions)
        trades=pd.DataFrame(result['trade_log'])
        positions=reconstruct_portfolio_positions(trades,calendar,sorted(options.symbol.unique()))
        div=dividend_ledger(positions,dividends)
        marks=load_contract_marks(positions,fo_paths)
        marked,fallback=mark_positions(positions,cash,marks)
        nav=daily_nav(marked,trades,div,cfg.initial_capital)
        costs=cost_ledger(trades,slip)
        nav['cost']=nav.trade_date.map(costs.groupby('trade_date').total_cost.sum()).fillna(0.)
        nav['cumulative_costs']=nav.cost.cumsum()
        cash_base=nav.copy();cash_base['economic_cash']-=nav.cumulative_costs
        interest=accrue_cash_yield(cash_base,cfg.assumed_cash_rate,cfg.reserved_cash_earns_yield)
        nav=nav.merge(interest,on='trade_date')
        nav['net_nav']=nav.gross_nav-nav.cumulative_costs+nav.cumulative_interest
        p=performance(nav,'net_nav',risk_free_annual=cfg.assumed_cash_rate,initial_capital=cfg.initial_capital)
        w=wheel_diagnostics(trades)
        rows.append(dict(config_id=f'put{put_delta:.2f}_call{call_delta:.2f}_slip{slip:g}',put_delta=put_delta,call_delta=call_delta,
                         put_delta_min=cfg.put_delta_min,put_delta_max=cfg.put_delta_max,call_delta_min=cfg.call_delta_min,call_delta_max=cfg.call_delta_max,
                         slippage_bps=slip,final_nav=p['final_nav'],cagr=p['cagr'],volatility=p['volatility'],sharpe=p['sharpe'],
                         sortino=p['sortino'],max_drawdown=p['max_drawdown'],calmar=p['calmar'],assignment_rate=w['assignment_rate'],
                         callaway_rate=w['callaway_rate'],average_capital_utilisation=((nav.assignment_reserve+nav.stock_market_value)/nav.net_nav).mean(),
                         total_costs=costs.total_cost.sum(),cash_interest=nav.cumulative_interest.iloc[-1],fallback_marks=len(fallback)))
    out=ROOT/'outputs/runs'/f'sensitivity_{datetime.now():%Y%m%d_%H%M%S}.csv';out.parent.mkdir(parents=True,exist_ok=True)
    pd.DataFrame(rows).to_csv(out,index=False)
    print(f'Saved {out}')


if __name__=='__main__':main()
