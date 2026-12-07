"""Provisional V4 gross engine, isolated from the frozen V3 implementation.

V3 function provenance remains beside copied definitions. Rights adjustments and
their associated cash events are V4 changes; run one configuration at a time.
"""

import pandas as pd
import numpy as np

# Defaults are needed by the notebook function's Python default arguments.
# run_baseline replaces these values before each sequential simulation.
BACKTEST_START = pd.Timestamp("2020-03-02")
BACKTEST_END = pd.Timestamp("2026-06-30")
ALLOW_NEW_CSP_ONLY_IF_UNIVERSE_MEMBER = True
PUT_TYPE, CALL_TYPE = "PE", "CE"
TARGET_DELTA = CALL_TARGET_DELTA = 0.25
DELTA_MIN = CALL_DELTA_MIN = 0.20
DELTA_MAX = CALL_DELTA_MAX = 0.30
MIN_DTE, MAX_DTE = 20, 35
PORTFOLIO_INITIAL_CAPITAL = 20_000_000.0
PORTFOLIO_CASH_BUFFER = 1_000_000.0
PORTFOLIO_CSP_LOTS = 1
PORTFOLIO_SIZING_MODE = "FIXED"
PORTFOLIO_MAX_ASSIGNMENT_PCT_PER_SYMBOL = 0.10
USE_CALL_COST_BASIS_FLOOR = True
share_actions = pd.DataFrame(columns=["ex_date", "symbol", "action_type"])
rights_prices = pd.DataFrame(columns=["trade_date", "symbol", "close"])




# Source: notebook 05, cell 65, function make_wheel_state
def make_wheel_state(symbol):
    """
    Create an empty Wheel state for one underlying.
    """

    return {
        "symbol": symbol,

        # Current economic state
        "state": "CASH",

        # Shares
        "shares": 0,
        "share_entry_price": None,
        "effective_cost_basis": None,
        "share_entry_date": None,

        # Current short option
        "option_type": None,
        "option_strike": None,
        "option_expiry": None,
        "option_entry_date": None,
        "option_entry_price": None,
        "option_lot_size": None,
        "option_lots": 0,

        # Cycle accounting
        "cycle_id": 0,
        "cycle_premium_per_share": 0.0,
        "cumulative_premium": 0.0,

        # Diagnostics
        "put_cycles": 0,
        "assignments": 0,
        "call_cycles": 0,
        "call_aways": 0,
    }


# Source: notebook 05, cell 66, function make_trade_record
def make_trade_record(
    trade_date,
    symbol,
    event,
    state_before,
    state_after,
    option_type=None,
    expiry=None,
    strike=None,
    option_price=None,
    spot=None,
    lot_size=None,
    lots=0,
    shares=0,
    premium_cashflow=0.0,
    stock_cashflow=0.0,
    cycle_id=None,
):
    """
    Standardised event record for the Wheel engine.

    Positive cashflow = cash received.
    Negative cashflow = cash paid.
    """

    return {
        "trade_date": pd.Timestamp(trade_date),
        "symbol": symbol,
        "event": event,
        "state_before": state_before,
        "state_after": state_after,
        "option_type": option_type,
        "expiry": (
            pd.Timestamp(expiry)
            if expiry is not None
            else pd.NaT
        ),
        "strike": strike,
        "option_price": option_price,
        "spot": spot,
        "lot_size": lot_size,
        "lots": lots,
        "shares": shares,
        "premium_cashflow": premium_cashflow,
        "stock_cashflow": stock_cashflow,
        "cycle_id": cycle_id,
    }


# Source: notebook 05, cell 71, function clear_short_option
def clear_short_option(state):
    state["option_type"] = None
    state["option_strike"] = None
    state["option_expiry"] = None
    state["option_entry_date"] = None
    state["option_entry_price"] = None
    state["option_lot_size"] = None
    state["option_lots"] = 0

    return state


# Source: notebook 05, cell 99, function get_underlying_settlement
def get_underlying_settlement(
    cash_data,
    symbol,
    expiry_date,
):
    expiry_date = pd.Timestamp(expiry_date)

    cash_max_date = cash_data["trade_date"].max()

    if expiry_date > cash_max_date:
        raise ValueError(
            f"Contractual expiry {expiry_date.date()} is beyond "
            f"available cash data ending {cash_max_date.date()}"
        )

    symbol_rows = cash_data.loc[
        cash_data["symbol"] == symbol
    ]

    if symbol_rows.empty:
        raise ValueError(
            f"No cash EOD data found for symbol {symbol}"
        )

    eligible_rows = symbol_rows.loc[
        symbol_rows["trade_date"] <= expiry_date
    ]

    if eligible_rows.empty:
        raise ValueError(
            f"No cash EOD data found for {symbol} on or before "
            f"{expiry_date.date()}"
        )

    settlement_date = eligible_rows["trade_date"].max()

    settlement_row = eligible_rows.loc[
        eligible_rows["trade_date"] == settlement_date
    ]

    if len(settlement_row) != 1:
        raise ValueError(
            f"Expected exactly one cash row for {symbol} on "
            f"{settlement_date.date()}, found {len(settlement_row)}"
        )

    settlement_close = float(
        settlement_row.iloc[0]["close"]
    )

    return settlement_date, settlement_close


# Source: notebook 05, cell 100, function settle_short_put_expiry
def settle_short_put_expiry(state, cash_data):
    if state["state"] != "SHORT_PUT":
        raise ValueError(
            f"Cannot settle put expiry from state={state['state']}"
        )

    if state["option_type"] != PUT_TYPE:
        raise ValueError(
            f"Expected {PUT_TYPE}, found {state['option_type']}"
        )

    contractual_expiry = pd.Timestamp(
        state["option_expiry"]
    )

    settlement_date, spot_at_expiry = (
        get_underlying_settlement(
            cash_data,
            state["symbol"],
            contractual_expiry,
        )
    )

    strike = float(state["option_strike"])
    lot_size = int(state["option_lot_size"])
    lots = int(state["option_lots"])

    shares_obligation = lot_size * lots

    state_before = state["state"]

    is_itm = spot_at_expiry < strike

    # =========================================================
    # OTM / ATM PUT
    # =========================================================
    if not is_itm:

        state["state"] = "CASH"

        record = make_trade_record(
            trade_date=settlement_date,
            symbol=state["symbol"],
            event="PUT_EXPIRED_OTM",
            state_before=state_before,
            state_after="CASH",
            option_type=PUT_TYPE,
            expiry=contractual_expiry,
            strike=strike,
            option_price=0.0,
            spot=spot_at_expiry,
            lot_size=lot_size,
            lots=lots,
            shares=0,
            premium_cashflow=0.0,
            stock_cashflow=0.0,
            cycle_id=state["cycle_id"],
        )

        clear_short_option(state)

        return state, record

    # =========================================================
    # ITM PUT -> physical assignment
    # =========================================================

    stock_cashflow = -(
        strike * shares_obligation
    )

    state["state"] = "SHARES"

    state["shares"] = shares_obligation
    state["share_entry_price"] = strike
    state["share_entry_date"] = settlement_date

    state["effective_cost_basis"] = (
        strike
        - state["cycle_premium_per_share"]
    )

    state["assignments"] += 1

    record = make_trade_record(
        trade_date=settlement_date,
        symbol=state["symbol"],
        event="PUT_ASSIGNED",
        state_before=state_before,
        state_after="SHARES",
        option_type=PUT_TYPE,
        expiry=contractual_expiry,
        strike=strike,
        option_price=0.0,
        spot=spot_at_expiry,
        lot_size=lot_size,
        lots=lots,
        shares=shares_obligation,
        premium_cashflow=0.0,
        stock_cashflow=stock_cashflow,
        cycle_id=state["cycle_id"],
    )

    clear_short_option(state)

    return state, record


