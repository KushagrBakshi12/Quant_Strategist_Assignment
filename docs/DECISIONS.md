# Decisions and assumptions

| Topic | Decision | Consequence |
|---|---|---|
| Baseline | Later V3 notebook cells are authoritative | Gross trades and NAV are regression gates before extensions |
| Universe | Reconstruct from saved liquidity diagnostics; Jan–Feb 2020 from canonical F&O | All 70 rows and scores match the saved schedule, despite missing original notebook source |
| Equity price | EQ close; IBULHSGFIN→SAMMAANCAP and TATAMOTORS→TMPV on documented dates | Prevents missing held-share valuation; does not model demerger entitlements |
| Option mark | Final consolidated F&O exact contract same-day; strictly prior exact contract if absent | 17 audited fallback dates, age 1–4 days; no future data or nearest-strike replacement |
| Dividends | Shares held immediately before ex-date receive payment | Ex-date purchases excluded; no reduction to share basis |
| Cash yield | Ex-ante fixed 5% scenario on unreserved cash | Clearly labeled scenario rather than a claim of historical risk-free return |
| Margin | Parameterized SPAN-like + exposure + final-four-session delivery escalation | Analytical feasibility estimate, never a P&L cost or replacement for full CSP collateral |
| Costs | Dated option-sale STT plus fixed approximations for other levies | Net result is a scenario and does not claim exact historical contract notes |
| Unsupported corporate actions | Rights/demergers/buybacks remain explicit limitations | The gross V3 result is preserved without invented entitlements |
| 2026 horizon | Open positions marked on June 30 | No forced expiry or liquidation after the data horizon |

## Known limitations

| Area | Limitation | Why it stands |
|---|---|---|
| Engine structure | `run_wheel_portfolio_v3` is a single ~710-line daily loop | It mutates ~20 module-level globals that `run_baseline` rebinds per run. Extracting phases means threading that state through new signatures — a semantic rewrite of the exact code the published numbers depend on, for a stylistic gain. Left intact deliberately. |
| Engine duplication | `baseline_v3.py` and `baseline_v4.py` are ~90% identical | Not redundancy. V3 is the provenance anchor for the pre-PIT regression numbers (892 events, NAV 28,385,726.40); V4 is production. Their `run_baseline` signatures differ, so the arity mismatch fails loudly rather than silently producing the wrong NAV. |
| Type coverage | The two engines carry no type annotations | Annotating them would churn frozen code whose AST must stay stable. New modules are fully annotated. |
| Test coverage | `analytics.py` has no direct unit tests | It formats reporting output downstream of the frozen backtest; defects there cannot move the reproduction contract, which is byte-compared. |
| Reconstruction tests | 7 tests skip without raw NSE archives | The archives are bulk downloads excluded from the submission. The tests self-activate once `rebuild_data.py` materialises them. |
