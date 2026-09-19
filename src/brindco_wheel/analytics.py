"""Portfolio performance, attribution and stress summaries."""

import numpy as np
import pandas as pd


def performance(
    nav: pd.DataFrame,
    column: str = "nav",
    risk_free_annual: float = 0.0,
    initial_capital: float | None = None,
) -> dict:
    x = nav.sort_values("trade_date").copy()
    values = x[column].astype(float)
    base = float(initial_capital) if initial_capital is not None else float(values.iloc[0])
    ret = values.pct_change()
    if initial_capital is not None:
        ret.iloc[0] = values.iloc[0] / base - 1
    ret = ret.dropna()
    years = (pd.Timestamp(x.trade_date.iloc[-1]) - pd.Timestamp(x.trade_date.iloc[0])).days / 365.25
    cagr = (values.iloc[-1] / base) ** (1 / years) - 1 if years > 0 else np.nan
    vol = ret.std(ddof=1) * np.sqrt(252)
    excess = ret - risk_free_annual / 252
    downside = np.sqrt(np.mean(np.minimum(excess, 0) ** 2)) * np.sqrt(252)
    sharpe = excess.mean() / ret.std(ddof=1) * np.sqrt(252) if ret.std(ddof=1) > 0 else np.nan
    sortino = excess.mean() * 252 / downside if downside > 0 else np.nan
    dd = values / values.cummax() - 1
    trough = dd.idxmin()
    peak = values.loc[:trough].idxmax()
    rec = x.index[(x.index > trough) & (values >= values.loc[peak])]
    return dict(
        initial_nav=base,
        final_nav=float(values.iloc[-1]),
        total_return=float(values.iloc[-1] / base - 1),
        cagr=float(cagr),
        volatility=float(vol),
        sharpe=float(sharpe),
        sortino=float(sortino),
        max_drawdown=float(dd.min()),
        drawdown_peak=str(x.loc[peak, "trade_date"].date()),
        drawdown_trough=str(x.loc[trough, "trade_date"].date()),
        drawdown_recovery=str(x.loc[rec[0], "trade_date"].date()) if len(rec) else None,
        calmar=float(cagr / abs(dd.min())) if dd.min() < 0 else np.nan,
    )


def wheel_diagnostics(events: pd.DataFrame) -> dict:
    def n(event):
        return int(events.event.eq(event).sum())

    puts = n("SELL_CSP")
    calls = n("SELL_COVERED_CALL")
    callaways = n("CALL_AWAY") + n("PARTIAL_CALL_AWAY")
    sale_by_contract = {}
    expired_premium = 0.0
    settled_premium = 0.0
    for row in events.sort_values(["trade_date"], kind="stable").itertuples(index=False):
        if row.event in {"SELL_CSP", "SELL_COVERED_CALL"}:
            sale_by_contract[(row.symbol, row.option_type, row.expiry)] = float(
                row.premium_cashflow
            )
        elif row.event in {
            "PUT_EXPIRED_OTM",
            "PUT_ASSIGNED",
            "CALL_EXPIRED_OTM",
            "CALL_AWAY",
            "PARTIAL_CALL_AWAY",
        }:
            premium = sale_by_contract.pop((row.symbol, row.option_type, row.expiry), 0.0)
            settled_premium += premium
            if row.event in {"PUT_EXPIRED_OTM", "CALL_EXPIRED_OTM"}:
                expired_premium += premium
    return dict(
        csp_cycles=puts,
        assignments=n("PUT_ASSIGNED"),
        assignment_rate=n("PUT_ASSIGNED") / puts if puts else np.nan,
        covered_calls=calls,
        callaways=callaways,
        callaway_rate=callaways / calls if calls else np.nan,
        premium_capture_ratio=expired_premium / settled_premium if settled_premium else np.nan,
        premium_capture_definition="Premium on options expiring OTM divided by premium on all settled options; terminal open sales excluded",
        average_put_premium=float(
            events.loc[events.event.eq("SELL_CSP"), "premium_cashflow"].mean()
        )
        if puts
        else np.nan,
        average_call_premium=float(
            events.loc[events.event.eq("SELL_COVERED_CALL"), "premium_cashflow"].mean()
        )
        if calls
        else np.nan,
        total_premium=float(events.premium_cashflow.sum()),
        put_premium=float(events.loc[events.event.eq("SELL_CSP"), "premium_cashflow"].sum()),
        call_premium=float(
            events.loc[events.event.eq("SELL_COVERED_CALL"), "premium_cashflow"].sum()
        ),
    )


