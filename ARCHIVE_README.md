# Brindco Quant Strategist Assignment — Complete Code Archive

## Purpose

This branch preserves the final Brindco Wheel Strategy submission together with historical research, development code, experiments, tests, notebooks, and report-generation assets.

The archive intentionally excludes raw and processed market datasets. It is intended for long-term source-code preservation, not immediate execution without reconstructing the required inputs.

The original submitted implementation remains available on the `main` branch.

## Assignment Overview

Part A: Systematic Wheel strategy using NSE single-stock derivatives.

Part B: Synthetic NIFTY Wheel using index options and futures, documented and mechanically tested without claiming a historical Part B backtest.

Initial capital: INR 2 crore.
Backtest period: 2 March 2020 to 30 June 2026.
Production specification: FINAL_BASELINE_V1.

## Baseline Strategy

- Annual point-in-time liquidity-based stock selection, with 10 stocks per year.
- Monthly stock options with 20–35 calendar days to expiry.
- Target absolute delta of 0.25, within a 0.20–0.30 acceptance range.
- One lot per eligible symbol.
- Cash-secured puts, followed by covered calls after physical assignment.
- Full cash reserve for potential put assignment.
- 5% operating cash buffer.
- Covered-call strikes constrained by effective stock cost basis.
- Physical settlement of in-the-money stock options.
- No same-day expiry and reopening.
- Baseline adverse option-sale slippage of 5 basis points.

## Reported Performance

| Scenario | CAGR | Volatility | Sharpe | Maximum Drawdown |
|---|---:|---:|---:|---:|
| Gross Wheel | 5.69% | 5.00% | 1.151 | -9.72% |
| After costs, zero cash yield | 5.63% | 5.01% | 1.138 | -9.72% |
| After costs, assumed 5% idle-cash yield | 8.98% | 4.74% | 1.868 | -9.54% |

The assumed idle-cash yield is a separate hypothetical scenario, not pure Wheel strategy performance.

See the final PDF report for full results, benchmarks, capital utilisation, transaction costs, sensitivity analysis, and limitations.

## Repository Structure

- `src/brindco_wheel/`: Final production strategy, acquisition, valuation, analytics, economics, benchmark, and reporting modules.
- `notebooks/`: Submitted exploratory research notebooks.
- `tests/`: Production regression and mechanical tests.
- `docs/`: Methodology, decisions, and Part B design.
- `report/`: Final submitted report.
- `results/`: Submitted result summaries and sensitivity outputs.
- `tools/`: Supporting validation utilities.
- `rebuild_data.py`: Historical data reconstruction entry point.
- `archive/original_development/`: Original workspace Python source, tests, and additional research notebook output.
- `archive/original_research/`: Historical notebook and intermediate research code.
- `archive/strategy_experiments/`: Earlier Wheel implementations and sensitivity experiments.
- `archive/report_source/`: Report HTML, Markdown, CSS, build script, and figures.
- `archive/modified_report/`: Separately preserved modified report PDF.
- `archive/workspace_docs/`: Earlier project README versions.
- `archive/workspace_config/`: Original development configuration files.

The `archive/` directory contains historical snapshots. These should not be confused with the canonical production implementation.

## Environment

The production package declares Python >=3.11,<3.13.

Create an environment:

    python3.12 -m venv .venv
    source .venv/bin/activate
    pip install -r requirements-lock.txt

The pinned requirements preserve the original dependency environment. Availability and compatibility may change over time.

## Reconstruction and Execution

Reconstruct historical data:

    python3 rebuild_data.py

Run the canonical baseline:

    python3 -m src.brindco_wheel.final_runner

Run sensitivity analysis:

    python3 -m src.brindco_wheel.sensitivity_runner

Run the compact test suite:

    python3 -m pytest -q -m "not reconstruction"

Reconstruction tests require additional historical inputs.

The final submission originally included compact processed datasets. These are deliberately excluded from this archive branch, so the baseline and sensitivity commands cannot be assumed to run successfully until their required inputs have been restored or reconstructed.

The reconstruction process may depend on historical NSE downloads and external data availability. A complete fresh cold-start reconstruction was not independently verified as part of the final submission.

## Sensitivity Analysis

The submitted analysis evaluated target deltas of 20, 25, and 30, with slippage assumptions of 2.5, 5, and 10 basis points.

The 25-delta / 5-basis-point case is the predefined baseline.

## Data Exclusion Policy

The following directories are excluded from the archive branch:

- `data/raw/`
- `data/processed/`
- `data/metadata/`

Only `data/README.md` and `data/SUBMISSION_DATA_MANIFEST.csv` are retained as documentation of the original submission data boundary.

The `main` branch and its existing Git history are not rewritten. Therefore, historical Git objects may still contain previously committed compact datasets.

## Important Notes

1. The final production implementation is authoritative for the submitted results.
2. Original development files are preserved for provenance and future research.
3. Historical experiments may not reproduce the frozen final results.
4. The archive is code-focused and does not constitute a fully self-contained reproducible data package.
5. Refer to `README.md`, `docs/METHODOLOGY.md`, `docs/DECISIONS.md`, and the final PDF report for detailed methodology and assumptions.
