"""
Mechanical proof of concept for the Part B synthetic NIFTY Wheel.

This module is NOT a historical backtest.  It exists only to validate the
state transitions and cash accounting of the proposed synthetic Wheel:

    cash
    -> short put
    -> synthetic long via NIFTY future after ITM put settlement
    -> covered call
    -> future exit after ITM call settlement
    -> cash

All prices, dates and costs are supplied explicitly by the caller.
"""

from dataclasses import dataclass, field


@dataclass
class SyntheticWheelState:
    cash: float
    lot_size: int

    state: str = "CASH"

    option_strike: float | None = None
    option_premium: float | None = None

    future_price: float | None = None

    pending_future_entry: bool = False
    pending_future_exit: bool = False

    ledger: list[dict] = field(default_factory=list)


def _record(state, date, event, cashflow=0.0, cost=0.0, **kwargs):
    """Post one deterministic transaction/event to cash and the ledger."""

    net_cashflow = float(cashflow) - float(cost)
    state.cash += net_cashflow

    record = {
        "date": date,
        "event": event,
        "cashflow": float(cashflow),
        "cost": float(cost),
        "net_cashflow": net_cashflow,
    }
    record.update(kwargs)

    state.ledger.append(record)
    return record


def sell_put(state, date, strike, premium, cost=0.0):
    """Sell one NIFTY put lot."""

    if state.state != "CASH":
        raise ValueError("Put can only be sold from CASH state.")

    state.state = "SHORT_PUT"
    state.option_strike = float(strike)
    state.option_premium = float(premium)

    premium_cashflow = float(premium) * state.lot_size

    return _record(
        state,
        date,
        "SELL_PUT",
        cashflow=premium_cashflow,
        cost=cost,
        strike=float(strike),
        premium=float(premium),
        quantity=state.lot_size,
    )


def settle_put_expiry(state, date, settlement_price, cost=0.0):
    """
    Cash-settle the short put.

    OTM:
        retain premium and return to CASH.

    ITM:
        pay intrinsic value and mark a future entry as pending.
        The future is NOT entered on the expiry date.
    """

    if state.state != "SHORT_PUT":
        raise ValueError("No short put is open.")

    strike = state.option_strike
    intrinsic = max(strike - float(settlement_price), 0.0)
    settlement_cashflow = -intrinsic * state.lot_size

    if intrinsic == 0:
        state.state = "CASH"
        state.pending_future_entry = False
        event = "PUT_EXPIRED_OTM"
    else:
        state.state = "PENDING_FUTURE_ENTRY"
        state.pending_future_entry = True
        event = "PUT_SETTLED_ITM"

    state.option_strike = None
    state.option_premium = None

    return _record(
        state,
        date,
        event,
        cashflow=settlement_cashflow,
        cost=cost,
        settlement_price=float(settlement_price),
        intrinsic=intrinsic,
        quantity=state.lot_size,
    )


def enter_future(state, date, futures_price, cost=0.0):
    """
    Establish the synthetic long after an ITM put settlement.

    Futures entry itself has no notional cashflow.  Subsequent futures P&L is
    realised through daily variation margin.
    """

    if state.state != "PENDING_FUTURE_ENTRY":
        raise ValueError("Future entry is not pending.")

    state.future_price = float(futures_price)
    state.pending_future_entry = False
    state.state = "LONG_FUTURE"

    return _record(
        state,
        date,
        "ENTER_FUTURE",
        cashflow=0.0,
        cost=cost,
        futures_price=float(futures_price),
        quantity=state.lot_size,
    )


def mark_future(state, date, futures_price):
    """
    Apply daily futures variation margin.

    The stored future price is the previous settlement/mark.  Therefore each
    price movement is posted to cash exactly once.
    """

    if state.state not in {"LONG_FUTURE", "SHORT_CALL"}:
        raise ValueError("No long future is open.")

    old_price = state.future_price
    new_price = float(futures_price)

    pnl = (new_price - old_price) * state.lot_size
    state.future_price = new_price

    return _record(
        state,
        date,
        "FUTURE_MTM",
        cashflow=pnl,
        previous_price=old_price,
        futures_price=new_price,
        quantity=state.lot_size,
    )