def cycle_log(events: pd.DataFrame) -> pd.DataFrame:
    """Summarise each Wheel cycle from initial CSP sale to its observed terminal state."""
    rows = []

    for (symbol, cycle_id), g in events.groupby(["symbol", "cycle_id"], sort=False):
        g = g.sort_values("trade_date", kind="stable")

        start_date = pd.Timestamp(g.trade_date.iloc[0])
        last_date = pd.Timestamp(g.trade_date.iloc[-1])

        event_set = set(g.event)

        assigned = "PUT_ASSIGNED" in event_set
        called_away = ("CALL_AWAY" in event_set) or ("PARTIAL_CALL_AWAY" in event_set)
        put_expired = "PUT_EXPIRED_OTM" in event_set

        if called_away:
            terminal_state = "CALLED_AWAY"
            completed = True
        elif put_expired:
            terminal_state = "PUT_EXPIRED_OTM"
            completed = True
        elif assigned:
            terminal_state = "OPEN_STOCK_CYCLE"
            completed = False
        else:
            terminal_state = "OPEN_SHORT_PUT"
            completed = False

        put_premium = float(g.loc[g.event.eq("SELL_CSP"), "premium_cashflow"].sum())
        call_premium = float(g.loc[g.event.eq("SELL_COVERED_CALL"), "premium_cashflow"].sum())

        stock_cashflow = float(g.stock_cashflow.sum())

        assignment_cashflow = float(g.loc[g.event.eq("PUT_ASSIGNED"), "stock_cashflow"].sum())

        callaway_cashflow = float(
            g.loc[
                g.event.isin(["CALL_AWAY", "PARTIAL_CALL_AWAY"]),
                "stock_cashflow",
            ].sum()
        )

        rows.append(
            {
                "symbol": symbol,
                "cycle_id": int(cycle_id),
                "start_date": start_date,
                "last_event_date": last_date,
                "duration_days_observed": (last_date - start_date).days,
                "terminal_state": terminal_state,
                "completed": completed,
                "assigned": assigned,
                "called_away": called_away,
                "put_expired_otm": put_expired,
                "covered_calls_sold": int(g.event.eq("SELL_COVERED_CALL").sum()),
                "put_premium": put_premium,
                "call_premium": call_premium,
                "total_option_premium": put_premium + call_premium,
                "assignment_cashflow": assignment_cashflow,
                "callaway_cashflow": callaway_cashflow,
                "stock_cashflow": stock_cashflow,
                "event_count": len(g),
            }
        )

    return (
        pd.DataFrame(rows).sort_values(["start_date", "symbol", "cycle_id"]).reset_index(drop=True)
    )


def drawdown_episodes(nav: pd.DataFrame, column: str = "net_nav") -> pd.DataFrame:
    rows = []
    peak_value = None
    peak_date = None
    trough_value = None
    trough_date = None
    for date, value in nav[["trade_date", column]].itertuples(index=False, name=None):
        value = float(value)
        if peak_value is None or value >= peak_value:
            if trough_date is not None:
                rows.append(
                    dict(
                        peak_date=peak_date,
                        trough_date=trough_date,
                        recovery_date=date,
                        depth=trough_value / peak_value - 1,
                        duration_days=(date - peak_date).days,
                    )
                )
                trough_date = None
                trough_value = None
            peak_value = value
            peak_date = date
        elif trough_date is None or value < trough_value:
            trough_value = value
            trough_date = date
    if trough_date is not None:
        rows.append(
            dict(
                peak_date=peak_date,
                trough_date=trough_date,
                recovery_date=pd.NaT,
                depth=trough_value / peak_value - 1,
                duration_days=(nav.trade_date.iloc[-1] - peak_date).days,
            )
        )
    return pd.DataFrame(rows)


