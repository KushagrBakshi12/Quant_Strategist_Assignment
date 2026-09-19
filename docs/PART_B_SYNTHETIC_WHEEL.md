# Part B: Synthetic Wheel using NIFTY options and futures

## 1. Motivation

The single-stock Wheel in Part A relies on physical settlement: an in-the-money
short put can result in delivery of shares, after which covered calls are sold
against those shares. NIFTY index options are cash settled and therefore cannot
create an equivalent physical index position.

A synthetic NIFTY Wheel can instead use NIFTY futures to represent the
"assigned" long-index state. The proposed lifecycle is:

Cash / collateral
→ short NIFTY put
→ ITM put expiry and cash settlement
→ long NIFTY future
→ short NIFTY call
→ ITM call expiry and cash settlement
→ close NIFTY future
→ return to cash / collateral.

This is an economic analogue of the Wheel rather than a literal replication of
physical assignment.

## 2. Put stage and synthetic assignment

While in the cash state, sell one OTM monthly NIFTY put using the same broad
strike-selection philosophy as Part A: approximately 25-delta with sufficient
time to expiry and acceptable liquidity.

Collateral sufficient to meet the applicable option margin and liquidity
requirements is maintained.

At expiry:

- If the put expires OTM, retain the premium and begin a new put cycle from the
  next eligible session.
- If the put expires ITM, book the option's cash settlement. Because NIFTY
  options cannot deliver index units, establish one long NIFTY futures lot at
  the next executable session.

The futures quantity must correspond to the option exposure after accounting
for the applicable historical contract lot sizes.

The put premium, option cash settlement and futures entry are recorded as
separate cashflows. The futures entry price must not be artificially set equal
to the option strike or index settlement price.

Consequently, synthetic assignment introduces implementation risk that does not
exist in the same form in the physically settled stock Wheel: the index can
move between option settlement and the executable futures entry, and the
future may trade at a basis to the cash index.

## 3. Synthetic long and covered-call stage

Once the long NIFTY future has been established, the strategy enters the
synthetic-long state.

The future is marked to market daily and variation margin is reflected as a
cashflow.

Against each matched futures lot, sell one OTM monthly NIFTY call, again using
approximately 25-delta as the base specification.

The long future provides the intended directional exposure against the short
call but is not legally equivalent to owning and delivering an underlying
index asset. Any broker or clearing-corporation margin offsets between the
future and option legs must be based on verified historical rules. In the
absence of point-in-time evidence for a specific offset, the base implementation
assumes no cross-margin benefit. This provides a conservative and reproducible
capital constraint rather than relying on current margin treatment
retrospectively.

At call expiry:

- If the call expires OTM, retain the call premium, maintain the long futures
  exposure and seek the next eligible monthly call.
- If the call expires ITM, book the option's cash settlement and close the long
  NIFTY future at the next executable session. The cycle then returns to the
  cash state.

As in Part A, a no-same-day-reopen rule is used so that expiry information
cannot be used to initiate a new position with look-ahead.

## 4. Futures expiry and rolling

A Wheel cycle may remain in the synthetic-long state beyond the expiry of the
currently held NIFTY future.

If the futures position must be maintained through expiry, the expiring
contract is closed and an equivalent position is established in the next
eligible monthly NIFTY future.

A futures roll may also be required while a short call remains outstanding. In
that case, the option position is left unchanged while the expiring future is
closed and replaced with the next eligible futures contract. The strategy
therefore remains in the covered-call state, with the new futures contract
providing the long index exposure against the existing short call.

The roll must be represented as two actual transactions:

1. close the expiring future; and
2. open the next future.

Execution costs and slippage apply to both legs.

The difference between the two futures prices is retained explicitly as part of
the roll economics. Futures series must not be mechanically spliced into a
continuous price series without accounting for the corresponding cashflows.

The synthetic position therefore introduces basis and roll risk that are absent
from direct ownership of assigned shares.

## 5. Capital, margin and liquidity

Capital treatment differs materially from the stock Wheel.