def sell_call(state, date, strike, premium, cost=0.0):
    """Sell one call lot against the matched long NIFTY future."""

    if state.state != "LONG_FUTURE":
        raise ValueError("Call requires an open long future.")

    state.state = "SHORT_CALL"
    state.option_strike = float(strike)
    state.option_premium = float(premium)

    premium_cashflow = float(premium) * state.lot_size

    return _record(
        state,
        date,
        "SELL_CALL",
        cashflow=premium_cashflow,
        cost=cost,
        strike=float(strike),
        premium=float(premium),
        quantity=state.lot_size,
    )


def settle_call_expiry(state, date, settlement_price, cost=0.0):
    """
    Cash-settle the short call.

    OTM:
        retain premium and keep the long future.

    ITM:
        pay intrinsic value and mark the long future for exit.
        The future is NOT closed on the option-expiry date.
    """

    if state.state != "SHORT_CALL":
        raise ValueError("No short call is open.")

    strike = state.option_strike
    intrinsic = max(float(settlement_price) - strike, 0.0)
    settlement_cashflow = -intrinsic * state.lot_size

    if intrinsic == 0:
        state.state = "LONG_FUTURE"
        state.pending_future_exit = False
        event = "CALL_EXPIRED_OTM"
    else:
        state.state = "PENDING_FUTURE_EXIT"
        state.pending_future_exit = True
        event = "CALL_SETTLED_ITM"

    state.option_strike = None
    state.option_premium = None

    return _record(
        state,
        date,
        event,
        cashflow=settlement_cashflow,
        cost=cost,
        settlement_price=float(settlement_price),
        intrinsic=intrinsic,
        quantity=state.lot_size,
    )


def exit_future(state, date, futures_price, cost=0.0):
    """
    Close the long future after an ITM call settlement.

    Any movement from the most recent futures mark to the supplied exit price
    is realised as final variation P&L.
    """

    if state.state != "PENDING_FUTURE_EXIT":
        raise ValueError("Future exit is not pending.")

    exit_price = float(futures_price)
    pnl = (exit_price - state.future_price) * state.lot_size

    state.future_price = None
    state.pending_future_exit = False
    state.state = "CASH"

    return _record(
        state,
        date,
        "EXIT_FUTURE",
        cashflow=pnl,
        cost=cost,
        futures_price=exit_price,
        quantity=state.lot_size,
    )


def roll_future(
    state,
    date,
    expiring_futures_price,
    next_futures_price,
    close_cost=0.0,
    open_cost=0.0,
):
    """
    Roll an existing long future.

    The expiring contract is closed and the next contract is opened as two
    distinct transactions. This preserves the economics of the futures basis
    rather than constructing an artificial continuous-price splice.

    A roll is permitted both when the future is held on its own and when it
    supports an outstanding short call. In the latter case, the short call
    remains open and the strategy remains in the SHORT_CALL state.
    """

    if state.state not in {"LONG_FUTURE", "SHORT_CALL"}:
        raise ValueError("Future roll requires an open long-future position.")

    close_price = float(expiring_futures_price)
    next_price = float(next_futures_price)

    pnl = (close_price - state.future_price) * state.lot_size

    close_record = _record(
        state,
        date,
        "ROLL_CLOSE_FUTURE",
        cashflow=pnl,
        cost=close_cost,
        futures_price=close_price,
        quantity=state.lot_size,
    )

    state.future_price = next_price

    open_record = _record(
        state,
        date,
        "ROLL_OPEN_FUTURE",
        cashflow=0.0,
        cost=open_cost,
        futures_price=next_price,
        quantity=state.lot_size,
    )

    return close_record, open_record


def ledger_reconciliation(state, initial_cash):
    """
    Reconcile terminal cash against all posted ledger cashflows.

    Returns zero when the ledger and state cash account agree exactly, subject
    only to floating-point arithmetic.
    """

    ledger_net = sum(record["net_cashflow"] for record in state.ledger)
    expected_cash = float(initial_cash) + ledger_net

    return state.cash - expected_cash
