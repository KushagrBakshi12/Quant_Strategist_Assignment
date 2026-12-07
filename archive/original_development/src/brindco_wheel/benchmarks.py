"""Official NIFTY 50 TRI and lagged annual-universe comparators."""
import numpy as np
import pandas as pd
from .valuation import ALIASES


def nifty_tri_nav(calendar: pd.DataFrame, tri: pd.DataFrame, capital: float) -> pd.DataFrame:
    x=calendar[["trade_date"]].merge(tri[["date","tri"]],left_on="trade_date",right_on="date",how="left",validate="one_to_one")
    if x.tri.isna().any():raise ValueError("NIFTY TRI does not cover all strategy trading dates")
    if (x.tri<=0).any() or tri.date.duplicated().any():raise ValueError("Invalid TRI series")
    x["nav"]=capital*x.tri/x.tri.iloc[0]
    return x[["trade_date","nav"]]


def universe_buy_hold(
    calendar: pd.DataFrame,
    universe: pd.DataFrame,
    cash_eq: pd.DataFrame,
    dividends: pd.DataFrame,
    capital: float,
    corporate_actions: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """
    Equal-rupee selected-universe buy-and-hold comparator.

    Rebalances on the first strategy session of each calendar year using
    the lagged point-in-time annual universe. Fractional shares are used.

    Because the canonical NSE cash series is unadjusted, split and bonus
    corporate actions explicitly adjust held share quantities on the
    ex-date. Dividends are credited as cash.
    """
    symbols = sorted(universe.symbol.unique())

    prices = cash_eq.loc[
        cash_eq.symbol.isin(symbols + ["SAMMAANCAP", "TMPV"]),
        ["trade_date", "symbol", "close"],
    ]

    lookup = {
        (r.trade_date, r.symbol): float(r.close)
        for r in prices.itertuples(index=False)
    }

    dividend_lookup = {
        (r.ex_date, r.symbol): float(r.dividend_per_share)
        for r in dividends.itertuples(index=False)
        if pd.notna(r.dividend_per_share)
    }

    schedule = {
        int(y): g.symbol.tolist()
        for y, g in universe.groupby("backtest_year")
    }

    action_lookup = {}

    if corporate_actions is not None and not corporate_actions.empty:
        ca = corporate_actions.loc[
            corporate_actions.action_type.isin(["split", "bonus"])
        ].copy()

        for row in ca.itertuples(index=False):
            date = pd.Timestamp(row.ex_date)
            symbol = row.symbol

            if row.action_type == "split":
                old = float(row.split_old)
                new = float(row.split_new)

                if old <= 0 or new <= 0:
                    raise ValueError(
                        f"Invalid split ratio for {symbol} {date.date()}"
                    )

                multiplier = old / new

            elif row.action_type == "bonus":
                old = float(row.bonus_old)
                new = float(row.bonus_new)

                if old <= 0 or new < 0:
                    raise ValueError(
                        f"Invalid bonus ratio for {symbol} {date.date()}"
                    )

                multiplier = (old + new) / old

            action_lookup.setdefault((date, symbol), []).append(multiplier)

    shares = {}
    cash = capital
    rows = []
    current_year = None

    for date in calendar.trade_date:
        date = pd.Timestamp(date)
        year = date.year

        def price(symbol):
            alias = symbol

            for old, new, transition in ALIASES:
                if symbol == old and date >= pd.Timestamp(transition):
                    alias = new

            value = lookup.get((date, alias))

            if value is None:
                raise ValueError(
                    f"Missing benchmark stock close "
                    f"{symbol} {date.date()}"
                )

            return value

        # Apply corporate actions before valuing the ex-date position.
        # Multiple actions on one date compound multiplicatively.
        for symbol in list(shares):
            for multiplier in action_lookup.get((date, symbol), []):
                shares[symbol] *= multiplier

        # Dividends are credited on the ex-date using the shares held
        # after any same-day split/bonus adjustment in the canonical data.
        for symbol, qty in shares.items():
            cash += qty * dividend_lookup.get((date, symbol), 0.0)

        # Rebalance at the first strategy session of each calendar year.
        if year != current_year:
            cash += sum(
                qty * price(symbol)
                for symbol, qty in shares.items()
            )

            names = schedule.get(year)

            if names is None:
                raise ValueError(
                    f"No annual universe for {year}"
                )

            per_name = cash / len(names)

            shares = {
                symbol: per_name / price(symbol)
                for symbol in names
            }

            cash = 0.0
            current_year = year

        nav = cash + sum(
            qty * price(symbol)
            for symbol, qty in shares.items()
        )

        rows.append((date, nav))

    return pd.DataFrame(
        rows,
        columns=["trade_date", "nav"],
    )

