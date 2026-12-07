# Systematic Options: The Wheel Strategy on NSE Derivatives

**Quantitative Strategist Take-Home Assignment**  
**Brindco**  
**Backtest Period:** 2 March 2020 – 30 June 2026  
**Initial Capital:** ₹2.00 crore

## 1. Executive Summary

This report evaluates a systematic, cash-secured Wheel strategy on liquid NSE single-stock derivatives over 2 March 2020 to 30 June 2026, starting with ₹2.00 crore. The implementation explicitly models physical settlement, historical lot sizes, point-in-time stock selection, assignment reserves, estimated exchange margins, transaction costs, dividends and corporate actions. The objective is not merely to measure option-premium income, but to assess whether the Wheel delivers attractive risk-adjusted returns after accounting for the capital and tail risk embedded in short-option exposure.

The baseline strategy generated an after-cost terminal NAV of ₹2.83 crore, equivalent to a 41.42% total return and 5.63% CAGR. Annualised volatility was 5.01%, the Sharpe ratio was 1.14, and maximum drawdown was -9.72%. Over the same period, NIFTY 50 TRI produced a 14.17% CAGR with a -32.55% maximum drawdown, while a point-in-time buy-and-hold portfolio of the strategy's selected stock universe produced a 15.27% CAGR with a -43.03% maximum drawdown. The Wheel therefore materially reduced realised volatility and drawdown, but substantially underperformed both equity benchmarks in absolute return.

Capital utilisation is central to this result. The conservative one-lot baseline deployed only 30.04% of capital on average, with average capital commitment of 34.02%. A controlled capital-efficient variant, allowing assignment exposure of up to 10% of initial capital per stock while retaining cash security at entry, increased after-cost CAGR to 8.05%, but volatility rose to 11.96% and maximum drawdown deteriorated to -32.09%. This indicates that much of the baseline's defensive profile is a consequence of conservative sizing and idle capital rather than option premium generation alone.

Across 245 cash-secured put cycles, 57 resulted in assignment. The strategy subsequently sold 200 covered calls and recorded 47 call-away events. Total option premium collected was ₹41.40 lakh, with a premium-capture ratio of 76.01%. Of 233 completed cycles, 232 were profitable on the defined gross cycle basis; however, this 99.57% gross completed-cycle win rate masks asymmetric outcomes. The average winning cycle generated approximately ₹30,421, while the single losing completed cycle lost approximately ₹5.81 lakh, and the longest completed cycle remained open for 1,494 days. The Wheel therefore exhibits the characteristic profile of frequent premium gains combined with infrequent but potentially large losses and prolonged capital trapping following assignment.

The March 2020 sell-off illustrates the tail mechanism directly. The baseline reached its -9.72% maximum drawdown on 23 March 2020 while holding no assigned shares; the loss arose from mark-to-market deterioration across ten short cash-secured puts before physical assignment. Short-option liability reached approximately ₹20.49 lakh while India VIX was approximately 71.99. Thus, cash security protects settlement capacity but does not eliminate pre-assignment mark-to-market risk.

Sensitivity analysis does not materially alter the conclusion. Lower-delta contracts reduced assignments and drawdown modestly at the expense of return, while higher-delta contracts generated more premium and assignments without improving portfolio-level performance. Reasonable slippage assumptions between 2.5 and 10 basis points had little effect on headline results. The 25-delta specification is retained as the pre-specified baseline rather than selected ex post as an optimum.

Overall, the evidence supports viewing the Wheel as a conservative option-overlay framework rather than a superior standalone equity-return engine. Its principal benefits in this implementation are lower realised volatility, shallower drawdowns and systematic premium harvesting; its costs are lower capital efficiency, capped upside after assignment, exposure to short-option tail risk and the possibility of capital remaining tied to impaired stocks for extended periods. Part B extends the framework to a cash-settled NIFTY implementation using futures to create synthetic post-assignment exposure, with explicit treatment of futures rolls, variation margin and settlement timing.

## 2. Data, Universe & Backtest Design

### 2.1 Data and Test Period

The historical test covers 2 March 2020 to 30 June 2026 across 1,568 NSE trading sessions. Daily equity and derivatives data were reconstructed from publicly available NSE archives. The pipeline handles the NSE archive-format transition from legacy bhavcopies to UDiFF files in July 2024 and standardises both regimes into common research datasets.

