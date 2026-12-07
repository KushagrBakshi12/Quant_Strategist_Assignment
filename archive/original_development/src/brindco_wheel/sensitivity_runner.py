"""Controlled sensitivity analysis for the Brindco Wheel strategy."""

from dataclasses import replace
from datetime import datetime
from pathlib import Path

import pandas as pd

from .config import Config, delta_sensitivity_configs
from .final_runner import ROOT, run
from .analytics import performance


def run_sensitivities():
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    root_output = (
        ROOT
        / "outputs"
        / "sensitivity"
        / f"sensitivity_{timestamp}"
    )
    root_output.mkdir(parents=True, exist_ok=False)

    base = Config()

    scenarios = {
        **delta_sensitivity_configs(),
        "low_slippage_2_5bps": replace(
            base,
            slippage_bps=2.5,
        ),
        "high_slippage_10bps": replace(
            base,
            slippage_bps=10.0,
        ),
    }

    rows = []

    for name, cfg in scenarios.items():
        print("\n" + "=" * 70)
        print(f"RUNNING: {name}")
        print("=" * 70)

        scenario_dir = root_output / name

        summary, events, nav, _ = run(
            output_dir=scenario_dir,
            cfg=cfg,
            enforce_fingerprint=(name == "baseline_25d_5bps"),
        )

        after_cost_perf = performance(
            nav.rename(
                columns={
                    "after_costs_zero_yield": "nav"
                }
            ),
            "nav",
        )

        after_cost_yield_perf = performance(
            nav.rename(
                columns={
                    "after_costs_fixed_5_percent_scenario": "nav"
                }
            ),
            "nav",
        )

        # Reuse the canonical analytics already written by final_runner.
        cycle_stats = pd.read_csv(
            scenario_dir / "cycle_statistics.csv"
        ).iloc[0]

        capital_stats = pd.read_csv(
            scenario_dir / "capital_statistics.csv"
        ).iloc[0]

        wheel_stats = pd.read_csv(
            scenario_dir / "wheel_diagnostics.csv"
        ).iloc[0]

        rows.append(
            {
                "scenario": name,
                "put_target_delta": cfg.put_target_delta,
                "put_delta_min": cfg.put_delta_min,
                "put_delta_max": cfg.put_delta_max,
                "call_target_delta": cfg.call_target_delta,
                "call_delta_min": cfg.call_delta_min,
                "call_delta_max": cfg.call_delta_max,
                "slippage_bps": cfg.slippage_bps,
                "events": len(events),

                "gross_final_nav": nav["gross_nav"].iloc[-1],
                "gross_total_return": summary["total_return"],
                "gross_cagr": summary["cagr"],
                "gross_volatility": summary["volatility"],
                "gross_sharpe": summary["sharpe"],
                "gross_sortino": summary["sortino"],
                "gross_max_drawdown": summary["max_drawdown"],
                "gross_calmar": summary["calmar"],

                "transaction_costs": nav[
                    "cumulative_costs"
                ].iloc[-1],

                "after_cost_final_nav": nav[
                    "after_costs_zero_yield"
                ].iloc[-1],
                "after_cost_cagr": after_cost_perf["cagr"],
                "after_cost_volatility": after_cost_perf[
                    "volatility"
                ],
                "after_cost_sharpe": after_cost_perf["sharpe"],
                "after_cost_sortino": after_cost_perf["sortino"],
                "after_cost_max_drawdown": after_cost_perf[
                    "max_drawdown"
                ],
                "after_cost_calmar": after_cost_perf["calmar"],

                "cash_interest": nav[
                    "cumulative_interest"
                ].iloc[-1],
                "after_cost_yield_final_nav": nav[
                    "after_costs_fixed_5_percent_scenario"
                ].iloc[-1],
                "after_cost_yield_cagr": after_cost_yield_perf[
                    "cagr"
                ],
                "after_cost_yield_max_drawdown":
                    after_cost_yield_perf["max_drawdown"],

                # Canonical completed-cycle statistics.
                "total_cycles": cycle_stats["total_cycles"],
                "completed_cycles": cycle_stats["completed_cycles"],
                "open_cycles": cycle_stats["open_cycles"],
                "gross_cycle_win_rate":
                    cycle_stats["gross_win_rate"],
                "average_cycle_winner":
                    cycle_stats["average_winner"],
                "average_cycle_loser":
                    cycle_stats["average_loser"],
                "cycle_profit_factor":
                    cycle_stats["profit_factor"],
                "cycle_expectancy":
                    cycle_stats[
                        "expectancy_per_completed_cycle"
                    ],
                "median_completed_cycle_days":
                    cycle_stats[
                        "median_completed_duration_days"
                    ],
                "longest_completed_cycle_days":
                    cycle_stats[
                        "longest_completed_cycle_days"
                    ],

                # Canonical Wheel diagnostics.
                "assignments": wheel_stats["assignments"],
                "assignment_rate":
                    wheel_stats["assignment_rate"],
                "callaways": wheel_stats["callaways"],
                "callaway_rate":
                    wheel_stats["callaway_rate"],
                "total_option_premium":
                    wheel_stats["total_premium"],
                "premium_capture_ratio":
                    wheel_stats["premium_capture_ratio"],

                # Canonical capital statistics.
                "average_capital_utilisation":
                    capital_stats["average_utilisation"],
                "peak_capital_utilisation":
                    capital_stats["peak_utilisation"],
                "average_capital_commitment":
                    capital_stats["average_commitment"],
                "average_capital_deployed":
                    capital_stats["average_capital_deployed"],
                "average_idle_capital":
                    capital_stats["average_idle_capital"],
                "peak_estimated_margin":
                    capital_stats["peak_estimated_margin"],
            }
        )

        print(
            f"Completed {name}: "
            f"Gross CAGR={summary['cagr']:.2%}, "
            f"After-cost CAGR={after_cost_perf['cagr']:.2%}, "
            f"Max DD={after_cost_perf['max_drawdown']:.2%}"
        )

    comparison = pd.DataFrame(rows)

    comparison.to_csv(
        root_output / "sensitivity_comparison.csv",
        index=False,
    )

    print("\n" + "=" * 70)
    print("SENSITIVITY ANALYSIS COMPLETE")
    print("=" * 70)

    # Reviewer-facing portfolio comparison.
    portfolio_display_cols = [
        "scenario",
        "after_cost_cagr",
        "after_cost_volatility",
        "after_cost_sharpe",
        "after_cost_sortino",
        "after_cost_max_drawdown",
        "after_cost_calmar",
        "transaction_costs",
    ]

    portfolio_display = comparison[
        portfolio_display_cols
    ].copy()

    for col in [
        "after_cost_cagr",
        "after_cost_volatility",
        "after_cost_max_drawdown",
    ]:
        portfolio_display[col] = portfolio_display[col].map(
            lambda x: f"{x:.2%}"
        )

    for col in [
        "after_cost_sharpe",
        "after_cost_sortino",
        "after_cost_calmar",
    ]:
        portfolio_display[col] = portfolio_display[col].map(
            lambda x: f"{x:.3f}"
        )

    portfolio_display["transaction_costs"] = (
        portfolio_display["transaction_costs"].map(
            lambda x: f"₹{x:,.0f}"
        )
    )

    print("\nPORTFOLIO SENSITIVITY")
    print("-" * 110)
    print(portfolio_display.to_string(index=False))

    # Reviewer-facing strategy-mechanics comparison.
    mechanics_display_cols = [
        "scenario",
        "completed_cycles",
        "gross_cycle_win_rate",
        "assignment_rate",
        "premium_capture_ratio",
        "total_option_premium",
        "average_capital_utilisation",
        "peak_capital_utilisation",
    ]

    mechanics_display = comparison[
        mechanics_display_cols
    ].copy()

    mechanics_display["completed_cycles"] = (
        mechanics_display["completed_cycles"].astype(int)
    )

    for col in [
        "gross_cycle_win_rate",
        "assignment_rate",
        "premium_capture_ratio",
        "average_capital_utilisation",
        "peak_capital_utilisation",
    ]:
        mechanics_display[col] = mechanics_display[col].map(
            lambda x: f"{x:.2%}"
        )

    mechanics_display["total_option_premium"] = (
        mechanics_display["total_option_premium"].map(
            lambda x: f"₹{x:,.0f}"
        )
    )

    print("\nWHEEL / CAPITAL SENSITIVITY")
    print("-" * 110)
    print(mechanics_display.to_string(index=False))

    print(
        "\nNote: gross cycle win rate is based on completed-cycle "
        "option premiums + stock cashflows and excludes cycle-level "
        "transaction costs and dividends."
    )

    print("\nOutput folder:")
    print(root_output)

    return comparison, root_output


if __name__ == "__main__":
    run_sensitivities()