# Source: notebook 05, cell 102, function open_short_put
def open_short_put(state, contract, lots=1):
    if state["state"] != "CASH":
        raise ValueError(
            f"Cannot open short put from state={state['state']}"
        )

    if contract["option_type"] != PUT_TYPE:
        raise ValueError(
            f"Expected {PUT_TYPE}, found {contract['option_type']}"
        )

    if ALLOW_NEW_CSP_ONLY_IF_UNIVERSE_MEMBER:
        if not bool(contract["is_universe_member"]):
            raise ValueError(
                "Cannot initiate new CSP outside active annual universe."
            )

    option_price = float(contract["close"])
    lot_size = int(contract["lot_size"])
    lots = int(lots)

    if lots < 1:
        raise ValueError("CSP lots must be >= 1")

    premium_cashflow = (
        option_price
        * lot_size
        * lots
    )

    state_before = state["state"]

    # New CSP = start of a NEW Wheel cycle.
    state["cycle_id"] += 1

    # Critical:
    # reset cycle-specific premium accounting.
    # Lifetime cumulative premium is NOT reset.
    state["cycle_premium_per_share"] = option_price

    state["state"] = "SHORT_PUT"

    state["option_type"] = PUT_TYPE
    state["option_strike"] = float(contract["strike"])
    state["option_expiry"] = pd.Timestamp(contract["expiry"])
    state["option_entry_date"] = pd.Timestamp(contract["trade_date"])
    state["option_entry_price"] = option_price
    state["option_lot_size"] = lot_size
    state["option_lots"] = lots

    state["cumulative_premium"] += premium_cashflow
    state["put_cycles"] += 1

    record = make_trade_record(
        trade_date=contract["trade_date"],
        symbol=state["symbol"],
        event="SELL_CSP",
        state_before=state_before,
        state_after="SHORT_PUT",
        option_type=PUT_TYPE,
        expiry=contract["expiry"],
        strike=float(contract["strike"]),
        option_price=option_price,
        spot=float(contract["spot"]),
        lot_size=lot_size,
        lots=lots,
        shares=lot_size * lots,
        premium_cashflow=premium_cashflow,
        stock_cashflow=0.0,
        cycle_id=state["cycle_id"],
    )

    return state, record


# Source: notebook 05, cell 119, function select_wheel_contract
def select_wheel_contract(
    option_chain,
    trade_date,
    symbol,
    option_type,
    min_strike=None,
    require_universe_member=False,
    max_lot_size=None,
):
    trade_date = pd.Timestamp(trade_date)
    target = TARGET_DELTA if option_type == PUT_TYPE else CALL_TARGET_DELTA
    delta_min = DELTA_MIN if option_type == PUT_TYPE else CALL_DELTA_MIN
    delta_max = DELTA_MAX if option_type == PUT_TYPE else CALL_DELTA_MAX

    candidates = option_chain.loc[
        (option_chain["trade_date"] == trade_date)
        & (option_chain["symbol"] == symbol)
        & (option_chain["option_type"] == option_type)
        & option_chain["delta"].notna()
        & option_chain["abs_delta"].between(
            delta_min,
            delta_max,
            inclusive="both",
        )
        & option_chain["dte"].between(
            MIN_DTE,
            MAX_DTE,
            inclusive="both",
        )
    ].copy()

    if require_universe_member:
        candidates = candidates.loc[
            candidates["is_universe_member"]
        ]

    if min_strike is not None:
        candidates = candidates.loc[
            candidates["strike"] >= float(min_strike)
        ]

    if max_lot_size is not None:
        candidates = candidates.loc[
            candidates["lot_size"] <= int(max_lot_size)
        ]

    if candidates.empty:
        return None

    candidates["delta_distance"] = (
        candidates["abs_delta"] - target
    ).abs()

    candidates = candidates.sort_values(
        [
            "delta_distance",
            "contracts",
            "open_interest",
        ],
        ascending=[
            True,
            False,
            False,
        ],
    )

    return candidates.iloc[0]


# Source: notebook 05, cell 121, function open_covered_call
def open_covered_call(state, contract):

    if state["state"] != "SHARES":
        raise ValueError(
            f"Cannot open covered call from state={state['state']}"
        )

    if contract["option_type"] != CALL_TYPE:
        raise ValueError(
            f"Expected {CALL_TYPE}, found {contract['option_type']}"
        )

    strike = float(contract["strike"])
    option_price = float(contract["close"])
    lot_size = int(contract["lot_size"])

    shares_owned = int(state["shares"])

    if USE_CALL_COST_BASIS_FLOOR:
        if strike < float(state["effective_cost_basis"]):
            raise ValueError(
                "Covered-call strike is below effective cost basis."
            )

    # Maximum number of fully covered option lots.
    lots = shares_owned // lot_size

    if lots < 1:
        raise ValueError(
            "Insufficient shares for one covered-call lot: "
            f"shares={shares_owned}, lot_size={lot_size}"
        )

    covered_shares = lot_size * lots
    residual_shares = shares_owned - covered_shares

    premium_cashflow = (
        option_price
        * covered_shares
    )

    state_before = state["state"]

    state["state"] = "SHORT_CALL"

    state["option_type"] = CALL_TYPE
    state["option_strike"] = strike
    state["option_expiry"] = pd.Timestamp(
        contract["expiry"]
    )
    state["option_entry_date"] = pd.Timestamp(
        contract["trade_date"]
    )
    state["option_entry_price"] = option_price
    state["option_lot_size"] = lot_size
    state["option_lots"] = lots

    # Premium received applies economically across the Wheel cycle.
    #
    # Convert actual rupee premium into premium per ORIGINAL
    # share position so effective cost basis remains meaningful
    # even when only part of the holding is covered.
    premium_per_owned_share = (
        premium_cashflow / shares_owned
    )

    state["cycle_premium_per_share"] += (
        premium_per_owned_share
    )

    state["cumulative_premium"] += (
        premium_cashflow
    )

    state["effective_cost_basis"] = (
        state["share_entry_price"]
        - state["cycle_premium_per_share"]
    )

    state["call_cycles"] += 1

    record = make_trade_record(
        trade_date=contract["trade_date"],
        symbol=state["symbol"],
        event="SELL_COVERED_CALL",
        state_before=state_before,
        state_after="SHORT_CALL",
        option_type=CALL_TYPE,
        expiry=contract["expiry"],
        strike=strike,
        option_price=option_price,
        spot=float(contract["spot"]),
        lot_size=lot_size,
        lots=lots,
        shares=covered_shares,
        premium_cashflow=premium_cashflow,
        stock_cashflow=0.0,
        cycle_id=state["cycle_id"],
    )

    return state, record