The equity dataset uses unadjusted historical prices so that splits, bonuses and other corporate actions can be modelled explicitly rather than embedded retrospectively in the price series. Historical derivatives data retain contract-level expiry, strike, option type, settlement/close prices, open interest, volume and underlying-price information. Historical lot-size regimes are applied rather than using current lot sizes retrospectively.

Corporate actions, including splits, bonuses, dividends and relevant rights events, are incorporated explicitly. This treatment is also applied to the selected-universe buy-and-hold benchmark to prevent mechanical price changes following splits or bonuses from appearing as economic losses.

### 2.2 Point-in-Time Stock Universe

The strategy operates on a dynamic universe of liquid NSE single-stock derivatives rather than selecting stocks using information available only at the end of the sample. Eligibility is determined annually using the prescribed liquidity and tradability filters, after which ten stocks are selected for that year's new Wheel entries. Across the full test, 18 unique stocks entered the portfolio.

Universe membership governs new cycle initiation only. An existing Wheel cycle is not forcibly liquidated when a stock subsequently leaves the annual universe; assigned stock and its covered-call sequence continue until the cycle reaches its natural exit. This avoids introducing artificial exits that would not follow from the strategy's trading rules.

### 2.3 Baseline Wheel Rules

The baseline begins with ₹2.00 crore and uses one eligible option lot per stock. New positions use monthly options with 20–35 calendar days to expiry. Cash-secured puts target an absolute delta of 0.25, with an acceptable range of 0.20–0.30, and covered calls use the corresponding positive-delta specification. Only out-of-the-money strikes are eligible. If no contract satisfies the required rules, the strategy skips the entry rather than relaxing the specification retrospectively.

An in-the-money put at expiry is treated as physical assignment into the underlying shares. The strategy then sells covered calls against the assigned position. An in-the-money covered call results in physical delivery of the shares and completion of the Wheel cycle, after which a new cash-secured-put cycle may begin on a subsequent eligible session. No expiry-day close and same-day reopening is permitted.

For covered-call strike selection, the effective stock cost basis is defined as the assignment strike less cumulative net option premium per share attributable to the cycle. This prevents the implementation from systematically selling calls below the economically adjusted acquisition basis merely to maximise premium turnover.

### 2.4 Capital, Margin and Trading Frictions

Cash-secured puts reserve the full amount required to purchase the underlying shares if assigned. A ₹10 lakh operating-cash buffer is maintained separately. Exchange margin is approximated using a documented SPAN-like framework incorporating exposure margin and additional physical-delivery margin near expiry. These estimates are intended to represent realistic capital constraints, but they are not claimed to reproduce historical NSE SPAN files exactly.

The backtest includes brokerage, exchange transaction charges, SEBI fees, GST, stamp duty, applicable securities transaction tax and a baseline slippage assumption of 5 basis points. Dividends received on assigned shares are credited to portfolio cash.

Idle capital earns 0% in the primary strategy result. A separate scenario applies an assumed 5% annual cash yield solely to illustrate the effect of cash management; this is not treated as Wheel alpha and is kept separate from the core strategy results.

## 3. Strategy Mechanics & Implementation

### 3.1 Wheel State Machine

The strategy is implemented as a state machine that tracks each stock independently through the Wheel lifecycle:

**Cash → Short Put → Assigned Stock → Covered Call → Called Away → Cash**

A stock in the cash state may initiate a new cash-secured put when an eligible contract is available and sufficient capital can be reserved. If the put expires out of the money, the premium is retained and the stock returns to the cash state. If the put expires in the money, physical settlement is simulated and the required shares are purchased at the strike price.

Once assigned, the strategy retains the shares and searches for an eligible covered call. An out-of-the-money call expiry leaves the shares in the portfolio and permits another covered call to be written. An in-the-money call results in physical delivery at the strike price and terminates the cycle.

### 3.2 Valuation and Accounting

Portfolio NAV is marked daily rather than recognising profits only when trades close. Assigned shares are valued at the prevailing underlying close, while open option liabilities are marked using the corresponding historical contract price. Where an exact option observation is unavailable, valuation uses a strict-prior observation rather than future information.

The accounting framework separately tracks economic cash, stock market value, short-option liabilities, assignment reserves, dividends, transaction costs and estimated margin. Terminal positions remain marked as assets or liabilities rather than being artificially closed solely to simplify performance reporting.

