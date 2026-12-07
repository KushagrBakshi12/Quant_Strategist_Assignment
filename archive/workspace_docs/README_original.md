# Brindco Quant Strategist Assignment — Systematic Wheel Strategy

This repository contains the implementation, validation and results for the Brindco Quant Strategist take-home assignment.

Part A implements a systematic Wheel strategy on NSE single-stock derivatives from March 2020 through June 2026. Part B specifies a synthetic NIFTY Wheel using index options and futures.

The frozen Part A specification is `FINAL_BASELINE_V1`.

## Quick reproduction

Python 3.11+ is recommended.

    python3 -m venv .venv
    source .venv/bin/activate
    pip install -r requirements.txt
    python3 -m src.brindco_wheel.final_runner

The canonical runner uses the compact processed research data bundled with the submission. It performs no raw NSE download and requires no API credentials or environment variables.

A successful frozen run reproduces:

- 1,568 trading days
- 896 strategy events
- ₹28,387,988.25 ending gross NAV
- 41.94% cumulative gross return
- 5.69% gross CAGR
- -9.72% maximum drawdown

The runner writes a timestamped directory under `outputs/runs/`. The frozen result pack supplied with the submission is under `results/final_baseline/`.

## Reviewer-facing tests

Run:

    pytest -q -m "not reconstruction"

The packaged suite contains 55 tests. Of these, 48 operate on the compact submitted repository and 7 are marked `reconstruction` because they require full historical/raw reconstruction artifacts that are intentionally not bundled.

The compact reviewer suite passes 48/48 tests.

The reconstruction-only tests can be inspected with:

    pytest --collect-only -q -m reconstruction

## Part A strategy

The strategy follows the Wheel state machine:

    Cash
      -> sell cash-secured put
      -> put expires OTM: restart
      -> put assigned: acquire shares
      -> sell covered call
      -> call expires OTM: retain shares and sell next valid call
      -> call assigned: shares called away
      -> return to cash

Frozen baseline specification:

- Initial capital: ₹2 crore
- Backtest: 2 March 2020 to 30 June 2026
- Lagged annual point-in-time liquidity universe
- 10 selected stocks per backtest year
- Monthly stock options
- 20–35 calendar-day DTE
- Put target |delta|: 0.25; acceptable range 0.20–0.30
- Call target delta: 0.25; acceptable range 0.20–0.30
- OTM strikes
- One lot per eligible symbol
- Full cash reserve for potential put assignment
- 5% operating cash buffer
- Physical settlement of ITM stock options
- Covered-call strikes constrained by effective stock cost basis
- No same-day expiry and reopening

Effective stock basis incorporates net option premium attributable to the active Wheel cycle.

## Economics and capital treatment

The implementation separately models cash reserved for physical put assignment, estimated exchange margin, physical-delivery margin escalation, transaction costs, option-sale slippage and idle cash.

The margin model is a SPAN-like historical approximation, not an exact reconstruction of daily NSE SPAN files.

The transaction-cost overlay includes brokerage, exchange charges, SEBI fees, GST, stamp duty, dated STT treatment and baseline 5 bps adverse option-sale slippage.

The primary after-cost zero-yield result is kept separate from the hypothetical idle-cash scenario. The 5% cash-yield case is an explicit assumption and is not presented as pure Wheel performance.

## Frozen Part A results

| Scenario | CAGR | Volatility | Sharpe | Sortino | Max Drawdown |
|---|---:|---:|---:|---:|---:|
| Gross Wheel | 5.69% | 5.00% | 1.151 | 1.568 | -9.72% |
| After costs, zero cash yield | 5.63% | 5.01% | 1.138 | 1.549 | -9.72% |
| After costs + assumed 5% idle-cash yield | 8.98% | 4.74% | 1.868 | 2.599 | -9.54% |

The gross Wheel ends at ₹28,387,988.25. Estimated transaction costs are ₹103,316.65.

There were 245 CSP cycles, 57 put assignments, 200 covered calls and 47 call-away events. Of 245 total cycles, 233 were completed and 12 remained open at the terminal date. Total option premium collected was approximately ₹4.14 million.

Completed-cycle gross statistics show 232 winning cycles and one losing cycle. This high win rate should therefore be interpreted together with payoff asymmetry; the single losing completed cycle lost approximately ₹580,505.

## Benchmarks

| Portfolio | CAGR | Volatility | Max Drawdown |
|---|---:|---:|---:|
| Gross Wheel | 5.69% | 5.00% | -9.72% |
| NIFTY 50 TRI | 14.17% | 17.98% | -32.55% |
| PIT selected-universe buy-and-hold | 15.27% | 22.08% | -43.03% |

