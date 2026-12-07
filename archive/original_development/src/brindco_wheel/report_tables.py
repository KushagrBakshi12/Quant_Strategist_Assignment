"""Generate report-ready tables from frozen Brindco Wheel outputs."""

from pathlib import Path
import argparse
import json

import numpy as np
import pandas as pd


TRADING_DAYS_PER_YEAR = 252


def _annualised_statistics(nav: pd.Series) -> dict:
    """Calculate standard performance statistics from a frozen NAV series."""
    nav = pd.to_numeric(nav, errors="raise").astype(float)

    returns = nav.pct_change().dropna()

    total_return = nav.iloc[-1] / nav.iloc[0] - 1.0

    years = (len(nav) - 1) / TRADING_DAYS_PER_YEAR
    cagr = (nav.iloc[-1] / nav.iloc[0]) ** (1.0 / years) - 1.0

    volatility = returns.std(ddof=1) * np.sqrt(TRADING_DAYS_PER_YEAR)

    sharpe = (
        returns.mean() / returns.std(ddof=1)
        * np.sqrt(TRADING_DAYS_PER_YEAR)
    )

    downside = returns[returns < 0]

    sortino = (
        returns.mean() / downside.std(ddof=1)
        * np.sqrt(TRADING_DAYS_PER_YEAR)
    )

    drawdown = nav / nav.cummax() - 1.0
    max_drawdown = drawdown.min()

    calmar = (
        cagr / abs(max_drawdown)
        if max_drawdown != 0
        else np.nan
    )

    return {
        "final_nav": nav.iloc[-1],
        "total_return": total_return,
        "cagr": cagr,
        "volatility": volatility,
        "sharpe": sharpe,
        "sortino": sortino,
        "max_drawdown": max_drawdown,
        "calmar": calmar,
    }


def _rupees_lakh(value: float) -> float:
    return value / 1e5


def _rupees_crore(value: float) -> float:
    return value / 1e7


def table_performance_comparison(run_dir: Path) -> pd.DataFrame:
    df = pd.read_csv(
        run_dir / "benchmark_comparison.csv"
    )

    names = {
        "wheel_after_cost": "Wheel — after costs",
        "nifty50_tri": "NIFTY 50 TRI",
        "selected_universe_buy_hold":
            "Selected-universe B&H",
    }

    df = df.copy()
    df["Strategy"] = df["benchmark"].map(names)

    out = pd.DataFrame({
        "Strategy": df["Strategy"],
        "Final NAV (₹ cr)": df["final_nav"].map(_rupees_crore),
        "Total return": df["total_return"],
        "CAGR": df["cagr"],
        "Volatility": df["volatility"],
        "Sharpe": df["sharpe"],
        "Sortino": df["sortino"],
        "Max drawdown": df["max_drawdown"],
        "Calmar": df["calmar"],
    })

    return out


def table_wheel_diagnostics(run_dir: Path) -> pd.DataFrame:
    wheel = pd.read_csv(
        run_dir / "wheel_diagnostics.csv"
    ).iloc[0]

    cycles = pd.read_csv(
        run_dir / "cycle_statistics.csv"
    ).iloc[0]

    rows = [
        ("CSP cycles", int(wheel["csp_cycles"])),
        ("Assignments", int(wheel["assignments"])),
        ("Assignment rate", wheel["assignment_rate"]),
        ("Covered calls sold", int(wheel["covered_calls"])),
        ("Call-away events", int(wheel["callaways"])),
        ("Call-away rate", wheel["callaway_rate"]),
        (
            "Total option premium (₹ lakh)",
            _rupees_lakh(wheel["total_premium"]),
        ),
        (
            "Put premium (₹ lakh)",
            _rupees_lakh(wheel["put_premium"]),
        ),
        (
            "Call premium (₹ lakh)",
            _rupees_lakh(wheel["call_premium"]),
        ),
        (
            "Premium capture ratio",
            wheel["premium_capture_ratio"],
        ),
        (
            "Completed cycles",
            int(cycles["completed_cycles"]),
        ),
        (
            "Open terminal cycles",
            int(cycles["open_cycles"]),
        ),
        (
            "Gross completed-cycle win rate",
            cycles["gross_win_rate"],
        ),
        (
            "Median completed duration (days)",
            cycles["median_completed_duration_days"],
        ),
        (
            "Mean completed duration (days)",
            cycles["mean_completed_duration_days"],
        ),
        (
            "Longest completed cycle (days)",
            int(cycles["longest_completed_cycle_days"]),
        ),
        (
            "Average winner (₹)",
            cycles["average_winner"],
        ),
        (
            "Average loser (₹)",
            cycles["average_loser"],
        ),
        (
            "Worst completed cycle (₹)",
            cycles["worst_cycle"],
        ),
        (
            "Best completed cycle (₹)",
            cycles["best_cycle"],
        ),
    ]

    return pd.DataFrame(
        rows,
        columns=["Metric", "Value"],
    )