This treatment is particularly important for the Wheel because cash security does not make a short put economically riskless. A put can generate a substantial mark-to-market loss before assignment, while an assigned stock can remain below its acquisition basis for an extended period.

### 3.3 Execution Discipline

All trading decisions use information available on or before the relevant decision date. Contract selection is based on contemporaneous option-chain observations, historical lot sizes and the applicable point-in-time universe. Expiry settlement is processed before any subsequent cycle is initiated, preventing same-day expiry outcomes from being used to create a new position retrospectively.

The implementation therefore prioritises conservative accounting and executable sequencing over maximising simulated trade frequency. Missing or ineligible contracts result in skipped opportunities rather than synthetic fills.

## 4. Performance Results

### 4.1 Portfolio-Level Performance

| Metric | Wheel — After Costs | NIFTY 50 TRI | Selected-Universe Buy & Hold |
|---|---:|---:|---:|
| Terminal NAV | ₹2.83 cr | — | — |
| Total Return | 41.42% | — | — |
| CAGR | 5.63% | 14.17% | 15.27% |
| Annualised Volatility | 5.01% | 17.98% | 22.08% |
| Sharpe Ratio | 1.14 | 0.84 | 0.77 |
| Sortino Ratio | 1.55 | 1.15 | 1.03 |
| Maximum Drawdown | -9.72% | -32.55% | -43.03% |
| Calmar Ratio | 0.58 | 0.44 | 0.35 |

![Growth of ₹2 Crore](figures/growth_of_capital.png)

The Wheel produced materially lower absolute returns than both equity benchmarks. Its distinguishing feature was instead the compression of realised volatility and drawdown. The after-cost strategy's annualised volatility of 5.01% was less than one-third of the NIFTY 50 TRI's volatility, while maximum drawdown remained below 10%.

The higher Sharpe and Calmar ratios should therefore not be interpreted as evidence that the Wheel dominated passive equity exposure. They reflect a different risk allocation: substantial cash holdings, cash-secured option exposure and intermittent ownership of assigned equities. Investors seeking maximum long-run equity participation would have sacrificed significant upside under this implementation.

### 4.2 Gross, After-Cost and Cash-Yield Views

Before transaction costs, the strategy ended at approximately ₹2.84 crore, corresponding to a 5.69% CAGR. After transaction costs, terminal NAV declined to approximately ₹2.83 crore and CAGR to 5.63%.

Because the baseline retains substantial idle cash, an additional illustrative scenario applies a 5% annual yield to unused cash. Under this assumption, terminal NAV rises to approximately ₹3.45 crore and CAGR to 8.98%, with annualised volatility of 4.74% and maximum drawdown of -9.54%.

This scenario is economically relevant for a cash-secured strategy but is not included in the primary Wheel return. The incremental return comes from the assumed yield on idle collateral, not from the option strategy itself.

## 5. Drawdown & Stress Behaviour

The strategy's worst drawdown occurred during the COVID-19 market shock. Portfolio NAV peaked on 3 March 2020 and reached its trough on 23 March 2020, before recovering its previous high on 26 August 2020.

![Drawdown Comparison](figures/drawdown_comparison.png)

At the trough, the portfolio had ten open short puts and no assigned stock positions. This is important because it demonstrates that the Wheel's principal short-term tail risk can arise before physical assignment.

| Stress Metric — 23 March 2020 | Value |
|---|---:|
| Gross NAV | ₹1.81 cr |
| Drawdown | -9.72% |
| Open short puts | 10 |
| Assigned stock positions | 0 |
| Short-option liability | ₹20.49 lakh |
| Assignment reserve | ₹58.21 lakh |
| Estimated exchange margin | ₹10.77 lakh |
| Estimated delivery margin | ₹11.64 lakh |
| Estimated total margin | ₹22.41 lakh |
| India VIX | 71.99 |

Cash security ensured that the strategy retained the resources necessary to accept physical delivery, but it did not prevent option liabilities from expanding sharply as spot prices fell and implied volatility increased. The drawdown therefore represents genuine short-option mark-to-market risk rather than a settlement-capacity failure.

This distinction is relevant when comparing the Wheel with strategies that describe cash-secured puts as low-risk income trades. The cash reserve reduces leverage and default risk, but the economic exposure remains materially long-equity and short-volatility.

