import pytest

from src.brindco_wheel.part_b_synthetic import (
    SyntheticWheelState,
    enter_future,
    exit_future,
    ledger_reconciliation,
    mark_future,
    roll_future,
    sell_call,
    sell_put,
    settle_call_expiry,
    settle_put_expiry,
)

INITIAL_CASH = 20_000_000
LOT_SIZE = 75


def make_state():
    return SyntheticWheelState(
        cash=INITIAL_CASH,
        lot_size=LOT_SIZE,
    )


def test_put_expires_otm_premium_retained():
    s = make_state()

    sell_put(
        s,
        "2026-01-02",
        strike=19_500,
        premium=100,
        cost=50,
    )

    assert s.cash == pytest.approx(INITIAL_CASH + 100 * LOT_SIZE - 50)

    settle_put_expiry(
        s,
        "2026-01-29",
        settlement_price=19_800,
        cost=25,
    )

    assert s.state == "CASH"
    assert s.pending_future_entry is False
    assert s.cash == pytest.approx(INITIAL_CASH + 100 * LOT_SIZE - 50 - 25)


def test_complete_itm_put_to_itm_call_cycle():
    """
    Deterministic full synthetic-Wheel path:

    NIFTY around 20,000
    -> sell 19,500 PE
    -> expiry at 19,000
    -> cash-settle put
    -> next session long future at 19,100
    -> sell 19,800 CE
    -> futures MTM
    -> call expiry at 20,100
    -> cash-settle call
    -> next session close future
    -> return to cash
    """

    s = make_state()

    sell_put(
        s,
        "2026-01-02",
        strike=19_500,
        premium=120,
        cost=40,
    )

    settle_put_expiry(
        s,
        "2026-01-29",
        settlement_price=19_000,
        cost=30,
    )

    # Short put loses 500 index points.
    assert s.cash == pytest.approx(INITIAL_CASH + 120 * LOT_SIZE - 500 * LOT_SIZE - 40 - 30)

    assert s.state == "PENDING_FUTURE_ENTRY"
    assert s.pending_future_entry is True

    enter_future(
        s,
        "2026-01-30",
        futures_price=19_100,
        cost=20,
    )

    # Entry is next session and uses the supplied futures price,
    # not the old put strike.
    assert s.state == "LONG_FUTURE"
    assert s.future_price == 19_100
    assert s.future_price != 19_500

    sell_call(
        s,
        "2026-01-30",
        strike=19_800,
        premium=150,
        cost=40,
    )

    mark_future(
        s,
        "2026-02-10",
        futures_price=19_600,
    )

    # +500 points of futures variation margin.
    mtm_record = s.ledger[-1]
    assert mtm_record["cashflow"] == pytest.approx(500 * LOT_SIZE)

    mark_future(
        s,
        "2026-02-26",
        futures_price=20_100,
    )

    settle_call_expiry(
        s,
        "2026-02-26",
        settlement_price=20_100,
        cost=30,
    )

    # Call is 300 points ITM.
    call_record = s.ledger[-1]
    assert call_record["event"] == "CALL_SETTLED_ITM"
    assert call_record["cashflow"] == pytest.approx(-300 * LOT_SIZE)

    assert s.state == "PENDING_FUTURE_EXIT"
    assert s.pending_future_exit is True

    exit_future(
        s,
        "2026-02-27",
        futures_price=20_050,
        cost=20,
    )

    # Final future move: 20,100 -> 20,050 = -50 points.
    exit_record = s.ledger[-1]
    assert exit_record["cashflow"] == pytest.approx(-50 * LOT_SIZE)

    assert s.state == "CASH"
    assert s.future_price is None

    # Full ledger/state reconciliation.
    assert ledger_reconciliation(
        s,
        INITIAL_CASH,
    ) == pytest.approx(0.0)


def test_otm_call_retains_future_and_allows_next_call():
    s = make_state()

    sell_put(s, "2026-01-02", 19_500, 100)
    settle_put_expiry(s, "2026-01-29", 19_000)
    enter_future(s, "2026-01-30", 19_100)

    sell_call(
        s,
        "2026-01-30",
        strike=19_800,
        premium=120,
    )

    settle_call_expiry(
        s,
        "2026-02-26",
        settlement_price=19_700,
    )

    assert s.state == "LONG_FUTURE"
    assert s.future_price == 19_100
    assert s.pending_future_exit is False

    # A subsequent covered call can be sold.
    sell_call(
        s,
        "2026-02-27",
        strike=20_000,
        premium=110,
    )

    assert s.state == "SHORT_CALL"