def attribution(
    events: pd.DataFrame,
    positions: pd.DataFrame,
    dividends: pd.DataFrame,
    costs: pd.DataFrame,
    interest: float,
    initial_capital: float,
    final_nav: float,
) -> pd.DataFrame:
    # Stock cashflow plus terminal stock value is the realized + unrealized stock leg.
    terminal = positions.loc[positions.trade_date.eq(positions.trade_date.max())]
    values = {
        "put_premium": float(events.loc[events.event.eq("SELL_CSP"), "premium_cashflow"].sum()),
        "call_premium": float(
            events.loc[events.event.eq("SELL_COVERED_CALL"), "premium_cashflow"].sum()
        ),
        "stock_delivery_and_terminal_value": float(
            events.stock_cashflow.sum() + terminal.stock_market_value.sum()
        ),
        "dividends": float(dividends.dividend_cashflow.sum()),
        "cash_interest": float(interest),
        "transaction_costs": -float(costs.total_cost.sum()),
        "terminal_short_option_liability": float(terminal.short_option_market_value.sum()),
    }
    result = pd.DataFrame([{"component": k, "rupees": v} for k, v in values.items()])
    difference = result.rupees.sum() - (final_nav - initial_capital)
    if abs(difference) > 0.01:
        raise AssertionError(f"Attribution does not reconcile: {difference}")
    return result


def stress_episode(
    nav: pd.DataFrame,
    positions: pd.DataFrame,
    events: pd.DataFrame,
    vix: pd.DataFrame,
    start="2020-03-03",
    end="2020-03-23",
):
    nav_window = nav.loc[nav.trade_date.between(start, end)].copy()
    pos = positions.loc[
        positions.trade_date.between(start, end)
        & ((positions.shares > 0) | positions.option_type.notna())
    ].copy()
    ev = events.loc[events.trade_date.between(start, end)].copy()
    v = vix.loc[vix.date.between(start, end), ["date", "close"]].rename(
        columns={"date": "trade_date", "close": "india_vix"}
    )
    return nav_window.merge(v, on="trade_date", how="left"), pos, ev


def portfolio_statistics(
    nav: pd.DataFrame,
    column: str,
    initial_capital: float | None = None,
) -> dict:
    """VectorBT-style portfolio statistics derived from existing daily NAV."""
    x = nav.sort_values("trade_date").copy()
    x["trade_date"] = pd.to_datetime(x["trade_date"])

    base_stats = performance(
        x,
        column=column,
        initial_capital=initial_capital,
    )

    values = x[column].astype(float)
    returns = values.pct_change()

    if initial_capital is not None:
        returns.iloc[0] = values.iloc[0] / float(initial_capital) - 1

    returns = returns.dropna()

    positive = int((returns > 0).sum())
    negative = int((returns < 0).sum())
    flat = int((returns == 0).sum())
    total_days = len(returns)

    stats = dict(base_stats)

    stats.update(
        {
            "start_date": str(x["trade_date"].iloc[0].date()),
            "end_date": str(x["trade_date"].iloc[-1].date()),
            "calendar_duration_days": int(
                (x["trade_date"].iloc[-1] - x["trade_date"].iloc[0]).days
            ),
            "trading_days": int(len(x)),
            "best_day": float(returns.max()),
            "worst_day": float(returns.min()),
            "positive_days": positive,
            "negative_days": negative,
            "flat_days": flat,
            "positive_day_rate": (positive / total_days if total_days else np.nan),
            "negative_day_rate": (negative / total_days if total_days else np.nan),
        }
    )

    return stats