## 6. Wheel Diagnostics & P&L Attribution

### 6.1 P&L Attribution


![P&L Attribution](figures/pnl_attribution.png)

| Component | Approximate Contribution |
|---|---:|
| Put premium collected | ₹23.94 lakh |
| Call premium collected | ₹17.47 lakh |
| Total option premium | ₹41.40 lakh |
| Stock delivery + terminal stock P&L | ₹38.60 lakh |
| Dividends | ₹4.05 lakh |
| Transaction costs | ~₹1.03 lakh |

The premium-capture ratio was 76.01%, indicating that a meaningful portion of gross premium was subsequently surrendered through option settlement losses and adverse movements associated with the Wheel lifecycle.

The results also show that the strategy is not economically reducible to premium harvesting. Assigned-stock performance and the timing of eventual call-away events materially affect realised outcomes.

### 6.2 Cycle Diagnostics

| Diagnostic | Result |
|---|---:|
| Cash-secured puts sold | 245 |
| Put assignments | 57 |
| Put assignment rate | 23.27% |
| Covered calls sold | 200 |
| Call-away events | 47 |
| Completed cycles | 233 |
| Profitable completed cycles | 232 |
| Gross completed-cycle win rate | 99.57% |
| Average winning cycle | ~₹30,421 |
| Largest / only losing completed cycle | ~-₹5.81 lakh |
| Longest completed cycle | 1,494 days |

The very high completed-cycle win rate should not be interpreted as evidence of negligible risk. First, the cycle statistic is gross of transaction costs and dividends by construction. Second, the payoff distribution is highly asymmetric: many small premium-driven gains coexist with the possibility of a much larger loss. Third, a position can remain assigned for years before a cycle is completed.

The 1,494-day longest cycle is therefore as informative as the win rate. It captures a central economic weakness of the Wheel: an impaired underlying can trap capital for an extended period while the strategy repeatedly attempts to monetise recovery through covered calls.

## 7. Capital Utilisation & Capital-Efficient Variant

The conservative baseline's low volatility is inseparable from its low capital utilisation.

![Capital Utilisation](figures/capital_utilisation.png)

| Capital Metric | Baseline |
|---|---:|
| Average capital utilisation | 30.04% |
| Median capital utilisation | 28.68% |
| Peak capital utilisation | 42.53% |
| Average capital commitment | 34.02% |
| Average deployed capital | ~₹76.32 lakh |
| Average idle cash | ~₹1.68 crore |
| Average put assignment reserve | ~₹23.23 lakh |
| Average estimated margin | ~₹7.79 lakh |

To test whether the baseline was excessively conservative, a capital-efficient variant was evaluated. The variant scales eligible entries while maintaining cash security and caps potential assignment exposure per stock at 10% of initial portfolio capital.

| Metric | Baseline | Capital-Efficient Variant |
|---|---:|---:|
| Terminal NAV | ₹2.83 cr | ₹3.24 cr |
| CAGR | 5.63% | 8.05% |
| Annualised Volatility | 5.01% | 11.96% |
| Sharpe Ratio | 1.14 | 0.71 |
| Maximum Drawdown | -9.72% | -32.09% |
| Average Capital Utilisation | 30.04% | 48.67% |
| Maximum Assignment Exposure / Stock | One lot | 10% of initial capital |

The variant increases absolute return but gives back much of the baseline's defensive advantage. This reinforces the conclusion that the baseline's attractive drawdown profile is partly a sizing result. Increasing exposure does not simply scale premium income; it also concentrates assignment and equity-market risk.

## 8. Robustness & Sensitivity

The principal strategy sensitivity varies the target absolute delta while keeping the remaining framework unchanged.

![Delta Sensitivity](figures/delta_sensitivity.png)

| Scenario | After-Cost CAGR | Volatility | Sharpe | Max Drawdown | Assignment Rate | Premium Collected |
|---|---:|---:|---:|---:|---:|---:|
| 20Δ | 5.18% | 4.92% | 1.07 | -8.92% | 18.99% | ₹34.99 lakh |
| 25Δ baseline | 5.63% | 5.01% | 1.14 | -9.72% | 23.27% | ₹41.40 lakh |
| 30Δ | 4.99% | 5.17% | 0.98 | -9.99% | 29.73% | ₹51.85 lakh |