# Source: notebook 05, cell 132, function apply_share_corporate_action
def apply_share_corporate_action(
    state,
    action,
):
    if state["shares"] <= 0:
        return state

    action_type = action["action_type"]

    if action_type == "split":

        old = float(action["split_old"])
        new = float(action["split_new"])

        if old <= 0 or new <= 0:
            raise ValueError(
                "Invalid split ratio."
            )

        factor = old / new

    elif action_type == "bonus":

        old = float(action["bonus_old"])
        new = float(action["bonus_new"])

        if old <= 0 or new <= 0:
            raise ValueError(
                "Invalid bonus ratio."
            )

        # Example:
        # Bonus 1:1 -> every 1 old share receives
        # 1 additional share -> total factor = 2.
        factor = (old + new) / old

    else:
        raise ValueError(
            f"Unsupported share action: {action_type}"
        )

    old_shares = int(state["shares"])

    new_shares_float = (
        old_shares * factor
    )

    if not float(new_shares_float).is_integer():
        raise ValueError(
            "Corporate action produces fractional shares: "
            f"symbol={state['symbol']}, "
            f"old_shares={old_shares}, "
            f"factor={factor}"
        )

    new_shares = int(
        new_shares_float
    )

    state["shares"] = new_shares

    if state["share_entry_price"] is not None:
        state["share_entry_price"] /= factor

    if state["effective_cost_basis"] is not None:
        state["effective_cost_basis"] /= factor

    # Historical option premium attributed to the cycle
    # must also be expressed on the new per-share basis.
    state["cycle_premium_per_share"] /= factor

    return state


# Source: notebook 05, cell 137, function settle_short_call_expiry
def settle_short_call_expiry(
    state,
    cash_data,
):
    if state["state"] != "SHORT_CALL":
        raise ValueError(
            f"Cannot settle call from state={state['state']}"
        )

    expiry = pd.Timestamp(
        state["option_expiry"]
    )

    settlement_date, settlement_spot = (
        get_underlying_settlement(
            cash_data=cash_data,
            symbol=state["symbol"],
            expiry_date=expiry,
        )
    )

    strike = float(
        state["option_strike"]
    )

    lot_size = int(
        state["option_lot_size"]
    )

    option_lots = int(
        state["option_lots"]
    )

    covered_shares = (
        lot_size * option_lots
    )

    shares_before = int(
        state["shares"]
    )

    if covered_shares > shares_before:
        raise ValueError(
            "Short call exceeds owned shares: "
            f"covered={covered_shares}, "
            f"owned={shares_before}"
        )

    state_before = state["state"]

    # -----------------------------------------------------
    # ITM CALL -> covered shares called away
    # -----------------------------------------------------

    if settlement_spot > strike:

        stock_cashflow = (
            strike * covered_shares
        )

        remaining_shares = (
            shares_before - covered_shares
        )

        state["call_aways"] += 1

        clear_short_option(state)

        if remaining_shares == 0:

            state["state"] = "CASH"
            state["shares"] = 0

            state["share_entry_price"] = None
            state["effective_cost_basis"] = None
            state["share_entry_date"] = None

            event = "CALL_AWAY"
            state_after = "CASH"

        else:

            state["state"] = "SHARES"
            state["shares"] = remaining_shares

            event = "PARTIAL_CALL_AWAY"
            state_after = "SHARES"

        record = make_trade_record(
            trade_date=settlement_date,
            symbol=state["symbol"],
            event=event,
            state_before=state_before,
            state_after=state_after,
            option_type=CALL_TYPE,
            expiry=expiry,
            strike=strike,
            option_price=0.0,
            spot=settlement_spot,
            lot_size=lot_size,
            lots=option_lots,
            shares=covered_shares,
            premium_cashflow=0.0,
            stock_cashflow=stock_cashflow,
            cycle_id=state["cycle_id"],
        )

        return state, record

    # -----------------------------------------------------
    # OTM / ATM CALL -> expires worthless
    # -----------------------------------------------------

    clear_short_option(state)

    state["state"] = "SHARES"

    record = make_trade_record(
        trade_date=settlement_date,
        symbol=state["symbol"],
        event="CALL_EXPIRED_OTM",
        state_before=state_before,
        state_after="SHARES",
        option_type=CALL_TYPE,
        expiry=expiry,
        strike=strike,
        option_price=0.0,
        spot=settlement_spot,
        lot_size=lot_size,
        lots=option_lots,
        shares=shares_before,
        premium_cashflow=0.0,
        stock_cashflow=0.0,
        cycle_id=state["cycle_id"],
    )

    return state, record


# Source: notebook 05, cell 140, function make_corporate_action_record
def make_corporate_action_record(
    state,
    action,
    shares_before,
    shares_after,
):
    return {
        "trade_date": pd.Timestamp(
            action["ex_date"]
        ),
        "symbol": state["symbol"],
        "event": (
            "STOCK_SPLIT"
            if action["action_type"] == "split"
            else "BONUS_ISSUE"
        ),
        "state_before": "SHARES",
        "state_after": "SHARES",
        "option_type": None,
        "expiry": pd.NaT,
        "strike": None,
        "option_price": None,
        "spot": None,
        "lot_size": None,
        "lots": None,
        "shares": int(shares_after),
        "premium_cashflow": 0.0,
        "stock_cashflow": 0.0,
        "cycle_id": state["cycle_id"],
        "shares_before": int(shares_before),
        "shares_after": int(shares_after),
        "corporate_action_type": action["action_type"],
        "corporate_action_purpose": action["purpose"],
    }