def cycle_statistics(cycles: pd.DataFrame) -> dict:
    """
    Gross completed-cycle statistics.

    Gross cycle P&L =
        total option premium + stock cashflow

    Excludes dividends, transaction costs and cash interest because those are
    not allocated to individual cycles in the existing accounting model.
    """
    completed = cycles.loc[cycles["completed"].astype(bool)].copy()

    completed["gross_cycle_pnl"] = completed["total_option_premium"].astype(float) + completed[
        "stock_cashflow"
    ].astype(float)

    winners = completed.loc[completed["gross_cycle_pnl"] > 0]
    losers = completed.loc[completed["gross_cycle_pnl"] < 0]
    breakeven = completed.loc[completed["gross_cycle_pnl"] == 0]

    gross_profit = float(winners["gross_cycle_pnl"].sum())
    gross_loss = float(losers["gross_cycle_pnl"].sum())

    avg_winner = float(winners["gross_cycle_pnl"].mean()) if len(winners) else np.nan
    avg_loser = float(losers["gross_cycle_pnl"].mean()) if len(losers) else np.nan

    return {
        "total_cycles": int(len(cycles)),
        "completed_cycles": int(len(completed)),
        "open_cycles": int((~cycles["completed"].astype(bool)).sum()),
        "winning_cycles": int(len(winners)),
        "losing_cycles": int(len(losers)),
        "breakeven_cycles": int(len(breakeven)),
        "gross_win_rate": (len(winners) / len(completed) if len(completed) else np.nan),
        "gross_loss_rate": (len(losers) / len(completed) if len(completed) else np.nan),
        "average_winner": avg_winner,
        "average_loser": avg_loser,
        "median_winner": (float(winners["gross_cycle_pnl"].median()) if len(winners) else np.nan),
        "median_loser": (float(losers["gross_cycle_pnl"].median()) if len(losers) else np.nan),
        "best_cycle": (float(completed["gross_cycle_pnl"].max()) if len(completed) else np.nan),
        "worst_cycle": (float(completed["gross_cycle_pnl"].min()) if len(completed) else np.nan),
        "gross_profit": gross_profit,
        "gross_loss": gross_loss,
        "profit_factor": (gross_profit / abs(gross_loss) if gross_loss < 0 else np.nan),
        "payoff_ratio": (
            avg_winner / abs(avg_loser)
            if pd.notna(avg_winner) and pd.notna(avg_loser) and avg_loser < 0
            else np.nan
        ),
        "expectancy_per_completed_cycle": (
            float(completed["gross_cycle_pnl"].mean()) if len(completed) else np.nan
        ),
        "mean_completed_duration_days": (
            float(completed["duration_days_observed"].mean()) if len(completed) else np.nan
        ),
        "median_completed_duration_days": (
            float(completed["duration_days_observed"].median()) if len(completed) else np.nan
        ),
        "average_winner_duration_days": (
            float(winners["duration_days_observed"].mean()) if len(winners) else np.nan
        ),
        "average_loser_duration_days": (
            float(losers["duration_days_observed"].mean()) if len(losers) else np.nan
        ),
        "longest_completed_cycle_days": (
            int(completed["duration_days_observed"].max()) if len(completed) else 0
        ),
    }


def capital_statistics(capital: pd.DataFrame) -> dict:
    """Summary statistics derived from existing capital-utilisation output."""
    return {
        "average_utilisation": float(capital["capital_utilisation_pct"].mean()),
        "median_utilisation": float(capital["capital_utilisation_pct"].median()),
        "peak_utilisation": float(capital["capital_utilisation_pct"].max()),
        "average_commitment": float(capital["capital_commitment_pct"].mean()),
        "average_capital_deployed": float(capital["capital_deployed"].mean()),
        "average_idle_capital": float(capital["idle_capital"].mean()),
        "average_assignment_reserve": float(capital["assignment_reserve"].mean()),
        "average_estimated_margin": float(capital["total_estimated_margin"].mean()),
        "peak_estimated_margin": float(capital["total_estimated_margin"].max()),
    }