Moving from 20Δ to 30Δ increased premium collection and assignment frequency, but did not improve after-cost CAGR. The 30Δ strategy collected approximately ₹16.86 lakh more premium than the 20Δ strategy while producing a lower CAGR and slightly worse maximum drawdown. Premium collected is therefore not a sufficient measure of strategy quality.

The 25Δ baseline produced the strongest portfolio result among these three tested specifications, but the evidence is insufficient to label it structurally optimal. It remains the baseline because it was the pre-specified central parameter rather than because the sample was searched for the best-performing delta.

Slippage sensitivity was comparatively small. Moving the slippage assumption from 2.5 basis points to 10 basis points changed total estimated costs only from approximately ₹1.02 lakh to ₹1.05 lakh and left headline portfolio statistics nearly unchanged. This reflects the strategy's relatively low trading frequency rather than an assumption that execution quality is irrelevant.

## 9. Part B — Synthetic NIFTY Wheel

### 9.1 Motivation and Structural Difference

A direct index Wheel cannot replicate the single-stock implementation because NIFTY options are cash settled rather than physically settled into index units. An in-the-money short NIFTY put therefore creates a cash settlement obligation but does not deliver the underlying index.

To preserve the economic logic of the Wheel, the post-put "assigned" state is represented synthetically using a long NIFTY futures position. The futures contract provides the directional index exposure that physical shares provide in the single-stock implementation, after which covered calls can be written against that exposure.

### 9.2 Proposed State Machine

The synthetic lifecycle is:

**Cash / Collateral → Short NIFTY Put → Cash Settlement → Long NIFTY Future → Short NIFTY Call → Call Settlement → Close Future → Cash / Collateral**

The base design sells an out-of-the-money monthly NIFTY put targeting approximately 25 absolute delta. If the put expires out of the money, the premium is retained and the strategy remains in cash. If it expires in the money, the option is cash settled and a matched long NIFTY future is established on the next executable session.

Option settlement and futures establishment are treated as separate events. The model does not assume that the expiry settlement price can also be used as an executable futures entry price.

While the synthetic long is held, the future is marked daily through variation margin and an out-of-the-money NIFTY call is sold against the exposure. If the call expires out of the money, the future is retained and another eligible call may subsequently be written. If the call expires in the money, the call is cash settled and the future is closed on the next executable session. The strategy then returns to cash.

### 9.3 Futures Expiry and Roll Mechanics

Unlike assigned equity, a futures position has a finite maturity. If the synthetic long position survives until futures expiry, the expiring contract must be closed and the next eligible monthly future opened.

A futures roll may also become necessary while a covered call remains outstanding. In this case, the short call is left unchanged while the expiring future is closed and replaced with the next eligible futures contract. The strategy therefore remains in the covered-call state, with the new futures contract continuing to provide the matched long-index exposure.

The roll is modelled as two separate executable transactions rather than as a continuous back-adjusted futures series: the expiring future is closed and the next contract is opened. This preserves the actual roll basis, transaction costs and slippage associated with maintaining exposure.

Contract quantities must remain matched across the option and futures legs according to the applicable historical NIFTY lot size.

### 9.4 Capital and Risk Considerations

The capital framework differs materially from the single-stock Wheel. There is no requirement to reserve the full cash amount necessary to purchase an index following option assignment because the index option is cash settled and subsequent exposure is established through futures.

Instead, sizing must account for option margin, futures initial margin, variation-margin liquidity, expiry-related margin requirements and any verified portfolio offsets. Economic notional remains an important sizing constraint even where exchange margin is substantially below the underlying index notional.

The synthetic construction replaces single-stock idiosyncratic and prolonged physical-assignment risk with a different set of exposures: broad-market beta, futures basis and roll risk, daily variation-margin funding requirements, contract-expiry mismatch, lot-size granularity and the overnight timing gap between option settlement and establishment or closure of the futures position.

Monthly NIFTY options are retained as the base design for comparability with Part A. Weekly options could alter premium frequency and gamma exposure, but are treated as an alternative specification rather than assumed to be superior.

### 9.5 Mechanical Validation

The Part B design was implemented as a deterministic state-transition model and subjected to targeted mechanical tests rather than presented as an additional historical performance backtest. The tests cover out-of-the-money put expiry, put settlement followed by futures establishment, covered-call expiry, call settlement and future closure, futures rolls as separate close and open transactions—including rolls while a short call remains outstanding—lot consistency, transaction costs, invalid-entry protection, accounting reconciliation and the prohibition on same-day automatic future establishment following settlement.