# Source: notebook 05, cell 181, function apply_open_option_corporate_action
def apply_open_option_corporate_action(state, action):

    if state["state"] not in {
        "SHORT_PUT",
        "SHORT_CALL",
    }:
        raise ValueError(
            "Open-option corporate action can only be applied "
            "to SHORT_PUT or SHORT_CALL."
        )

    action_type = action["action_type"]

    if action_type == "rights_option_adjustment":
        contract_matches = (
            np.isclose(
                state["option_strike"],
                float(action["old_strike"]),
                )
                and state["option_lot_size"]
                == int(action["old_lot_size"])
                and pd.Timestamp(state["option_expiry"])
                == pd.Timestamp(action["expiry"])
        )

        if not contract_matches:
            return state

        old_quantity = state["option_lot_size"] * state["option_lots"]
        state["option_strike"] = float(action["adjusted_strike"])
        state["option_lot_size"] = int(action["adjusted_lot_size"])
        new_quantity = state["option_lot_size"] * state["option_lots"]
        if state["state"] == "SHORT_CALL":
            state["rights_coverage_shortfall"] = max(0, new_quantity - state["shares"])
        # The sale premium remains the original cash credit. Only its per-share
        # representation changes when the contract quantity changes.
        state["option_entry_price"] *= old_quantity / new_quantity
        return state

    if action_type == "split":

        factor = (
            action["split_old"]
            / action["split_new"]
        )

    elif action_type == "bonus":

        factor = (
            action["bonus_old"]
            + action["bonus_new"]
        ) / action["bonus_old"]

    else:

        raise ValueError(
            f"Unsupported derivative corporate action: "
            f"{action_type}"
        )

    factor = float(factor)

    if factor <= 0:
        raise ValueError(
            f"Invalid adjustment factor: {factor}"
        )

    # -------------------------
    # Adjust derivative terms
    # -------------------------

    state["option_strike"] = (
        state["option_strike"]
        / factor
    )

    adjusted_lot = (
        state["option_lot_size"]
        * factor
    )

    if not np.isclose(
        adjusted_lot,
        round(adjusted_lot),
    ):
        raise ValueError(
            "Corporate action produced non-integer option lot size: "
            f"{adjusted_lot}"
        )

    state["option_lot_size"] = int(
        round(adjusted_lot)
    )

    # The original option premium cashflow has already occurred.
    # Expressing that premium per adjusted underlying share
    # therefore requires inverse scaling.

    state["option_entry_price"] = (
        state["option_entry_price"]
        / factor
    )

    state["cycle_premium_per_share"] = (
        state["cycle_premium_per_share"]
        / factor
    )

    # -------------------------
    # Covered-call shareholding
    # must adjust simultaneously.
    # -------------------------

    if state["state"] == "SHORT_CALL":

        adjusted_shares = (
            state["shares"]
            * factor
        )

        if not np.isclose(
            adjusted_shares,
            round(adjusted_shares),
        ):
            raise ValueError(
                "Corporate action produced fractional shares: "
                f"{adjusted_shares}"
            )

        state["shares"] = int(
            round(adjusted_shares)
        )

        state["share_entry_price"] = (
            state["share_entry_price"]
            / factor
        )

        state["effective_cost_basis"] = (
            state["effective_cost_basis"]
            / factor
        )

    return state


# Source: notebook 05, cell 184, function make_option_corporate_action_record
def make_option_corporate_action_record(
    state,
    action,
    old_strike,
    old_lot_size,
):

    action_type = action["action_type"]

    if action_type == "split":
        event = "OPTION_ADJUSTED_SPLIT"

    elif action_type == "bonus":
        event = "OPTION_ADJUSTED_BONUS"

    elif action_type == "rights_option_adjustment":
        event = "OPTION_ADJUSTED_RIGHTS"

    else:
        raise ValueError(
            f"Unsupported action type: {action_type}"
        )

    return {
        "trade_date": pd.Timestamp(
            action["ex_date"]
        ),
        "symbol": state["symbol"],
        "event": event,

        # Position remains open.
        "state_before": state["state"],
        "state_after": state["state"],

        "option_type": state["option_type"],
        "expiry": state["option_expiry"],

        # Record POST-adjustment contract terms.
        "strike": state["option_strike"],
        "option_price": 0.0,
        "spot": np.nan,

        "lot_size": state["option_lot_size"],
        "lots": state["option_lots"],

        "shares": (
            state["shares"]
            if state["state"] == "SHORT_CALL"
            else 0
        ),

        "premium_cashflow": 0.0,
        "stock_cashflow": 0.0,
        "cycle_id": state["cycle_id"],

        # Extra audit fields.
        "old_strike": old_strike,
        "old_lot_size": old_lot_size,
        "action_type": action_type,
    }


# Source: notebook 05, cell 205, function make_portfolio_state
def make_portfolio_state():

    return {
        "cash": float(
            PORTFOLIO_INITIAL_CAPITAL
        ),
        "reserved_cash": 0.0,
        "initial_capital": float(
            PORTFOLIO_INITIAL_CAPITAL
        ),
        "cash_buffer": float(
            PORTFOLIO_CASH_BUFFER
        ),
    }


# Source: notebook 05, cell 205, function available_portfolio_cash
def available_portfolio_cash(
    portfolio_state,
):

    return (
        portfolio_state["cash"]
        - portfolio_state["reserved_cash"]
        - portfolio_state["cash_buffer"]
    )


# Source: notebook 05, cell 205, function csp_reserve_required
def csp_reserve_required(
    contract,
    lots=1,
):

    return (
        float(contract["strike"])
        * int(contract["lot_size"])
        * int(lots)
    )



def determine_csp_lots(
    portfolio_state,
    contract,
):
    """Determine CSP lots under the configured sizing rule."""

    if PORTFOLIO_SIZING_MODE == "FIXED":
        return int(PORTFOLIO_CSP_LOTS)

    if PORTFOLIO_SIZING_MODE != "CAPITAL_EFFICIENT":
        raise ValueError(
            f"Unknown sizing mode: "
            f"{PORTFOLIO_SIZING_MODE}"
        )

    reserve_per_lot = csp_reserve_required(
        contract,
        lots=1,
    )

    if reserve_per_lot <= 0:
        return 0

    available = available_portfolio_cash(
        portfolio_state
    )

    max_assignment_per_symbol = (
        PORTFOLIO_INITIAL_CAPITAL
        * PORTFOLIO_MAX_ASSIGNMENT_PCT_PER_SYMBOL
    )

    lots_from_cap = int(
        max_assignment_per_symbol
        // reserve_per_lot
    )

    lots_from_cash = int(
        max(0.0, available)
        // reserve_per_lot
    )

    return max(
        0,
        min(
            lots_from_cap,
            lots_from_cash,
        ),
    )

# Source: notebook 05, cell 205, function reserve_csp_capital
def reserve_csp_capital(
    portfolio_state,
    amount,
):

    amount = float(amount)

    if (
        amount
        > available_portfolio_cash(
            portfolio_state
        )
        + 1e-9
    ):
        raise ValueError(
            "Insufficient available cash "
            "for CSP reserve."
        )

    portfolio_state[
        "reserved_cash"
    ] += amount

    return portfolio_state