In Part A, a cash-secured put reserves sufficient cash to purchase the shares
if physically assigned. After assignment, capital becomes invested directly in
the stock.

In the synthetic NIFTY Wheel, an ITM put is cash settled and the subsequent
index exposure is obtained through a futures contract. The strategy therefore
does not deploy the full index notional as a cash purchase.

Instead, the relevant constraints are:

- collateral against the short option;
- futures initial/SPAN and exposure margin;
- short-option margin;
- any verified portfolio or cross-margin offsets;
- daily variation-margin cashflows;
- expiry-related margin changes; and
- a liquidity reserve sufficient to survive adverse index moves.

This makes the synthetic Wheel potentially more capital efficient, but the
lower cash outlay must not be interpreted as lower economic exposure. Futures
provide leveraged notional exposure and adverse movements can create immediate
variation-margin liquidity requirements.

For a numerical implementation, position sizing should therefore be constrained
by both notional exposure and stressed liquidity requirements, rather than
maximising lots solely from the exchange margin available.

## 6. Monthly versus weekly expiries

The base synthetic design uses monthly NIFTY options.

This maintains greater comparability with the monthly single-stock Wheel in
Part A, reduces turnover and transaction costs, and limits the number of
expiry/roll decisions.

Weekly options are a valid alternative implementation. They would allow more
frequent strike resetting and potentially faster premium harvesting, but would
also increase turnover, execution costs, expiry management and sensitivity to
short-horizon market moves.

A full empirical implementation should therefore treat weekly versus monthly
expiry as a sensitivity rather than assume that the higher-frequency variant
is superior.

## 7. Lot-size granularity

The option and futures legs must be matched using the applicable historical
NIFTY contract specifications.

Changes in lot size affect notional exposure, margin requirements and the
minimum portfolio increment. A ₹2 crore portfolio cannot necessarily maintain
an arbitrary target percentage exposure because positions can only be changed
in integer contract lots.

Historical lot-size changes must therefore be incorporated in any numerical
backtest.

## 8. Risk comparison with the single-stock Wheel

The synthetic NIFTY Wheel changes the nature of risk rather than eliminating
it.

The Part A stock Wheel is exposed to single-name risks including
company-specific gaps, earnings events, corporate actions, concentration and
prolonged ownership of assigned shares.

The NIFTY implementation substantially diversifies individual-company risk and
replaces single-stock exposure with broad systematic equity-market exposure.

However, it introduces risks specific to the synthetic construction:

- futures basis risk;
- futures roll cost and execution risk;
- variation-margin liquidity requirements;
- option/futures expiry mismatch;
- changing margin offsets;
- contract lot-size granularity; and
- potential gaps between option settlement and futures entry or exit.

During a broad market crash, diversification does not remove systematic equity
risk. Short puts and long futures can still generate substantial losses and
variation-margin demands.

The appropriate comparison is therefore not that the NIFTY Wheel is
intrinsically safer, but that it exchanges concentrated idiosyncratic stock
risk for diversified market beta together with futures-specific funding,
basis and roll risks.

## 9. Implementation status

This section specifies the proposed synthetic NIFTY Wheel; it is not presented
as a historical backtested result.

The repository includes a deterministic proof-of-concept implementation of the
synthetic Wheel state machine and cash accounting. It validates the transition
from cash to a short put, cash settlement of an ITM put, subsequent NIFTY
futures entry, daily futures variation margin, covered-call writing, cash
settlement of an ITM call, futures exit, and futures rolling. Futures rolls are
recorded as separate close and open transactions, including when a short call
remains outstanding. Automated tests also verify transaction costs, matched
option/futures quantities and ledger reconciliation.

The repository does not contain a validated point-in-time NIFTY option/futures
execution chain, historical futures-roll dataset, or verified historical
portfolio-margin offsets sufficient to reproduce a historical synthetic
strategy to the same standard as Part A.

Producing historical performance results without validating those inputs would
introduce false precision. A production backtest would first construct those
datasets and then reuse the event-driven accounting, transaction-cost, margin,
valuation and analytics framework developed for Part A.