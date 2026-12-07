import pandas as pd
import pytest

from src.brindco_wheel.benchmarks import universe_buy_hold


def test_universe_buy_hold_adjusts_split_and_bonus_shares():
    calendar = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(
                [
                    "2024-01-02",
                    "2024-06-03",
                    "2024-06-04",
                ]
            )
        }
    )

    universe = pd.DataFrame(
        {
            "symbol": ["AAA"],
            "backtest_year": [2024],
        }
    )

    # Unadjusted cash prices:
    # 100 -> 50 after a 2-for-1 split, then
    # 50 -> 25 after a 1:1 bonus.
    cash_eq = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(
                [
                    "2024-01-02",
                    "2024-06-03",
                    "2024-06-04",
                ]
            ),
            "symbol": ["AAA", "AAA", "AAA"],
            "close": [100.0, 50.0, 25.0],
        }
    )

    dividends = pd.DataFrame(
        columns=[
            "symbol",
            "ex_date",
            "dividend_per_share",
        ]
    )

    corporate_actions = pd.DataFrame(
        {
            "symbol": ["AAA", "AAA"],
            "ex_date": pd.to_datetime(
                [
                    "2024-06-03",
                    "2024-06-04",
                ]
            ),
            "action_type": ["split", "bonus"],
            "split_old": [2.0, None],
            "split_new": [1.0, None],
            "bonus_old": [None, 1.0],
            "bonus_new": [None, 1.0],
        }
    )

    result = universe_buy_hold(
        calendar=calendar,
        universe=universe,
        cash_eq=cash_eq,
        dividends=dividends,
        capital=1000.0,
        corporate_actions=corporate_actions,
    )

    # Economic value must remain unchanged across purely mechanical
    # corporate-action price adjustments.
    assert result.nav.tolist() == pytest.approx(
        [1000.0, 1000.0, 1000.0]
    )