# Source: notebook 05, cell 205, function release_csp_reserve
def release_csp_reserve(
    portfolio_state,
    amount,
):

    amount = float(amount)

    portfolio_state[
        "reserved_cash"
    ] -= amount

    if (
        portfolio_state[
            "reserved_cash"
        ] < -1e-6
    ):
        raise ValueError(
            "Portfolio reserved cash "
            "became negative."
        )

    portfolio_state[
        "reserved_cash"
    ] = max(
        0.0,
        portfolio_state[
            "reserved_cash"
        ],
    )

    return portfolio_state


# Source: notebook 05, cell 205, function apply_portfolio_cashflow
def apply_portfolio_cashflow(
    portfolio_state,
    premium_cashflow=0.0,
    stock_cashflow=0.0,
    dividend_cashflow=0.0,
):

    portfolio_state["cash"] += (
        float(premium_cashflow)
        + float(stock_cashflow)
        + float(dividend_cashflow)
    )

    return portfolio_state


# Source: notebook 05, cell 206, function get_portfolio_csp_candidates
def get_portfolio_csp_candidates(
    option_chain,
    wheel_states,
    trade_date,
):

    trade_date = pd.Timestamp(
        trade_date
    )

    cash_symbols = [
        symbol
        for symbol, state
        in wheel_states.items()
        if state["state"] == "CASH"
    ]

    if not cash_symbols:

        return pd.DataFrame()

    day = option_chain.loc[
        (option_chain["trade_date"] == trade_date)
        & (
            option_chain["symbol"].isin(
                cash_symbols
            )
        )
        & (
            option_chain["option_type"]
            == PUT_TYPE
        )
        & (
            option_chain[
                "is_universe_member"
            ]
            == True
        )
        & option_chain[
            "abs_delta"
        ].between(
            DELTA_MIN,
            DELTA_MAX,
        )
        & option_chain[
            "dte"
        ].between(
            MIN_DTE,
            MAX_DTE,
        )
        & (
            option_chain["strike"]
            < option_chain[
                "spot_adjusted"
            ]
        )
        & (
            option_chain["close"] > 0
        )
    ].copy()

    if day.empty:
        return day

    day["delta_distance"] = (
        day["abs_delta"]
        - TARGET_DELTA
    ).abs()

    # Best contract for each CASH symbol.
    day = (
        day.sort_values(
            [
                "symbol",
                "delta_distance",
                "contracts",
                "open_interest",
            ],
            ascending=[
                True,
                True,
                False,
                False,
            ],
        )
        .drop_duplicates(
            subset=["symbol"],
            keep="first",
        )
    )

    day[
        "reserve_required"
    ] = (
        day["strike"]
        * day["lot_size"]
        * PORTFOLIO_CSP_LOTS
    )

    day[
        "premium_cashflow"
    ] = (
        day["close"]
        * day["lot_size"]
        * PORTFOLIO_CSP_LOTS
    )

    # Cross-symbol allocation priority.
    day = (
        day.sort_values(
            [
                "delta_distance",
                "contracts",
                "open_interest",
                "symbol",
            ],
            ascending=[
                True,
                False,
                False,
                True,
            ],
        )
        .reset_index(drop=True)
    )

    return day