def table_capital_statistics(run_dir: Path) -> pd.DataFrame:
    stats = pd.read_csv(
        run_dir / "capital_statistics.csv"
    ).iloc[0]

    rows = [
        (
            "Average capital utilisation",
            stats["average_utilisation"],
        ),
        (
            "Median capital utilisation",
            stats["median_utilisation"],
        ),
        (
            "Peak capital utilisation",
            stats["peak_utilisation"],
        ),
        (
            "Average capital commitment",
            stats["average_commitment"],
        ),
        (
            "Average capital deployed (₹ lakh)",
            _rupees_lakh(
                stats["average_capital_deployed"]
            ),
        ),
        (
            "Average idle capital (₹ lakh)",
            _rupees_lakh(
                stats["average_idle_capital"]
            ),
        ),
        (
            "Average assignment reserve (₹ lakh)",
            _rupees_lakh(
                stats["average_assignment_reserve"]
            ),
        ),
        (
            "Average estimated margin (₹ lakh)",
            _rupees_lakh(
                stats["average_estimated_margin"]
            ),
        ),
        (
            "Peak estimated margin (₹ lakh)",
            _rupees_lakh(
                stats["peak_estimated_margin"]
            ),
        ),
    ]

    return pd.DataFrame(
        rows,
        columns=["Metric", "Value"],
    )


def table_march_2020_stress(run_dir: Path) -> pd.DataFrame:
    stress = pd.read_csv(
        run_dir / "stress_march_2020.csv",
        parse_dates=["trade_date"],
    )

    trough = stress.loc[
        stress["gross_nav"].idxmin()
    ]

    peak_row = stress.iloc[0]

    rows = [
        (
            "Pre-stress reference date",
            peak_row["trade_date"].date().isoformat(),
        ),
        (
            "Stress trough",
            trough["trade_date"].date().isoformat(),
        ),
        (
            "Gross NAV at trough (₹ cr)",
            _rupees_crore(trough["gross_nav"]),
        ),
        (
            "Assigned share positions at trough",
            int(trough["assigned_share_positions"]),
        ),
        (
            "Short option positions at trough",
            int(trough["short_option_positions"]),
        ),
        (
            "Short option liability at trough (₹ lakh)",
            _rupees_lakh(
                abs(trough["short_option_market_value_y"])
            ),
        ),
        (
            "Assignment reserve at trough (₹ lakh)",
            _rupees_lakh(
                trough["assignment_reserve"]
            ),
        ),
        (
            "Estimated exchange margin (₹ lakh)",
            _rupees_lakh(
                trough["estimated_exchange_margin"]
            ),
        ),
        (
            "Delivery margin (₹ lakh)",
            _rupees_lakh(
                trough["delivery_margin"]
            ),
        ),
        (
            "Total estimated margin (₹ lakh)",
            _rupees_lakh(
                trough["total_estimated_margin"]
            ),
        ),
        (
            "India VIX at trough",
            trough["india_vix"],
        ),
    ]

    return pd.DataFrame(
        rows,
        columns=["Metric", "Value"],
    )


def table_sensitivity(sensitivity_dir: Path) -> pd.DataFrame:
    df = pd.read_csv(
        sensitivity_dir / "sensitivity_comparison.csv"
    )

    names = {
        "low_delta_20d": "20Δ / 5 bps",
        "baseline_25d_5bps": "25Δ / 5 bps baseline",
        "high_delta_30d": "30Δ / 5 bps",
        "low_slippage_2_5bps": "25Δ / 2.5 bps",
        "high_slippage_10bps": "25Δ / 10 bps",
    }

    order = [
        "low_delta_20d",
        "baseline_25d_5bps",
        "high_delta_30d",
        "low_slippage_2_5bps",
        "high_slippage_10bps",
    ]

    df = (
        df.set_index("scenario")
        .loc[order]
        .reset_index()
    )

    out = pd.DataFrame({
        "Scenario": df["scenario"].map(names),
        "After-cost CAGR": df["after_cost_cagr"],
        "Volatility": df["after_cost_volatility"],
        "Sharpe": df["after_cost_sharpe"],
        "Sortino": df["after_cost_sortino"],
        "Max drawdown": df["after_cost_max_drawdown"],
        "Calmar": df["after_cost_calmar"],
        "Assignments": df["assignments"].astype(int),
        "Assignment rate": df["assignment_rate"],
        "Premium capture": df["premium_capture_ratio"],
        "Avg capital utilisation":
            df["average_capital_utilisation"],
        "Transaction costs (₹ lakh)":
            df["transaction_costs"].map(_rupees_lakh),
    })

    return out


