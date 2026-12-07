# Brindco: systematic NSE single-stock Wheel

A reproducible research backtest of a cash-secured put and covered-call strategy on a lagged NSE stock-option universe. The frozen March 2020–June 2026 trade path is `FINAL_BASELINE_V1`; the V3 notebook path remains available as a regression reference.

## Mode A — fast FINAL_BASELINE_V1 reproduction

Install `requirements.txt`, then run the normal strategy command:

```bash
python3 strategies/wheel_strategy.py
```

This command consumes submitted validated processed data, including `data/processed/options/point_in_time_option_chain.parquet`, and the curated dividend and rights evidence. It makes **no raw NSE downloads** and writes a timestamped run under `outputs/runs/`. It executes the frozen FINAL_BASELINE_V1 logic: 896 events and ₹28,387,988.25 ending gross NAV. The [final baseline report](outputs/audits/final_baseline/REPORT.md) and old audit scripts remain provenance, not runtime dependencies.

## Mode B — data pipeline and raw recovery

Use Python 3.11 or newer:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python3 rebuild_data.py
pytest -q
```

`rebuild_data.py` validates submitted research inputs and processed caches. It checks expected trading dates for year-organized and flat CASH/F&O raw files, downloads only missing/invalid raw dates, and rebuilds generated artifacts when their upstream inputs are available. It stops with an actionable error if a curated research input is missing. The daily NSE raw caches are replaceable and **do not belong in the submission**. See [the submission data manifest](data/SUBMISSION_DATA_MANIFEST.csv) for the exact boundary.

## Preserved V3 reference

The previous V3 runner remains at `strategies/wheel_strategy_v3.py` for historical regression work. Its configurable parameter sweep remains separate from FINAL_BASELINE_V1:

```bash
python3 strategies/sensitivity.py --put-deltas 0.20 0.30 --call-deltas 0.25 --slippage-bps 0 10
```

The checked-in notebooks are the research trail. The authoritative economic code came from later cells of `05_wheel_backtest.ipynb`, including the holiday settlement and V3 no-same-day-reopen fixes. `src/brindco_wheel/baseline.py` records the source cell for each migrated function.

## Data and cache

Canonical datasets remain under `data/processed/`; daily public NSE files are optional caches under `data/raw/`. The final point-in-time chain is a stable submitted processed artifact. If it is missing, the pipeline rebuilds it from the original candidate chain, dividends, and submitted dated evidence, and checks the frozen fingerprint. Liquidity diagnostics and the 70 annual universe selections likewise rebuild from canonical F&O and are checked against the submitted frozen reference.

The historical lot-regime artifact is a **submitted curated research input**; the pipeline checks its source/confidence schema and does not attempt to rediscover it online. The original universe notebook contains only a placeholder, but the deterministic F&O reconstruction now reproduces all 1,023 saved diagnostic rows and all 70 annual selections exactly. The 8 Aug 2022 CASH source difference is resolved: the year-organized `sec_bhavdata_full` CSV has 2,255 rows, while the original flat NSE ZIP has 2,377 rows and matches the frozen canonical date. The full flat-ZIP rebuild reproduces all 4,032,332 canonical rows and the sorted date/symbol/series/close data. The row-count safeguard remains in place.

The Yahoo `^NSEI` file in `data/processed/nifty50_2020_2026.parquet` is a **price index** and is not used as TRI. The strategy uses the official NSE Indices TRI artifact at `data/processed/benchmarks/nifty50_tri_2020_2026.parquet`. India VIX is used for stress context, not as a trading signal.

## Economics

One new put lot may be opened per cash-state symbol when its full assignment notional fits cash less existing put reserves and a 5% operational buffer. Puts and calls use monthly expiries, 20–35 calendar DTE, and the chosen delta band. A covered call must remain above the current cycle's effective share basis. Physical put assignment purchases shares at strike; call delivery sells only covered shares. Splits and bonuses adjust held shares and open option terms. Options settling today cannot be reopened until the next trading session. Positions open at the horizon are marked, not force-closed.

`INCLUDE_COSTS=True` produces an explicit scenario ledger for brokerage, option transaction charges, SEBI fees, GST, stamp duty, STT, and adverse option-sale slippage. Margin is a separate analytical estimate; it is never charged as P&L and never replaces full assignment reserve. `CASH_YIELD_MODE="FIXED"` applies a plainly assumed 5% annual rate to unreserved cash; it is **not** a reconstructed historical RBI yield. Use `ZERO` for the exact gross research baseline. A historical risk-free series has not yet been configured, so `RISK_FREE` fails clearly.

Costs and cash interest are accounting overlays on the frozen V3 trades. They change reported NAV and available cash, but do not feed back into contract selection or position sizing. This keeps the V3 regression intact; a live implementable net strategy would need to rerun sizing with these cashflows included.

## Frozen regression

With costs and interest excluded, the local cache reproduces 1,568 trading days, 892 event rows, ₹19,311,397.15 engine cash, ₹405,149.25 dividends, and ₹28,385,726.40 final gross NAV. The terminal ICICIBANK call remains open and no settlement/reopening conflict occurs. The final consolidated F&O artifact supplies 8,678 exact daily option marks; 17 observations use a strictly earlier exact-contract mark aged 1–4 calendar days. The notebook's zero maximum fallback age was a reporting error. The fallback audit is exported separately.

The legacy V3 cost and fixed-yield scenario ends at ₹34,824,904.51 (9.16% CAGR), including ₹104,634.69 estimated costs and ₹6,543,812.80 assumed cash interest. Over the same window, the official NIFTY 50 TRI benchmark has 14.17% CAGR and the equal-weight annual-universe stock benchmark has 11.94% CAGR. These are computed from the cached benchmark levels and the chosen accounting assumptions.

## Outputs

The run folder contains configuration, summary, daily NAV and positions, trades, dividends, costs, margin, attribution, benchmark comparison, per-name summaries, stress episode tables, option mark fallbacks, and charts. `gross_nav` is the exact V3 accounting reference. `net_nav` includes the explicitly configured cost and cash-interest scenarios. P&L attribution is checked against final net NAV.

## Research limits

- The 5% cash rate and SPAN-like margin percentages are scenarios, not historical observations.
- Transaction cost schedules are approximate except the dated option-sale STT brackets; see `METHODOLOGY.md`.
- The legacy V3 IV/delta chain retains future-dividend look-ahead for regression only. `FINAL_BASELINE_V1` applies the dated-evidence rule documented in its report.
- The final path models the confirmed BHARTIARTL rights adjustment and a supported rights sale. Small held demerger entitlements and optional buyback tender remain disclosed in the final report.
- The saved 2020–2026 daily data and TRI cover the assignment window. Extending beyond June 2026 requires new public source coverage and chain rebuilding.

See [METHODOLOGY.md](METHODOLOGY.md), [DECISIONS.md](DECISIONS.md), and [PART_B_SYNTHETIC_WHEEL.md](PART_B_SYNTHETIC_WHEEL.md).