# Source: notebook 05, cell 207, function run_wheel_portfolio
def run_wheel_portfolio_v3(
    option_chain,
    cash_data,
    trading_calendar,
    start_date=BACKTEST_START,
    end_date=BACKTEST_END,
):

    start_date = pd.Timestamp(
        start_date
    )

    end_date = pd.Timestamp(
        end_date
    )

    symbols = sorted(
        option_chain["symbol"].unique()
    )

    wheel_states = {
        symbol: make_wheel_state(symbol)
        for symbol in symbols
    }

    portfolio = make_portfolio_state()

    portfolio_log = []
    portfolio_diagnostics = []
    pending_rights = {}
    daily_state_history = []

    # Reserve attached to each currently open CSP.
    csp_reserves = {
        symbol: 0.0
        for symbol in symbols
    }

    calendar_dates = (
        trading_calendar.loc[
            trading_calendar[
                "trade_date"
            ].between(
                start_date,
                end_date,
            ),
            "trade_date"
        ]
        .tolist()
    )

    option_by_date = {date: group for date, group in option_chain.groupby("trade_date", sort=False)}

    # Nominal expiry maps to the latest available EQ session, including holidays.
    # Expiries beyond the cash-data horizon remain open at the backtest end.
    settlement_lookup = {}
    cash_max = cash_data["trade_date"].max()
    cash_dates = {s: pd.DatetimeIndex(g["trade_date"]).sort_values()
                  for s, g in cash_data.groupby("symbol", sort=False)}
    for symbol, expiry in option_chain[["symbol", "expiry"]].drop_duplicates().itertuples(index=False, name=None):
        expiry = pd.Timestamp(expiry)
        if expiry <= cash_max:
            dates = cash_dates.get(symbol, pd.DatetimeIndex([]))
            idx = dates.searchsorted(expiry, side="right") - 1
            if idx >= 0:
                settlement_lookup[(symbol, expiry)] = dates[idx]

    # ----------------------------------------------------------
    # Corporate actions indexed by ex-date for speed.
    # ----------------------------------------------------------

    ca_lookup = {}

    for _, action in (
        share_actions.sort_values(
            [
                "ex_date",
                "symbol",
                "action_type",
            ]
        ).iterrows()
    ):

        key = (
            pd.Timestamp(
                action["ex_date"]
            ),
            action["symbol"],
        )

        ca_lookup.setdefault(
            key,
            []
        ).append(action)

    # ==========================================================
    # DAILY LOOP
    # ==========================================================

    for trade_date in calendar_dates:

        settled_today = set()

        trade_date = pd.Timestamp(
            trade_date
        )

        day_options = option_by_date.get(trade_date, option_chain.iloc[:0])

        # A rights claim survives any intervening call-away. Sell whole
        # entitlements on the first observed trading session of the RE line.
        for symbol, claim in list(pending_rights.items()):
            if trade_date != claim["sale_date"]:
                continue
            sale = rights_prices.loc[(rights_prices.trade_date == trade_date)
                                     & (rights_prices.symbol == claim["right_symbol"])]
            if len(sale) != 1:
                raise ValueError("Missing or duplicate rights-entitlement sale mark")
            price = float(sale.iloc[0].close)
            proceeds = claim["quantity"] * price
            portfolio_log.append(make_trade_record(
                trade_date, symbol, "RIGHTS_ENTITLEMENT_SOLD", wheel_states[symbol]["state"],
                wheel_states[symbol]["state"], spot=price, shares=claim["quantity"],
                stock_cashflow=proceeds, cycle_id=claim["cycle_id"]))
            apply_portfolio_cashflow(portfolio, stock_cashflow=proceeds)
            del pending_rights[symbol]

        # ======================================================
        # A. CORPORATE ACTIONS
        # Process before normal option decisions/settlements.
        # ======================================================

        for symbol in symbols:

            actions_today = ca_lookup.get(
                (
                    trade_date,
                    symbol,
                ),
                [],
            )

            if not actions_today:
                continue

            state = wheel_states[
                symbol
            ]

            for action in actions_today:

                # ----------------------------------------------
                # Shares held without open call
                # ----------------------------------------------

                if state["state"] == "SHARES":

                    shares_before = int(
                        state["shares"]
                    )

                    state = (
                        apply_share_corporate_action(
                            state,
                            action,
                        )
                    )

                    shares_after = int(
                        state["shares"]
                    )

                    record = (
                        make_corporate_action_record(
                            state,
                            action,
                            shares_before,
                            shares_after,
                        )
                    )

                    portfolio_log.append(
                        record
                    )

                # ----------------------------------------------
                # Open put or open covered call
                # ----------------------------------------------

                elif state["state"] in {
                    "SHORT_PUT",
                    "SHORT_CALL",
                }:

                    old_strike = float(
                        state["option_strike"]
                    )

                    old_lot_size = int(
                        state["option_lot_size"]
                    )

                    # If this is an open CSP, its full-assignment
                    # reserve must transform with the adjusted
                    # contract. Economic notional should remain
                    # unchanged.
                    old_reserve = (
                        csp_reserves[symbol]
                    )

                    state = (
                        apply_open_option_corporate_action(
                            state,
                            action,
                        )
                    )

                    if (
                        state["state"]
                        == "SHORT_PUT"
                    ):

                        new_reserve = (
                            float(
                                state[
                                    "option_strike"
                                ]
                            )
                            * int(
                                state[
                                    "option_lot_size"
                                ]
                            )
                            * int(
                                state[
                                    "option_lots"
                                ]
                            )
                        )

                        portfolio[
                            "reserved_cash"
                        ] += (
                            new_reserve
                            - old_reserve
                        )

                        csp_reserves[
                            symbol
                        ] = new_reserve

                    record = (
                        make_option_corporate_action_record(
                            state,
                            action,
                            old_strike,
                            old_lot_size,
                        )
                    )

                    portfolio_log.append(
                        record
                    )

                    if action["action_type"] == "rights_option_adjustment" and state["state"] == "SHORT_CALL":
                        original_shares = int(state["shares"])
                        shortfall = int(state.pop("rights_coverage_shortfall", 0))
                        if shortfall:
                            spot = cash_data.loc[(cash_data.trade_date == trade_date)
                                                 & (cash_data.symbol == symbol), "close"]
                            if len(spot) != 1:
                                raise ValueError("Missing rights coverage purchase price")
                            spot = float(spot.iloc[0])
                            original_basis = original_shares * float(state["share_entry_price"])
                            original_cycle_credit = original_shares * float(state["cycle_premium_per_share"])
                            state["shares"] += shortfall
                            state["share_entry_price"] = (original_basis + shortfall * spot) / state["shares"]
                            state["cycle_premium_per_share"] = original_cycle_credit / state["shares"]
                            state["effective_cost_basis"] = state["share_entry_price"] - state["cycle_premium_per_share"]
                            purchase = make_trade_record(
                                trade_date, symbol, "RIGHTS_COVERAGE_BUY", "SHORT_CALL", "SHORT_CALL",
                                spot=spot, shares=shortfall, stock_cashflow=-shortfall * spot,
                                cycle_id=state["cycle_id"])
                            purchase["shares_before"] = original_shares
                            purchase["shares_after"] = state["shares"]
                            portfolio_log.append(purchase)
                            apply_portfolio_cashflow(portfolio, stock_cashflow=purchase["stock_cashflow"])
                        entitlement = original_shares * int(action["rights_numerator"]) // int(action["rights_denominator"])
                        if entitlement:
                            pending_rights[symbol] = dict(
                                quantity=entitlement, right_symbol=action["right_symbol"],
                                sale_date=pd.Timestamp(action["right_sale_date"]), cycle_id=state["cycle_id"])
                            portfolio_log.append(dict(
                                trade_date=trade_date, symbol=symbol, event="RIGHTS_ENTITLEMENT_ACCRUED",
                                state_before=state["state"], state_after=state["state"],
                                option_type=None, expiry=pd.NaT, strike=np.nan, option_price=np.nan,
                                spot=np.nan, lot_size=np.nan, lots=np.nan, shares=entitlement,
                                premium_cashflow=0.0, stock_cashflow=0.0, cycle_id=state["cycle_id"],
                                rights_theoretical_value=original_shares * float(action["theoretical_benefit_per_share"]),
                                right_symbol=action["right_symbol"]))

                wheel_states[
                    symbol
                ] = state

        # ======================================================
        # B. OPTION EXPIRIES / SETTLEMENTS
        # ======================================================

        for symbol in symbols:

            state = wheel_states[
                symbol
            ]

            if state["state"] not in {
                "SHORT_PUT",
                "SHORT_CALL",
            }:
                continue

            nominal_expiry = pd.Timestamp(
                state["option_expiry"]
            )

            actual_settlement_date = settlement_lookup.get((symbol, nominal_expiry))
            if actual_settlement_date is None or pd.Timestamp(actual_settlement_date) != trade_date:
                continue

            # ----------------------------------------------
            # PUT SETTLEMENT
            # ----------------------------------------------

            if state["state"] == "SHORT_PUT":

                reserve = float(
                    csp_reserves[symbol]
                )

                state, record = (
                    settle_short_put_expiry(
                        state,
                        cash_data,
                    )
                )

                settled_today.add(symbol)

                # Reserved cash ceases to be reserved
                # regardless of expiry outcome.
                release_csp_reserve(
                    portfolio,
                    reserve,
                )

                csp_reserves[
                    symbol
                ] = 0.0

                # If assigned, stock cashflow purchases shares.
                apply_portfolio_cashflow(
                    portfolio,
                    stock_cashflow=record[
                        "stock_cashflow"
                    ],
                )

                portfolio_log.append(
                    record
                )

                wheel_states[
                    symbol
                ] = state

            # ----------------------------------------------
            # CALL SETTLEMENT
            # ----------------------------------------------

            elif state["state"] == "SHORT_CALL":

                state, record = (
                    settle_short_call_expiry(
                        state,
                        cash_data,
                    )
                )

                settled_today.add(symbol)

                apply_portfolio_cashflow(
                    portfolio,
                    stock_cashflow=record[
                        "stock_cashflow"
                    ],
                )

                portfolio_log.append(
                    record
                )

                wheel_states[
                    symbol
                ] = state

        # ======================================================
        # C. SELL COVERED CALLS
        # ======================================================

        for symbol in symbols:

            state = wheel_states[
                symbol
            ]

            if state["state"] != "SHARES" or symbol in settled_today:
                continue

            contract = (
                select_wheel_contract(
                    option_chain=day_options,
                    trade_date=trade_date,
                    symbol=symbol,
                    option_type=CALL_TYPE,
                    min_strike=(
                        state[
                            "effective_cost_basis"
                        ]
                        if USE_CALL_COST_BASIS_FLOOR
                        else None
                    ),
                    require_universe_member=False,
                    max_lot_size=state[
                        "shares"
                    ],
                )
            )

            if contract is None:
                continue

            state, record = (
                open_covered_call(
                    state,
                    contract,
                )
            )

            apply_portfolio_cashflow(
                portfolio,
                premium_cashflow=record[
                    "premium_cashflow"
                ],
            )

            portfolio_log.append(
                record
            )

            wheel_states[
                symbol
            ] = state

        # ======================================================
        # D. NEW CASH-SECURED PUTS
        # ======================================================

        candidates = (
            get_portfolio_csp_candidates(
                option_chain=day_options,
                wheel_states=wheel_states,
                trade_date=trade_date,
            )
        )

        if not candidates.empty:

            candidates = candidates.loc[
                ~candidates["symbol"].isin(
                    settled_today
                )
            ]

            for _, contract in (
                candidates.iterrows()
            ):

                symbol = contract[
                    "symbol"
                ]

                # State may have changed earlier today.
                if (
                    wheel_states[
                        symbol
                    ]["state"]
                    != "CASH"
                ):
                    continue

                # ------------------------------------------
                # Determine position size.
                #
                # FIXED:
                #     uses configured put_lots.
                #
                # CAPITAL_EFFICIENT:
                #     maximises integer lots subject to:
                #       1. full assignment funding,
                #       2. portfolio cash buffer, and
                #       3. per-symbol assignment cap.
                # ------------------------------------------

                selected_lots = (
                    determine_csp_lots(
                        portfolio,
                        contract,
                    )
                )

                if selected_lots < 1:

                    portfolio_diagnostics.append(
                        {
                            "trade_date":
                                trade_date,
                            "symbol":
                                symbol,
                            "reason":
                                "NO_CAPACITY_FOR_CSP",
                            "reserve_required":
                                csp_reserve_required(
                                    contract,
                                    lots=1,
                                ),
                            "available_cash":
                                available_portfolio_cash(
                                    portfolio
                                ),
                        }
                    )

                    continue

                reserve_required = (
                    csp_reserve_required(
                        contract,
                        lots=selected_lots,
                    )
                )

                available = (
                    available_portfolio_cash(
                        portfolio
                    )
                )

                # Defensive capital check.
                if (
                    reserve_required
                    > available + 1e-9
                ):

                    portfolio_diagnostics.append(
                        {
                            "trade_date":
                                trade_date,
                            "symbol":
                                symbol,
                            "reason":
                                "INSUFFICIENT_CASH_FOR_CSP",
                            "reserve_required":
                                reserve_required,
                            "available_cash":
                                available,
                        }
                    )

                    continue

                # Reserve the complete physical-assignment
                # obligation before selling the put.
                reserve_csp_capital(
                    portfolio,
                    reserve_required,
                )

                csp_reserves[
                    symbol
                ] = reserve_required

                # Open the CSP using the selected lot count.
                state, record = (
                    open_short_put(
                        wheel_states[
                            symbol
                        ],
                        contract,
                        lots=selected_lots,
                    )
                )

                # Premium immediately enters cash account.
                apply_portfolio_cashflow(
                    portfolio,
                    premium_cashflow=record[
                        "premium_cashflow"
                    ],
                )

                portfolio_log.append(
                    record
                )

                wheel_states[
                    symbol
                ] = state

        # ======================================================
        # E. DAILY ACCOUNTING SANITY
        # ======================================================

        expected_reserved = sum(
            csp_reserves.values()
        )

        if not np.isclose(
            portfolio[
                "reserved_cash"
            ],
            expected_reserved,
        ):

            raise AssertionError(
                f"Reserve mismatch on "
                f"{trade_date.date()}: "
                f"portfolio="
                f"{portfolio['reserved_cash']}, "
                f"symbol_sum="
                f"{expected_reserved}"
            )

        if (
            portfolio[
                "reserved_cash"
            ] < -1e-6
        ):

            raise AssertionError(
                "Negative reserved cash."
            )

        for symbol, state in wheel_states.items():
            daily_state_history.append(dict(
                trade_date=trade_date, symbol=symbol, state=state["state"],
                shares=int(state["shares"]), option_strike=state["option_strike"],
                option_lot_size=state["option_lot_size"], option_lots=state["option_lots"],
                share_entry_price=state["share_entry_price"],
                effective_cost_basis=state["effective_cost_basis"],
                cycle_id=state["cycle_id"], portfolio_cash=portfolio["cash"]))

    # ==========================================================
    # END-OF-BACKTEST OPEN POSITIONS
    # ==========================================================

    for symbol, state in (
        wheel_states.items()
    ):

        if state["state"] in {
            "SHORT_PUT",
            "SHORT_CALL",
            "SHARES",
        }:

            portfolio_diagnostics.append(
                {
                    "trade_date":
                        end_date,
                    "symbol":
                        symbol,
                    "reason":
                        "OPEN_POSITION_AT_BACKTEST_END",
                    "state":
                        state["state"],
                    "shares":
                        state["shares"],
                    "expiry":
                        state[
                            "option_expiry"
                        ],
                }
            )

    return {
        "portfolio_state":
            portfolio,
        "wheel_states":
            wheel_states,
        "trade_log":
            portfolio_log,
        "diagnostics":
            portfolio_diagnostics,
        "csp_reserves":
            csp_reserves,
        "pending_rights": pending_rights,
        "daily_state_history": daily_state_history,
    }


