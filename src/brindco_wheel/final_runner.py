"""Production entry point for the frozen FINAL_BASELINE_V1 Wheel."""

import json
import logging
from datetime import datetime
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq

from . import logging_config, paths
from .analytics import (
    attribution,
    capital_statistics,
    cycle_log,
    cycle_statistics,
    drawdown_episodes,
    performance,
    portfolio_statistics,
    stress_episode,
    wheel_diagnostics,
)
from .baseline_v4 import reconstruct_portfolio_positions, run_baseline
from .benchmarks import nifty_tri_nav, universe_buy_hold
from .config import Config
from .economics import (
    accrue_cash_yield,
    capital_utilisation_daily,
    cost_ledger_v4,
    margin_daily,
)
from .research_inputs import (
    final_chain_matches_frozen,
    load_required_calendar,
    require_final_inputs,
    require_research_input,
)
from .valuation import daily_nav, dividend_ledger, mark_positions

logger = logging.getLogger(__name__)

# Re-exported: sensitivity_runner imports ROOT, and the reproduction test
# monkeypatches FINAL_CHAIN to prove the runner rejects a non-frozen chain.
ROOT = paths.REPO_ROOT
DATA = paths.DATA
FINAL_CHAIN = paths.FINAL_CHAIN
FINGERPRINT = {"days": 1568, "events": 896, "gross_nav": 28_387_988.25}


def require_processed(path, columns, rows=None):
    if not path.is_file():
        raise RuntimeError(
            f"Missing submitted processed artifact: {path}\nRun python3 rebuild_data.py to recover it."
        )
    try:
        parquet = pq.ParquetFile(path)
        if not set(columns).issubset(parquet.schema.names) or parquet.metadata.num_rows == 0:
            raise ValueError("schema or row count is invalid")
        if rows is not None and parquet.metadata.num_rows != rows:
            raise ValueError(f"expected {rows} rows, found {parquet.metadata.num_rows}")
    except Exception as exc:
        raise RuntimeError(
            f"Invalid submitted processed artifact: {path}: {exc}\nRun python3 rebuild_data.py to recover it."
        ) from exc
    return path


def load_inputs():
    """Load only stable submitted inputs; never trigger bulk raw downloads."""
    require_final_inputs(DATA)
    load_required_calendar(paths.REQUIRED_RAW_SESSIONS, "2020-01-01", "2026-06-30")
    require_research_input(
        paths.NSE_CORPORATE_ACTIONS_RAW,
        ["symbol", "series", "exDate", "recDate", "subject", "faceVal"],
        "parquet",
    )
    chain_path = require_processed(
        FINAL_CHAIN,
        [
            "trade_date",
            "symbol",
            "expiry",
            "strike",
            "option_type",
            "delta",
            "lot_size",
            "is_universe_member",
            "pv_dividends",
            "n_dividends",
        ],
        rows=257763,
    )
    if not final_chain_matches_frozen(chain_path):
        raise RuntimeError(
            f"Final point-in-time option chain differs from the frozen research fingerprint: {chain_path}"
        )
    cash_path = require_processed(
        paths.CASH_BHAVCOPY, ["trade_date", "symbol", "series", "close"], rows=4_032_332
    )
    marks_path = require_processed(
        paths.CONTRACT_MARKS,
        [
            "mark_date",
            "symbol",
            "option_type",
            "option_strike",
            "option_expiry",
            "option_mark",
        ],
    )
    actions_path = require_processed(
        paths.CORPORATE_ACTIONS, ["symbol", "ex_date", "action_type", "dividend_per_share"]
    )
    dividends_path = require_processed(paths.DIVIDENDS, ["symbol", "ex_date", "dividend_per_share"])
    chain = pd.read_parquet(chain_path)
    if chain.trade_date.min() > pd.Timestamp("2020-03-02") or chain.trade_date.max() < pd.Timestamp(
        "2026-06-30"
    ):
        raise RuntimeError("Final point-in-time option chain lacks frozen date coverage")
    if chain.duplicated(["trade_date", "symbol", "expiry", "strike", "option_type"]).any():
        raise RuntimeError("Final point-in-time option chain has duplicate contract keys")
    market = pd.read_parquet(cash_path)
    if market.trade_date.min() > pd.Timestamp(
        "2020-03-02"
    ) or market.trade_date.max() < pd.Timestamp("2026-06-30"):
        raise RuntimeError("Canonical CASH lacks frozen date coverage")
    cash = market.loc[market.series.eq("EQ"), ["trade_date", "symbol", "close"]].copy()
    actions = pd.read_parquet(actions_path)
    actions = actions.loc[actions.action_type.isin(["split", "bonus"])].copy()
    rights = pd.read_csv(
        paths.RIGHTS_ADJUSTMENTS, parse_dates=["ex_date", "expiry", "right_sale_date"]
    )
    actions = pd.concat([actions, rights], ignore_index=True)
    dividends = pd.read_parquet(dividends_path)
    return chain, market, cash, actions, rights, dividends, marks_path