def test_future_roll_is_two_transactions_and_preserves_basis():
    s = make_state()

    sell_put(s, "2026-01-02", 19_500, 100)
    settle_put_expiry(s, "2026-01-29", 19_000)
    enter_future(s, "2026-01-30", 19_100)

    # First call expires OTM, leaving the future alive.
    sell_call(s, "2026-01-30", 19_800, 100)
    settle_call_expiry(
        s,
        "2026-02-26",
        settlement_price=19_700,
    )

    close_record, open_record = roll_future(
        s,
        "2026-02-26",
        expiring_futures_price=19_720,
        next_futures_price=19_780,
        close_cost=20,
        open_cost=20,
    )

    assert close_record["event"] == "ROLL_CLOSE_FUTURE"
    assert open_record["event"] == "ROLL_OPEN_FUTURE"

    # Old future: 19,100 -> 19,720.
    assert close_record["cashflow"] == pytest.approx(620 * LOT_SIZE)

    # New contract is actually entered at 19,780.
    # The 60-point basis difference is not erased by splicing.
    assert s.future_price == 19_780
    assert open_record["cashflow"] == 0.0

    # Two distinct transaction costs were incurred.
    assert close_record["cost"] == 20
    assert open_record["cost"] == 20


def test_option_and_future_lot_quantities_match():
    s = make_state()

    put_record = sell_put(
        s,
        "2026-01-02",
        19_500,
        100,
    )

    settle_put_expiry(
        s,
        "2026-01-29",
        19_000,
    )

    future_record = enter_future(
        s,
        "2026-01-30",
        19_100,
    )

    call_record = sell_call(
        s,
        "2026-01-30",
        19_800,
        100,
    )

    assert put_record["quantity"] == LOT_SIZE
    assert future_record["quantity"] == LOT_SIZE
    assert call_record["quantity"] == LOT_SIZE


def test_expiry_does_not_automatically_trade_future():
    s = make_state()

    sell_put(s, "2026-01-02", 19_500, 100)

    settle_put_expiry(
        s,
        "2026-01-29",
        settlement_price=19_000,
    )

    # Settlement creates only a pending instruction.
    assert s.state == "PENDING_FUTURE_ENTRY"
    assert s.future_price is None

    events = [x["event"] for x in s.ledger]

    assert events == [
        "SELL_PUT",
        "PUT_SETTLED_ITM",
    ]


def test_future_cannot_be_entered_without_pending_assignment():
    s = make_state()

    with pytest.raises(ValueError):
        enter_future(
            s,
            "2026-01-02",
            futures_price=19_100,
        )


def test_costs_are_explicit_cashflows():
    s = make_state()

    record = sell_put(
        s,
        "2026-01-02",
        strike=19_500,
        premium=100,
        cost=123.45,
    )

    assert record["cost"] == pytest.approx(123.45)
    assert record["net_cashflow"] == pytest.approx(100 * LOT_SIZE - 123.45)


def test_accounting_reconciliation_after_roll():
    s = make_state()

    sell_put(s, "2026-01-02", 19_500, 100, cost=10)
    settle_put_expiry(
        s,
        "2026-01-29",
        19_000,
        cost=10,
    )
    enter_future(
        s,
        "2026-01-30",
        19_100,
        cost=10,
    )

    sell_call(
        s,
        "2026-01-30",
        19_800,
        100,
        cost=10,
    )

    settle_call_expiry(
        s,
        "2026-02-26",
        19_700,
        cost=10,
    )

    roll_future(
        s,
        "2026-02-26",
        19_720,
        19_780,
        close_cost=10,
        open_cost=10,
    )

    assert ledger_reconciliation(
        s,
        INITIAL_CASH,
    ) == pytest.approx(0.0)


def test_future_can_roll_while_short_call_remains_open():
    s = make_state()

    sell_put(s, "2026-01-02", 19_500, 100)
    settle_put_expiry(s, "2026-01-29", 19_000)
    enter_future(s, "2026-01-30", 19_100)

    # Sell a call that remains outstanding while the underlying future rolls.
    sell_call(
        s,
        "2026-01-30",
        strike=20_000,
        premium=100,
    )

    assert s.state == "SHORT_CALL"
    assert s.option_strike == 20_000

    close_record, open_record = roll_future(
        s,
        "2026-02-26",
        expiring_futures_price=19_700,
        next_futures_price=19_760,
        close_cost=20,
        open_cost=20,
    )

    # The futures contract has rolled, but the short call remains untouched.
    assert s.state == "SHORT_CALL"
    assert s.option_strike == 20_000
    assert s.option_premium == 100
    assert s.future_price == 19_760

    assert close_record["event"] == "ROLL_CLOSE_FUTURE"
    assert open_record["event"] == "ROLL_OPEN_FUTURE"

    # Old future: 19,100 -> 19,700.
    assert close_record["cashflow"] == pytest.approx(600 * LOT_SIZE)

    # Ledger must continue to reconcile after rolling beneath the short call.
    assert ledger_reconciliation(
        s,
        INITIAL_CASH,
    ) == pytest.approx(0.0)