# Source: notebook 05, cell 208, function reconstruct_portfolio_positions
def reconstruct_portfolio_positions(
    trade_log,
    trading_calendar,
    symbols,
):

    states = {
        symbol: {
            "shares": 0,
            "option_type": None,
            "option_strike": None,
            "option_expiry": None,
            "option_lot_size": 0,
            "option_lots": 0,
            "option_entry_price": None,
        }
        for symbol in symbols
    }

    events_by_date = {
        date: group
        for date, group
        in trade_log.groupby(
            "trade_date",
            sort=True,
        )
    }

    rows = []

    for trade_date in (
        trading_calendar[
            "trade_date"
        ]
    ):

        trade_date = pd.Timestamp(
            trade_date
        )

        day_events = (
            events_by_date.get(
                trade_date
            )
        )

        if day_events is not None:

            for _, event in (
                day_events.iterrows()
            ):

                symbol = event["symbol"]
                event_type = event["event"]

                s = states[symbol]

                # ------------------------------------------
                # New CSP
                # ------------------------------------------

                if event_type == "SELL_CSP":

                    s["option_type"] = "PE"
                    s["option_strike"] = float(
                        event["strike"]
                    )
                    s["option_expiry"] = pd.Timestamp(
                        event["expiry"]
                    )
                    s["option_lot_size"] = int(
                        event["lot_size"]
                    )
                    s["option_lots"] = int(
                        event["lots"]
                    )
                    s["option_entry_price"] = float(
                        event["option_price"]
                    )

                # ------------------------------------------
                # Put expiry / assignment
                # ------------------------------------------

                elif event_type in {
                    "PUT_EXPIRED_OTM",
                    "PUT_ASSIGNED",
                }:

                    if event_type == "PUT_ASSIGNED":
                        s["shares"] += int(
                            event["shares"]
                        )

                    s["option_type"] = None
                    s["option_strike"] = None
                    s["option_expiry"] = None
                    s["option_lot_size"] = 0
                    s["option_lots"] = 0
                    s["option_entry_price"] = None

                # ------------------------------------------
                # Covered call sale
                # ------------------------------------------

                elif event_type == "SELL_COVERED_CALL":

                    s["option_type"] = "CE"
                    s["option_strike"] = float(
                        event["strike"]
                    )
                    s["option_expiry"] = pd.Timestamp(
                        event["expiry"]
                    )
                    s["option_lot_size"] = int(
                        event["lot_size"]
                    )
                    s["option_lots"] = int(
                        event["lots"]
                    )
                    s["option_entry_price"] = float(
                        event["option_price"]
                    )

                # ------------------------------------------
                # Call expiry
                # ------------------------------------------

                elif event_type in {
                    "CALL_EXPIRED_OTM",
                    "CALL_AWAY",
                    "PARTIAL_CALL_AWAY",
                }:

                    if event_type in {
                        "CALL_AWAY",
                        "PARTIAL_CALL_AWAY",
                    }:
                        s["shares"] -= int(
                            event["shares"]
                        )

                    s["option_type"] = None
                    s["option_strike"] = None
                    s["option_expiry"] = None
                    s["option_lot_size"] = 0
                    s["option_lots"] = 0
                    s["option_entry_price"] = None

                # ------------------------------------------
                # Share split / bonus
                # ------------------------------------------

                elif event_type in {
                    "STOCK_SPLIT",
                    "BONUS_ISSUE",
                }:

                    s["shares"] = int(
                        event["shares_after"]
                    )

                elif event_type == "RIGHTS_COVERAGE_BUY":
                    s["shares"] += int(event["shares"])

                # ------------------------------------------
                # Open-option adjustment
                # ------------------------------------------

                elif event_type in {
                    "OPTION_ADJUSTED_SPLIT",
                    "OPTION_ADJUSTED_BONUS",
                    "OPTION_ADJUSTED_RIGHTS",
                }:

                    s["option_strike"] = float(
                        event["strike"]
                    )

                    s["option_lot_size"] = int(
                        event["lot_size"]
                    )

                    # SHORT_CALL adjustment also changes
                    # underlying shares.
                    if (
                        event_type != "OPTION_ADJUSTED_RIGHTS"
                        and
                        s["option_type"] == "CE"
                        and pd.notna(
                            event.get(
                                "shares",
                                np.nan,
                            )
                        )
                        and int(
                            event.get(
                                "shares",
                                0,
                            )
                        ) > 0
                    ):
                        s["shares"] = int(
                            event["shares"]
                        )

        # ----------------------------------------------
        # End-of-day snapshot
        # ----------------------------------------------

        for symbol, s in states.items():

            rows.append(
                {
                    "trade_date":
                        trade_date,
                    "symbol":
                        symbol,
                    "shares":
                        int(s["shares"]),
                    "option_type":
                        s["option_type"],
                    "option_strike":
                        s["option_strike"],
                    "option_expiry":
                        s["option_expiry"],
                    "option_lot_size":
                        int(
                            s["option_lot_size"]
                        ),
                    "option_lots":
                        int(
                            s["option_lots"]
                        ),
                    "option_entry_price":
                        s[
                            "option_entry_price"
                        ],
                }
            )

    return pd.DataFrame(rows)



