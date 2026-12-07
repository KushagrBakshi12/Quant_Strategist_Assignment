"""Report-ready charts for the Brindco Wheel assignment."""

from pathlib import Path
import argparse

import matplotlib.pyplot as plt
import matplotlib.ticker as mtick
import pandas as pd


def _drawdown(series: pd.Series) -> pd.Series:
    """Return drawdown from running peak."""
    return series / series.cummax() - 1.0


def _save(fig, path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(
        path,
        dpi=300,
        bbox_inches="tight",
        facecolor="white",
    )
    plt.close(fig)


def chart_nav_comparison(run_dir: Path, chart_dir: Path):
    df = pd.read_csv(
        run_dir / "benchmark_nav.csv",
        parse_dates=["trade_date"],
    )

    fig, ax = plt.subplots(figsize=(10, 5.5))

    ax.plot(
        df["trade_date"],
        df["after_costs_zero_yield"] / 1e7,
        label="Wheel — after costs",
        linewidth=2.2,
    )
    ax.plot(
        df["trade_date"],
        df["nifty50_tri_nav"] / 1e7,
        label="NIFTY 50 TRI",
        linewidth=1.8,
    )
    ax.plot(
        df["trade_date"],
        df["selected_universe_buy_hold_nav"] / 1e7,
        label="Selected-universe B&H",
        linewidth=1.8,
    )

    ax.set_title(
        "Growth of ₹2 Crore: Wheel vs Benchmarks",
        fontsize=14,
        weight="bold",
    )
    ax.set_ylabel("Portfolio value (₹ crore)")
    ax.set_xlabel("")
    ax.grid(alpha=0.25)
    ax.legend(frameon=False)

    _save(
        fig,
        chart_dir / "01_nav_comparison.png",
    )


def chart_drawdown_comparison(run_dir: Path, chart_dir: Path):
    df = pd.read_csv(
        run_dir / "benchmark_nav.csv",
        parse_dates=["trade_date"],
    )

    series = {
        "Wheel — after costs":
            df["after_costs_zero_yield"],
        "NIFTY 50 TRI":
            df["nifty50_tri_nav"],
        "Selected-universe B&H":
            df["selected_universe_buy_hold_nav"],
    }

    fig, ax = plt.subplots(figsize=(10, 5.5))

    for label, nav in series.items():
        ax.plot(
            df["trade_date"],
            _drawdown(nav),
            label=label,
            linewidth=1.8,
        )

    ax.set_title(
        "Drawdown Comparison",
        fontsize=14,
        weight="bold",
    )
    ax.set_ylabel("Drawdown")
    ax.set_xlabel("")
    ax.yaxis.set_major_formatter(
        mtick.PercentFormatter(1.0)
    )
    ax.grid(alpha=0.25)
    ax.legend(frameon=False)

    _save(
        fig,
        chart_dir / "02_drawdown_comparison.png",
    )


def chart_capital_utilisation(run_dir: Path, chart_dir: Path):
    df = pd.read_csv(
        run_dir / "capital_utilisation.csv",
        parse_dates=["trade_date"],
    )

    avg_util = df["capital_utilisation_pct"].mean()
    avg_commit = df["capital_commitment_pct"].mean()

    fig, ax = plt.subplots(figsize=(10, 5.5))

    ax.plot(
        df["trade_date"],
        df["capital_utilisation_pct"],
        label="Capital utilisation",
        linewidth=1.8,
    )

    ax.plot(
        df["trade_date"],
        df["capital_commitment_pct"],
        label="Capital commitment",
        linewidth=1.5,
        alpha=0.85,
    )

    ax.axhline(
        avg_util,
        linestyle="--",
        linewidth=1.2,
        label=f"Average utilisation ({avg_util:.1%})",
    )

    ax.axhline(
        avg_commit,
        linestyle=":",
        linewidth=1.2,
        label=f"Average commitment ({avg_commit:.1%})",
    )

    ax.set_title(
        "Capital Utilisation and Commitment",
        fontsize=14,
        weight="bold",
    )

    ax.set_ylabel("Share of portfolio NAV")
    ax.set_xlabel("")

    ax.yaxis.set_major_formatter(
        mtick.PercentFormatter(1.0)
    )

    ax.set_ylim(
        0,
        max(
            0.50,
            df["capital_commitment_pct"].max() * 1.08,
        ),
    )

    ax.grid(alpha=0.25)
    ax.legend(
        frameon=False,
        loc="upper right",
    )

    _save(
        fig,
        chart_dir / "03_capital_utilisation.png",
    )


def chart_pnl_attribution(run_dir: Path, chart_dir: Path):
    df = pd.read_csv(
        run_dir / "pnl_attribution.csv"
    )

    values = dict(
        zip(df["component"], df["rupees"])
    )

    components = [
        ("Put premium", values["put_premium"]),
        ("Call premium", values["call_premium"]),
        (
            "Stock delivery +\nterminal value",
            values["stock_delivery_and_terminal_value"],
        ),
        ("Dividends", values["dividends"]),
        (
            "Transaction costs",
            values["transaction_costs"],
        ),
        (
            "Terminal option\nliability",
            values["terminal_short_option_liability"],
        ),
    ]

    labels = [x[0] for x in components]
    amounts = [x[1] / 1e5 for x in components]

    cash_interest = values["cash_interest"] / 1e5

    fig, ax = plt.subplots(figsize=(10, 5.5))

    bars = ax.bar(
        labels,
        amounts,
    )

    ax.axhline(
        0,
        linewidth=0.8,
    )

    for bar, amount in zip(bars, amounts):
        if amount >= 0:
            y = amount + 0.7
            va = "bottom"
        else:
            y = amount - 0.7
            va = "top"

        ax.text(
            bar.get_x() + bar.get_width() / 2,
            y,
            f"₹{amount:.1f}L",
            ha="center",
            va=va,
            fontsize=9,
        )

    ax.set_title(
        "Wheel P&L Attribution — After Costs",
        fontsize=14,
        weight="bold",
    )

    ax.set_ylabel("Contribution (₹ lakh)")
    ax.set_xlabel("")
    ax.grid(
        axis="y",
        alpha=0.25,
    )

    ax.text(
        0.99,
        0.95,
        (
            "Separate hypothetical cash-management overlay\n"
            f"5% assumed cash yield: +₹{cash_interest:.1f}L"
        ),
        transform=ax.transAxes,
        ha="right",
        va="top",
        fontsize=10,
        bbox={
            "boxstyle": "round,pad=0.5",
            "facecolor": "white",
            "edgecolor": "0.7",
        },
    )

    fig.tight_layout()

    _save(
        fig,
        chart_dir / "04_pnl_attribution.png",
    )


def chart_delta_sensitivity(
    sensitivity_dir: Path,
    chart_dir: Path,
):
    df = pd.read_csv(
        sensitivity_dir / "sensitivity_comparison.csv"
    )

    scenario_order = [
        "low_delta_20d",
        "baseline_25d_5bps",
        "high_delta_30d",
    ]

    labels = {
        "low_delta_20d": "20Δ",
        "baseline_25d_5bps": "25Δ",
        "high_delta_30d": "30Δ",
    }

    df = (
        df[df["scenario"].isin(scenario_order)]
        .set_index("scenario")
        .loc[scenario_order]
        .reset_index()
    )

    x = range(len(df))

    cagr = df["after_cost_cagr"] * 100
    vol = df["after_cost_volatility"] * 100
    max_dd = abs(
        df["after_cost_max_drawdown"]
    ) * 100

    width = 0.24

    fig, ax = plt.subplots(
        figsize=(9, 5.5)
    )

    bars1 = ax.bar(
        [i - width for i in x],
        cagr,
        width=width,
        label="CAGR",
    )

    bars2 = ax.bar(
        x,
        vol,
        width=width,
        label="Volatility",
    )

    bars3 = ax.bar(
        [i + width for i in x],
        max_dd,
        width=width,
        label="Max drawdown magnitude",
    )

    ax.set_xticks(
        list(x),
        [labels[s] for s in df["scenario"]],
    )

    ax.set_ylabel(
        "Annualised / drawdown (%)"
    )
    ax.set_xlabel(
        "Target option delta"
    )

    ax.set_title(
        "Delta Sensitivity — After-Cost Performance",
        fontsize=14,
        weight="bold",
    )

    ax.grid(
        axis="y",
        alpha=0.25,
    )

    # Add headroom so value labels and legend
    # do not overlap with the top of the chart.
    ax.set_ylim(
        0,
        max(
            cagr.max(),
            vol.max(),
            max_dd.max(),
        ) * 1.16,
    )

    ax.legend(
        frameon=False,
        ncol=3,
        loc="upper center",
        bbox_to_anchor=(0.5, 1.00),
    )

    for bars in [
        bars1,
        bars2,
        bars3,
    ]:
        for bar in bars:
            height = bar.get_height()

            ax.text(
                bar.get_x()
                + bar.get_width() / 2,
                height + 0.15,
                f"{height:.2f}%",
                ha="center",
                va="bottom",
                fontsize=8,
            )

    fig.tight_layout()

    _save(
        fig,
        chart_dir / "05_delta_sensitivity.png",
    )

def generate_charts(
    run_dir: Path,
    sensitivity_dir: Path | None = None,
):
    run_dir = Path(run_dir)

    if not run_dir.exists():
        raise FileNotFoundError(
            f"Run directory not found: {run_dir}"
        )

    chart_dir = run_dir / "charts"

    chart_nav_comparison(
        run_dir,
        chart_dir,
    )

    chart_drawdown_comparison(
        run_dir,
        chart_dir,
    )

    chart_capital_utilisation(
        run_dir,
        chart_dir,
    )

    chart_pnl_attribution(
        run_dir,
        chart_dir,
    )

    if sensitivity_dir is not None:
        sensitivity_dir = Path(sensitivity_dir)

        if not sensitivity_dir.exists():
            raise FileNotFoundError(
                f"Sensitivity directory not found: "
                f"{sensitivity_dir}"
            )

        chart_delta_sensitivity(
            sensitivity_dir,
            chart_dir,
        )

    print("\nCHART GENERATION COMPLETE")
    print("=" * 70)
    print(chart_dir)

    for path in sorted(chart_dir.glob("*.png")):
        print(f"  {path.name}")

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
        default=None,
        help="Sensitivity runner output directory",
    )

    args = parser.parse_args()

    generate_charts(
        args.run_dir,
        sensitivity_dir=args.sensitivity_dir,
    )