This validates the proposed accounting and sequencing mechanics while avoiding the introduction of a second large historical-data exercise whose assumptions would not be directly comparable with the completed Part A backtest.

## 10. Limitations, Reproducibility & Conclusion

### 10.1 Limitations and Remaining Biases

Several limitations remain despite the conservative implementation.

First, the backtest uses daily data rather than intraday quotes. Contract selection and valuation therefore cannot reproduce intraday bid-ask dynamics, path-dependent margin calls or execution at specific times of day.

Second, historical exchange margin is approximated rather than reconstructed from daily NSE SPAN parameter files. The model separately tracks assignment reserves and estimated delivery margin, but actual broker- and exchange-level margin requirements could differ.

Third, option execution uses historical end-of-day observations with an explicit slippage overlay rather than contemporaneous executable bid and ask quotes. Liquidity filters reduce but do not eliminate this source of execution uncertainty.

Fourth, the annual stock universe is constructed point in time from the available historical liquidity data, but the underlying data source itself may not perfectly reproduce every historical eligibility decision made by the exchange. Existing cycles are allowed to continue after universe removal, which avoids forced survivorship exits but can retain exposure to deteriorating names.

Fifth, dividend and corporate-action handling is explicit but remains dependent on the completeness and timing accuracy of the public historical records used in the reconstruction.

Finally, the 2020–2026 period contains an unusually large pandemic shock followed by a strong equity recovery. The results should therefore be interpreted as evidence from one economically diverse historical sample rather than as a forecast of future Wheel performance.

### 10.2 Reproducibility

The accompanying repository contains the research code, frozen research inputs required for the final strategy run, backtest engine, sensitivity framework, Part B state-machine implementation, tests and generated output tables. The workflow is designed so that the reported baseline can be reproduced without re-downloading the full raw NSE derivatives archive.

Large raw and intermediate market-data files are excluded from the submission repository. The data-reconstruction pipeline is documented separately for auditability, while compact frozen inputs required for the final portfolio and sensitivity runs are retained with semantic integrity checks.

The final baseline runner and sensitivity runner provide the principal reproducibility entry points. Automated tests cover core Wheel mechanics, settlement sequencing, accounting identities, frozen-input integrity and the synthetic NIFTY state transitions described in Part B.

### 10.3 Conclusion

The systematic Wheel tested here achieved its strongest result not through superior absolute return, but through risk compression. The baseline converted a volatile equity and short-option exposure into a portfolio with 5.63% after-cost CAGR, 5.01% annualised volatility and a -9.72% maximum drawdown, compared with materially higher returns but substantially larger volatility and drawdowns for the equity benchmarks.

The analysis also shows why headline option statistics can be misleading. A 99.57% gross completed-cycle win rate coexisted with a single loss of approximately ₹5.81 lakh and a cycle lasting more than four years. Likewise, collecting more premium at higher delta did not translate into higher portfolio CAGR. The relevant unit of analysis is therefore the fully marked, capital-constrained portfolio rather than premium income or trade win rate in isolation.

The strategy's conservative sizing left significant capital idle. Increasing capital utilisation improved absolute return but materially increased drawdown, while an assumed yield on idle collateral improved portfolio economics without changing the underlying Wheel edge. Capital management is therefore a first-order component of the strategy rather than a secondary implementation detail.

Part B shows that the same economic intuition can be extended to NIFTY, but only by recognising that cash-settled index options require a different post-settlement state. A long futures position can synthetically replace assigned shares, provided that variation margin, futures expiry, basis risk, contract rolls and settlement timing are modelled explicitly.

Taken together, the results support the Wheel as a systematic framework for harvesting option premium while controlling exposure through conservative collateralisation and state-dependent position management. They do not support treating the strategy as a replacement for passive equity exposure when the objective is maximum long-run capital appreciation.

## References

1. National Stock Exchange of India — historical cash-market and derivatives bhavcopy archives.
2. NSE Clearing — equity-derivatives settlement and margin framework.
3. NSE contract specifications — stock and index derivatives, lot sizes and expiry conventions.
4. India VIX historical data — National Stock Exchange of India.
5. NIFTY 50 Total Return Index historical data — NSE Indices.