def run_baseline(
    config,
    options,
    cash_eq,
    actions,
    rights_market,
):
    """
    Run V4 gross portfolio with explicit
    exchange-adjusted rights contracts.
    """

    global TARGET_DELTA
    global DELTA_MIN
    global DELTA_MAX
    global CALL_TARGET_DELTA
    global CALL_DELTA_MIN
    global CALL_DELTA_MAX
    global MIN_DTE
    global MAX_DTE

    global PORTFOLIO_INITIAL_CAPITAL
    global PORTFOLIO_CASH_BUFFER
    global PORTFOLIO_CSP_LOTS
    global PORTFOLIO_SIZING_MODE
    global PORTFOLIO_MAX_ASSIGNMENT_PCT_PER_SYMBOL

    global PUT_TYPE
    global CALL_TYPE
    global USE_CALL_COST_BASIS_FLOOR
    global BACKTEST_START
    global BACKTEST_END
    global share_actions
    global rights_prices

    config.validate()

    TARGET_DELTA = (
        config.put_target_delta
    )
    DELTA_MIN = (
        config.put_delta_min
    )
    DELTA_MAX = (
        config.put_delta_max
    )

    CALL_TARGET_DELTA = (
        config.call_target_delta
    )
    CALL_DELTA_MIN = (
        config.call_delta_min
    )
    CALL_DELTA_MAX = (
        config.call_delta_max
    )

    MIN_DTE = config.min_dte
    MAX_DTE = config.max_dte

    PORTFOLIO_INITIAL_CAPITAL = (
        config.initial_capital
    )

    PORTFOLIO_CASH_BUFFER = (
        config.initial_capital
        * config.cash_buffer_pct
    )

    PORTFOLIO_CSP_LOTS = (
        config.put_lots
    )

    PORTFOLIO_SIZING_MODE = (
        config.sizing_mode
    )

    PORTFOLIO_MAX_ASSIGNMENT_PCT_PER_SYMBOL = (
        config.max_assignment_pct_per_symbol
    )

    PUT_TYPE = "PE"
    CALL_TYPE = "CE"

    USE_CALL_COST_BASIS_FLOOR = (
        config.call_strike_above_basis
    )

    BACKTEST_START = pd.Timestamp(
        config.start_date
    )

    BACKTEST_END = pd.Timestamp(
        config.end_date
    )

    share_actions = actions
    rights_prices = rights_market

    calendar = (
        cash_eq.loc[
            cash_eq.trade_date.between(
                BACKTEST_START,
                BACKTEST_END,
            ),
            ["trade_date"],
        ]
        .drop_duplicates()
        .sort_values("trade_date")
    )

    return (
        run_wheel_portfolio_v3(
            options,
            cash_eq,
            calendar,
            BACKTEST_START,
            BACKTEST_END,
        ),
        calendar,
    )