def run(
    output_dir: Path | None = None,
    cfg: Config | None = None,
    enforce_fingerprint: bool = True,
):
    if cfg is None:
        cfg = Config()
    cfg.validate()
    chain, market, cash, actions, rights, dividends, marks_path = load_inputs()
    result, calendar = run_baseline(cfg, chain, cash, actions, market)
    events = pd.DataFrame(result["trade_log"])
    # Preserve the frozen rights accounting correction from run_final.py.
    for action in rights.itertuples(index=False):
        claim = events.event.eq("RIGHTS_ENTITLEMENT_ACCRUED") & events.symbol.eq(action.symbol)
        if claim.any():
            events.loc[claim, "rights_theoretical_value"] = (
                events.loc[claim, "shares"].astype(int)
                * int(action.rights_denominator)
                * float(action.theoretical_benefit_per_share)
            )
    positions = reconstruct_portfolio_positions(events, calendar, sorted(chain.symbol.unique()))
    div = dividend_ledger(positions, dividends)
    raw = pd.read_parquet(marks_path)
    marked, fallback = mark_positions(positions, cash, raw)
    nav = daily_nav(marked, events, div, cfg.initial_capital)
    nav["rights_asset_value"] = 0.0
    for event in events.loc[events.event.eq("RIGHTS_ENTITLEMENT_ACCRUED")].itertuples(index=False):
        sale_date = pd.Timestamp(
            rights.loc[rights.symbol.eq(event.symbol), "right_sale_date"].iloc[0]
        )
        nav.loc[
            nav.trade_date.between(event.trade_date, sale_date, inclusive="left"),
            "rights_asset_value",
        ] += float(event.rights_theoretical_value)
    nav["gross_nav"] += nav.rights_asset_value
    costs = cost_ledger_v4(
        events,
        market,
        cfg.slippage_bps,
    )
    nav["cost_cashflow"] = nav.trade_date.map(costs.groupby("trade_date").total_cost.sum()).fillna(
        0.0
    )
    nav["cumulative_costs"] = nav.cost_cashflow.cumsum()
    nav["after_costs_zero_yield"] = nav.gross_nav - nav.cumulative_costs
    economic = nav.copy()
    economic["economic_cash"] -= economic.cumulative_costs
    interest = accrue_cash_yield(
        economic,
        annual_rate=0.05,
        reserved_earns_yield=False,
        operating_buffer=cfg.initial_capital * cfg.cash_buffer_pct,
    )
    nav = nav.merge(interest, on="trade_date", validate="one_to_one")
    nav["after_costs_fixed_5_percent_scenario"] = (
        nav.after_costs_zero_yield + nav.cumulative_interest
    )
    margin = margin_daily(marked, nav)
    capital = capital_utilisation_daily(
        positions=marked,
        nav=nav,
        margin=margin,
        operating_buffer=cfg.initial_capital * cfg.cash_buffer_pct,
    )
    nav = nav.merge(
        margin[
            [
                "trade_date",
                "estimated_exchange_margin",
                "delivery_margin",
                "total_estimated_margin",
                "margin_utilisation",
            ]
        ],
        on="trade_date",
        validate="one_to_one",
    )
    terminal = marked.loc[marked.trade_date.eq(marked.trade_date.max())]
    calculated = (
        nav.economic_cash.iloc[-1]
        + terminal.stock_market_value.sum()
        + terminal.short_option_market_value.sum()
        + nav.rights_asset_value.iloc[-1]
    )
    if abs(calculated - nav.gross_nav.iloc[-1]) > 1e-6:
        raise AssertionError("FINAL_BASELINE_V1 terminal accounting does not reconcile")
    if not marked.loc[marked.option_type.notna(), "option_mark"].notna().all():
        raise AssertionError("FINAL_BASELINE_V1 has unresolved option marks")
    if enforce_fingerprint:
        if (
            len(calendar) != FINGERPRINT["days"]
            or len(events) != FINGERPRINT["events"]
            or abs(nav.gross_nav.iloc[-1] - FINGERPRINT["gross_nav"]) > 0.005
        ):
            raise AssertionError("FINAL_BASELINE_V1 frozen strategy fingerprint changed")
    summary = performance(nav.rename(columns={"gross_nav": "nav"}), "nav")

    # ------------------------------------------------------------
    # Report-ready analytics. These consume the completed canonical
    # backtest outputs; they do not alter strategy mechanics.
    # ------------------------------------------------------------

    performance_rows = []

    for scenario, column in [
        ("gross_zero_yield", "gross_nav"),
        ("after_cost_zero_yield", "after_costs_zero_yield"),
        (
            "after_cost_assumed_5pct_cash_yield",
            "after_costs_fixed_5_percent_scenario",
        ),
    ]:
        metrics = performance(
            nav,
            column=column,
            initial_capital=cfg.initial_capital,
        )
        metrics["scenario"] = scenario
        performance_rows.append(metrics)

    performance_table = pd.DataFrame(performance_rows)

    diagnostics_table = pd.DataFrame([wheel_diagnostics(events)])

    cycles = cycle_log(events)

    portfolio_stats_table = pd.DataFrame(
        [
            {
                **portfolio_statistics(
                    nav,
                    column="gross_nav",
                    initial_capital=cfg.initial_capital,
                ),
                "scenario": "gross_zero_yield",
            },
            {
                **portfolio_statistics(
                    nav,
                    column="after_costs_zero_yield",
                    initial_capital=cfg.initial_capital,
                ),
                "scenario": "after_cost_zero_yield",
            },
            {
                **portfolio_statistics(
                    nav,
                    column="after_costs_fixed_5_percent_scenario",
                    initial_capital=cfg.initial_capital,
                ),
                "scenario": "after_cost_assumed_5pct_cash_yield",
            },
        ]
    )

    cycle_stats_table = pd.DataFrame([cycle_statistics(cycles)])

    capital_stats_table = pd.DataFrame([capital_statistics(capital)])

    drawdowns = drawdown_episodes(
        nav,
        column="after_costs_zero_yield",
    )

    pnl_attribution = attribution(
        events=events,
        positions=marked,
        dividends=div,
        costs=costs,
        interest=float(nav.cumulative_interest.iloc[-1]),
        initial_capital=cfg.initial_capital,
        final_nav=float(nav.after_costs_fixed_5_percent_scenario.iloc[-1]),
    )

    # Per-underlying attribution using the same economic components
    # that can be assigned unambiguously to individual symbols.
    terminal = marked.loc[marked.trade_date.eq(marked.trade_date.max())]

    underlying_rows = []

    for symbol in sorted(events.symbol.dropna().unique()):
        ev = events.loc[events.symbol.eq(symbol)]
        pos_terminal = terminal.loc[terminal.symbol.eq(symbol)]
        div_symbol = div.loc[div.symbol.eq(symbol)]

        put_premium = float(ev.loc[ev.event.eq("SELL_CSP"), "premium_cashflow"].sum())
        call_premium = float(
            ev.loc[
                ev.event.eq("SELL_COVERED_CALL"),
                "premium_cashflow",
            ].sum()
        )
        stock_leg = float(ev.stock_cashflow.sum() + pos_terminal.stock_market_value.sum())
        dividend_pnl = float(div_symbol.dividend_cashflow.sum())

        symbol_costs = float(costs.loc[costs.symbol.eq(symbol), "total_cost"].sum())

        terminal_option = float(pos_terminal.short_option_market_value.sum())

        underlying_rows.append(
            {
                "symbol": symbol,
                "put_premium": put_premium,
                "call_premium": call_premium,
                "stock_delivery_and_terminal_value": stock_leg,
                "dividends": dividend_pnl,
                "transaction_costs": -symbol_costs,
                "terminal_short_option_liability": terminal_option,
                "total_attributable_pnl": (
                    put_premium
                    + call_premium
                    + stock_leg
                    + dividend_pnl
                    - symbol_costs
                    + terminal_option
                ),
            }
        )

    underlying_attribution = pd.DataFrame(underlying_rows)

    tri = pd.read_parquet(DATA / "processed/benchmarks/nifty50_tri_2020_2026.parquet")
    universe = pd.read_parquet(DATA / "processed/universe/universe_schedule.parquet")
    vix = pd.read_parquet(DATA / "processed/benchmarks/india_vix_2020_2026.parquet")

    calendar_df = calendar[["trade_date"]].copy()
    calendar_df["trade_date"] = pd.to_datetime(calendar_df["trade_date"])

    nifty_benchmark = nifty_tri_nav(
        calendar_df,
        tri,
        cfg.initial_capital,
    ).rename(columns={"nav": "nifty50_tri_nav"})

    universe_benchmark = universe_buy_hold(
        calendar_df,
        universe,
        cash,
        dividends,
        cfg.initial_capital,
        corporate_actions=actions,
    ).rename(columns={"nav": "selected_universe_buy_hold_nav"})

    benchmark_nav = (
        nav[
            [
                "trade_date",
                "gross_nav",
                "after_costs_zero_yield",
                "after_costs_fixed_5_percent_scenario",
            ]
        ]
        .merge(
            nifty_benchmark,
            on="trade_date",
            validate="one_to_one",
        )
        .merge(
            universe_benchmark,
            on="trade_date",
            validate="one_to_one",
        )
    )

    benchmark_rows = []

    for benchmark, column in [
        ("wheel_after_cost", "after_costs_zero_yield"),
        ("nifty50_tri", "nifty50_tri_nav"),
        (
            "selected_universe_buy_hold",
            "selected_universe_buy_hold_nav",
        ),
    ]:
        metrics = performance(
            benchmark_nav,
            column=column,
            initial_capital=cfg.initial_capital,
        )
        metrics["benchmark"] = benchmark
        benchmark_rows.append(metrics)

    benchmark_comparison = pd.DataFrame(benchmark_rows)

    stress_nav, stress_positions, stress_events = stress_episode(
        nav,
        marked,
        events,
        vix,
        start="2020-03-03",
        end="2020-03-23",
    )

    # One daily stress file is convenient for report/chart consumption.
    stress_march_2020 = stress_nav.copy()

    stress_position_summary = stress_positions.groupby("trade_date", as_index=False).agg(
        assigned_share_positions=("shares", lambda x: int((x > 0).sum())),
        short_option_positions=(
            "option_type",
            lambda x: int(x.notna().sum()),
        ),
        stock_market_value=("stock_market_value", "sum"),
        short_option_market_value=(
            "short_option_market_value",
            "sum",
        ),
    )

    stress_event_summary = (
        stress_events.groupby("trade_date").size().rename("event_count").reset_index()
    )

    stress_march_2020 = stress_march_2020.merge(
        stress_position_summary,
        on="trade_date",
        how="left",
    ).merge(
        stress_event_summary,
        on="trade_date",
        how="left",
    )

    if output_dir is None:
        if cfg.sizing_mode == "FIXED":
            run_name = f"final_baseline_v1_{datetime.now():%Y%m%d_%H%M%S}"
        else:
            cap_pct = int(round(cfg.max_assignment_pct_per_symbol * 100))
            run_name = f"capital_efficient_{cap_pct}pct_{datetime.now():%Y%m%d_%H%M%S}"
        output_dir = paths.RUNS / run_name
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=False)
    events.to_csv(output_dir / "events.csv", index=False)
    nav.to_csv(output_dir / "daily_nav.csv", index=False)
    marked.to_parquet(output_dir / "daily_positions.parquet", index=False)
    costs.to_csv(output_dir / "costs.csv", index=False)
    capital.to_csv(output_dir / "capital_utilisation.csv", index=False)
    div.to_csv(output_dir / "dividends.csv", index=False)

    performance_table.to_csv(
        output_dir / "performance.csv",
        index=False,
    )
    portfolio_stats_table.to_csv(
        output_dir / "portfolio_statistics.csv",
        index=False,
    )
    cycle_stats_table.to_csv(
        output_dir / "cycle_statistics.csv",
        index=False,
    )
    capital_stats_table.to_csv(
        output_dir / "capital_statistics.csv",
        index=False,
    )
    diagnostics_table.to_csv(
        output_dir / "wheel_diagnostics.csv",
        index=False,
    )
    cycles.to_csv(
        output_dir / "cycle_log.csv",
        index=False,
    )
    drawdowns.to_csv(
        output_dir / "drawdown_episodes.csv",
        index=False,
    )
    pnl_attribution.to_csv(
        output_dir / "pnl_attribution.csv",
        index=False,
    )
    underlying_attribution.to_csv(
        output_dir / "underlying_attribution.csv",
        index=False,
    )
    stress_march_2020.to_csv(
        output_dir / "stress_march_2020.csv",
        index=False,
    )
    benchmark_nav.to_csv(
        output_dir / "benchmark_nav.csv",
        index=False,
    )
    benchmark_comparison.to_csv(
        output_dir / "benchmark_comparison.csv",
        index=False,
    )

    (output_dir / "summary.json").write_text(
        json.dumps(
            {
                "baseline": (
                    "FINAL_BASELINE_V1" if cfg.sizing_mode == "FIXED" else "CAPITAL_EFFICIENT"
                ),
                "sizing_mode": cfg.sizing_mode,
                "max_assignment_pct_per_symbol": cfg.max_assignment_pct_per_symbol,
                "starting_capital": cfg.initial_capital,
                "ending_gross_nav": float(nav.gross_nav.iloc[-1]),
                "events": len(events),
                "total_return": float(summary["total_return"]),
                "cagr": float(summary["cagr"]),
                "max_drawdown": float(summary["max_drawdown"]),
                "terminal_reconciliation": float(calculated - nav.gross_nav.iloc[-1]),
                "strict_prior_option_marks": len(fallback),
            },
            indent=2,
        )
    )
    run_label = "FINAL_BASELINE_V1" if cfg.sizing_mode == "FIXED" else "CAPITAL_EFFICIENT"

    logger.info(
        "%s — gross NAV ₹%s; events %s; output %s",
        run_label,
        f"{nav.gross_nav.iloc[-1]:,.2f}",
        len(events),
        output_dir,
    )

    return summary, events, nav, output_dir