The Wheel materially underperformed both equity benchmarks in absolute return while exhibiting substantially lower realized volatility and drawdown.

The selected-universe benchmark applies split and bonus share adjustments to the unadjusted NSE cash-price series.

## Capital utilisation and sensitivity

The frozen one-lot baseline averaged 30.04% capital utilisation, with a 42.53% peak under the reported utilisation definition.

A controlled capital-efficient sizing variant increased absolute return but also materially increased drawdown and volatility, illustrating the importance of sizing as a risk choice.

Sensitivity analysis covers 20Δ, 25Δ and 30Δ strike-selection variants and 2.5, 5 and 10 bps slippage assumptions. The 25Δ specification is the pre-specified baseline, not a post-hoc optimum.

Consolidated results are under `results/sensitivity/sensitivity_comparison.csv`.

## Compact submission data

The canonical reviewer run intentionally does not require the approximately 75.6 million-row full historical F&O table.

The compact submission instead includes:

- canonical NSE cash-market data;
- frozen point-in-time option chain;
- dynamic candidate option chain retained for research provenance;
- historical lot-size regimes;
- corporate-action and dividend data;
- annual universe artifacts;
- NIFTY 50 TRI and India VIX data;
- compact exact-contract option marks.

`data/processed/options/contract_marks.parquet` contains 25,399 historical mark observations covering 447 option contracts required by the frozen strategy.

The compact marks were independently rebuilt from the full historical F&O dataset during final validation and matched the submitted artifact exactly.

See `data/README.md` and `data/SUBMISSION_DATA_MANIFEST.csv` for the submission boundary.

## Full historical reconstruction

The historical reconstruction path is:

    python3 rebuild_data.py

`rebuild_data.py` contains the validation/reconstruction workflow for canonical cash and F&O data, corporate actions, dividends, liquidity diagnostics, lagged universe, option chains, compact contract marks and benchmark inputs.

The approximately 75.6 million-row canonical F&O table and replaceable daily raw NSE caches are intentionally excluded from the compact submission because of their size.

Reconstruction-specific tests therefore require those historical/raw artifacts and are marked `reconstruction`.

The reconstruction components and frozen-data regression checks were validated during development. A completely fresh 2020–2026 cold-start download and rebuild of every public raw file in a single invocation was not performed as part of final packaging; the verified reviewer path is the bundled compact-data workflow above.

## Part B — synthetic NIFTY Wheel

`PART_B_SYNTHETIC_WHEEL.md` specifies the proposed index implementation.

Because NIFTY options are cash settled, physical stock assignment is replaced by a futures leg:

    Cash/collateral
      -> sell OTM monthly NIFTY put
      -> if OTM: restart
      -> if ITM: cash-settle put
      -> next executable session establish matched long NIFTY future
      -> sell OTM monthly NIFTY call
      -> if call OTM: retain/roll future as required
      -> if call ITM: cash-settle call
      -> next executable session close future
      -> return to cash/collateral state

The design accounts for futures variation margin, collateral requirements, contract matching, futures rolls and the absence of physical index delivery.

Part B mechanics are covered by deterministic unit tests; no historical Part B performance backtest is claimed.

## Repository structure

    src/brindco_wheel/
        baseline_v4.py          Frozen Part A strategy/state machine
        config.py               Strategy parameters
        valuation.py            Position reconstruction and marking
        economics.py            Costs, margin and capital utilisation
        analytics.py            Performance and diagnostics
        benchmarks.py           Benchmark construction
        final_runner.py         Canonical reviewer-facing orchestrator
        sensitivity_runner.py   Sensitivity analysis
        part_b_synthetic.py     Part B mechanical implementation
        charts.py               Report chart generation
        report_tables.py        Report-table utilities

    tests/                      Regression and mechanical tests
    data/                       Submitted research/processed inputs
    results/final_baseline/     Frozen canonical result pack
    results/sensitivity/        Consolidated sensitivity results
    report/                     Final PDF report
    rebuild_data.py             Historical reconstruction pipeline
    PART_B_SYNTHETIC_WHEEL.md   Part B methodology
    METHODOLOGY.md              Research methodology
    DECISIONS.md                Implementation decisions and assumptions

## Report

The final assignment report is:

    report/Brindco_Wheel_Strategy_Report.pdf


For implementation details and assumptions, see `METHODOLOGY.md`, `DECISIONS.md` and `PART_B_SYNTHETIC_WHEEL.md`.