def table_sizing_comparison(
    run_dir: Path,
    capital_efficient_dir: Path,
) -> pd.DataFrame:
    baseline = pd.read_csv(
        run_dir / "portfolio_statistics.csv"
    )

    baseline = baseline.loc[
        baseline["scenario"] == "after_cost_zero_yield"
    ].iloc[0]

    ce_nav = pd.read_csv(
        capital_efficient_dir / "daily_nav.csv"
    )

    ce_stats = _annualised_statistics(
        ce_nav["after_costs_zero_yield"]
    )

    baseline_capital = pd.read_csv(
        run_dir / "capital_statistics.csv"
    ).iloc[0]

    ce_capital = pd.read_csv(
        capital_efficient_dir / "capital_utilisation.csv"
    )

    with open(
        capital_efficient_dir / "summary.json"
    ) as f:
        ce_summary = json.load(f)

    rows = [
        {
            "Sizing": "Baseline — one lot",
            "After-cost final NAV (₹ cr)":
                _rupees_crore(baseline["final_nav"]),
            "After-cost CAGR": baseline["cagr"],
            "Volatility": baseline["volatility"],
            "Sharpe": baseline["sharpe"],
            "Max drawdown": baseline["max_drawdown"],
            "Average utilisation":
                baseline_capital["average_utilisation"],
            "Max assignment / symbol":
                "One eligible lot",
        },
        {
            "Sizing": "Capital-efficient variant",
            "After-cost final NAV (₹ cr)":
                _rupees_crore(ce_stats["final_nav"]),
            "After-cost CAGR": ce_stats["cagr"],
            "Volatility": ce_stats["volatility"],
            "Sharpe": ce_stats["sharpe"],
            "Max drawdown": ce_stats["max_drawdown"],
            "Average utilisation":
                ce_capital["capital_utilisation_pct"].mean(),
            "Max assignment / symbol":
                (
                    f"{ce_summary['max_assignment_pct_per_symbol']:.0%} "
                    "of initial capital"
                ),
        },
    ]

    return pd.DataFrame(rows)


def generate_report_tables(
    run_dir: Path,
    sensitivity_dir: Path,
    capital_efficient_dir: Path,
):
    run_dir = Path(run_dir)
    sensitivity_dir = Path(sensitivity_dir)
    capital_efficient_dir = Path(capital_efficient_dir)

    for path in [
        run_dir,
        sensitivity_dir,
        capital_efficient_dir,
    ]:
        if not path.exists():
            raise FileNotFoundError(
                f"Directory not found: {path}"
            )

    output_dir = run_dir / "report_tables"
    output_dir.mkdir(
        parents=True,
        exist_ok=True,
    )

    tables = {
        "01_performance_comparison.csv":
            table_performance_comparison(run_dir),
        "02_wheel_diagnostics.csv":
            table_wheel_diagnostics(run_dir),
        "03_capital_statistics.csv":
            table_capital_statistics(run_dir),
        "04_march_2020_stress.csv":
            table_march_2020_stress(run_dir),
        "05_sensitivity.csv":
            table_sensitivity(sensitivity_dir),
        "06_sizing_comparison.csv":
            table_sizing_comparison(
                run_dir,
                capital_efficient_dir,
            ),
    }

    for filename, table in tables.items():
        table.to_csv(
            output_dir / filename,
            index=False,
        )

    print("\nREPORT TABLE GENERATION COMPLETE")
    print("=" * 70)
    print(output_dir)

    for filename in tables:
        print(f"  {filename}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "run_dir",
        type=Path,
        help="Canonical final_runner output directory",
    )

    parser.add_argument(
        "--sensitivity-dir",
        type=Path,
        required=True,
        help="Canonical sensitivity output directory",
    )

    parser.add_argument(
        "--capital-efficient-dir",
        type=Path,
        required=True,
        help="Capital-efficient sizing variant output directory",
    )

    args = parser.parse_args()

    generate_report_tables(
        args.run_dir,
        args.sensitivity_dir,
        args.capital_efficient_dir,
    )