if __name__ == "__main__":
    logging_config.configure()
    summary, events, nav, output_dir = run()

    perf = pd.read_csv(output_dir / "portfolio_statistics.csv")
    diag = pd.read_csv(output_dir / "wheel_diagnostics.csv").iloc[0]
    cycle = pd.read_csv(output_dir / "cycle_statistics.csv").iloc[0]
    cap = pd.read_csv(output_dir / "capital_statistics.csv").iloc[0]
    bench = pd.read_csv(output_dir / "benchmark_comparison.csv")
    attr = pd.read_csv(output_dir / "pnl_attribution.csv")

    def perf_row(name):
        return perf.loc[perf["scenario"] == name].iloc[0]

    def bench_row(name):
        return bench.loc[bench["benchmark"] == name].iloc[0]

    gross = perf_row("gross_zero_yield")
    after_cost = perf_row("after_cost_zero_yield")
    cash5 = perf_row("after_cost_assumed_5pct_cash_yield")

    nifty = bench_row("nifty50_tri")
    buyhold = bench_row("selected_universe_buy_hold")

    print("\nFINAL_BASELINE_V1")
    print("=" * 84)
    print(
        f"Backtest: {after_cost['start_date']} to {after_cost['end_date']}  |  "
        f"{int(after_cost['trading_days']):,} trading days"
    )

    print("\nPORTFOLIO PERFORMANCE")
    print("-" * 84)
    print(
        f"{'Scenario':<31}"
        f"{'Final NAV':>15}"
        f"{'Return':>9}"
        f"{'CAGR':>9}"
        f"{'Vol':>9}"
        f"{'Sharpe':>9}"
        f"{'Max DD':>10}"
    )

    for label, row in [
        ("Gross Wheel", gross),
        ("After-cost Wheel", after_cost),
        ("After-cost + assumed 5% cash", cash5),
    ]:
        print(
            f"{label:<31}"
            f"₹{row['final_nav']:>14,.0f}"
            f"{row['total_return']:>9.2%}"
            f"{row['cagr']:>9.2%}"
            f"{row['volatility']:>9.2%}"
            f"{row['sharpe']:>9.3f}"
            f"{row['max_drawdown']:>10.2%}"
        )

    print("\nAFTER-COST RISK STATISTICS")
    print("-" * 84)
    print(f"{'Sortino':<34}: {after_cost['sortino']:.3f}")
    print(f"{'Calmar':<34}: {after_cost['calmar']:.3f}")
    print(f"{'Best day':<34}: {after_cost['best_day']:.2%}")
    print(f"{'Worst day':<34}: {after_cost['worst_day']:.2%}")
    print(f"{'Positive days':<34}: {after_cost['positive_day_rate']:.2%}")
    print(f"{'Negative days':<34}: {after_cost['negative_day_rate']:.2%}")
    print(
        f"{'Max DD peak / trough / recovery':<34}: "
        f"{after_cost['drawdown_peak']} / "
        f"{after_cost['drawdown_trough']} / "
        f"{after_cost['drawdown_recovery']}"
    )

    print("\nBENCHMARKS")
    print("-" * 84)
    print(f"{'Strategy':<31}{'Final NAV':>15}{'CAGR':>9}{'Vol':>9}{'Sharpe':>9}{'Max DD':>10}")

    for label, row in [
        ("Wheel — after costs", after_cost),
        ("NIFTY 50 TRI", nifty),
        ("Selected-universe B&H", buyhold),
    ]:
        print(
            f"{label:<31}"
            f"₹{row['final_nav']:>14,.0f}"
            f"{row['cagr']:>9.2%}"
            f"{row['volatility']:>9.2%}"
            f"{row['sharpe']:>9.3f}"
            f"{row['max_drawdown']:>10.2%}"
        )

    print("\nGROSS COMPLETED-CYCLE STATISTICS")
    print("-" * 84)
    print("Definition: option premiums + stock cashflows; excludes cycle-level costs/dividends.")
    print(f"{'Total cycles':<34}: {int(cycle['total_cycles']):,}")
    print(f"{'Completed cycles':<34}: {int(cycle['completed_cycles']):,}")
    print(f"{'Open terminal cycles':<34}: {int(cycle['open_cycles']):,}")
    print(f"{'Winning cycles':<34}: {int(cycle['winning_cycles']):,}")
    print(f"{'Losing cycles':<34}: {int(cycle['losing_cycles']):,}")
    print(f"{'Gross win rate':<34}: {cycle['gross_win_rate']:.2%}")
    print(f"{'Gross loss rate':<34}: {cycle['gross_loss_rate']:.2%}")
    print(f"{'Average winner':<34}: ₹{cycle['average_winner']:,.2f}")
    print(f"{'Average loser':<34}: ₹{cycle['average_loser']:,.2f}")
    print(f"{'Best completed cycle':<34}: ₹{cycle['best_cycle']:,.2f}")
    print(f"{'Worst completed cycle':<34}: ₹{cycle['worst_cycle']:,.2f}")
    print(f"{'Profit factor':<34}: {cycle['profit_factor']:.3f}")
    print(f"{'Payoff ratio':<34}: {cycle['payoff_ratio']:.3f}")
    print(f"{'Expectancy / completed cycle':<34}: ₹{cycle['expectancy_per_completed_cycle']:,.2f}")
    print(f"{'Mean completed duration':<34}: {cycle['mean_completed_duration_days']:.1f} days")
    print(f"{'Median completed duration':<34}: {cycle['median_completed_duration_days']:.0f} days")
    print(f"{'Longest completed cycle':<34}: {int(cycle['longest_completed_cycle_days']):,} days")

    print("\nWHEEL MECHANICS")
    print("-" * 84)
    print(f"{'CSP cycles':<34}: {int(diag['csp_cycles']):,}")
    print(f"{'Assignments':<34}: {int(diag['assignments']):,}")
    print(f"{'Assignment rate':<34}: {diag['assignment_rate']:.2%}")
    print(f"{'Covered calls sold':<34}: {int(diag['covered_calls']):,}")
    print(f"{'Call-away events':<34}: {int(diag['callaways']):,}")
    print(f"{'Call-away rate / calls sold':<34}: {diag['callaway_rate']:.2%}")
    print(f"{'Average put premium':<34}: ₹{diag['average_put_premium']:,.2f}")
    print(f"{'Average call premium':<34}: ₹{diag['average_call_premium']:,.2f}")
    print(f"{'Put premium':<34}: ₹{diag['put_premium']:,.2f}")
    print(f"{'Call premium':<34}: ₹{diag['call_premium']:,.2f}")
    print(f"{'Total option premium':<34}: ₹{diag['total_premium']:,.2f}")
    print(f"{'Premium capture ratio':<34}: {diag['premium_capture_ratio']:.2%}")

    print("\nCAPITAL UTILISATION")
    print("-" * 84)
    print(f"{'Average utilisation':<34}: {cap['average_utilisation']:.2%}")
    print(f"{'Median utilisation':<34}: {cap['median_utilisation']:.2%}")
    print(f"{'Peak utilisation':<34}: {cap['peak_utilisation']:.2%}")
    print(f"{'Average commitment':<34}: {cap['average_commitment']:.2%}")
    print(f"{'Average capital deployed':<34}: ₹{cap['average_capital_deployed']:,.2f}")
    print(f"{'Average idle capital':<34}: ₹{cap['average_idle_capital']:,.2f}")
    print(f"{'Average assignment reserve':<34}: ₹{cap['average_assignment_reserve']:,.2f}")
    print(f"{'Average estimated margin':<34}: ₹{cap['average_estimated_margin']:,.2f}")
    print(f"{'Peak estimated margin':<34}: ₹{cap['peak_estimated_margin']:,.2f}")

    print("\nP&L ATTRIBUTION")
    print("-" * 84)

    labels = {
        "put_premium": "Put premium",
        "call_premium": "Call premium",
        "stock_delivery_and_terminal_value": "Stock delivery + terminal value",
        "dividends": "Dividends",
        "cash_interest": "Assumed 5% cash interest",
        "transaction_costs": "Transaction costs",
        "terminal_short_option_liability": "Terminal short-option liability",
    }

    for row in attr.itertuples(index=False):
        label = labels.get(row.component, row.component)
        print(f"{label:<34}: ₹{row.rupees:,.2f}")

    print("\nIMPORTANT INTERPRETATION")
    print("-" * 84)
    print(
        "The 5% cash-yield scenario is an explicit hypothetical cash-management "
        "overlay, not pure Wheel alpha."
    )
    print("Gross cycle win/loss statistics exclude cycle-level transaction costs and dividends.")

    print("\nOUTPUT")
    print("-" * 84)
    print(output_dir)
    print('Regression suite: pytest -q -m "not reconstruction"')
