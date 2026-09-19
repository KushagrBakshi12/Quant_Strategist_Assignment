"""Point-in-time dividend adjustment for the cached monthly option chain."""

import numpy as np
import pandas as pd

from .option_chain import bs_delta, solve_iv


def rebuild_point_in_time_chain(
    chain: pd.DataFrame, dividends: pd.DataFrame, evidence: pd.DataFrame, rate: float = 0.06
):
    """Keep a future dividend only after its dated public information is available.

    Evidence is keyed by symbol/ex-date. Events absent from the completed audit,
    or classified UNRESOLVED, are excluded. A publication on a trade date is
    conservatively usable on the next session because no intraday timestamp is
    available for most filings.
    """
    required = {
        "symbol",
        "ex_date",
        "selection_date",
        "announcement_date",
        "entitlement_public_date",
        "information_status",
    }
    if not required <= set(evidence.columns):
        raise ValueError("Incomplete dated dividend evidence")
    proof = evidence.copy()
    for name in ["ex_date", "selection_date", "announcement_date", "entitlement_public_date"]:
        proof[name] = pd.to_datetime(proof[name])
    if proof.duplicated(["symbol", "ex_date"]).any():
        raise ValueError("Ambiguous evidence for one dividend event")
    statuses = {"KNOWN_AS_OF_TRADE", "NOT_KNOWN_AS_OF_TRADE", "UNRESOLVED"}
    if not proof.information_status.isin(statuses).all():
        raise ValueError("Unknown dividend evidence classification")
    for row in proof.itertuples(index=False):
        if row.information_status == "KNOWN_AS_OF_TRADE":
            if pd.isna(row.announcement_date) or pd.isna(row.entitlement_public_date):
                raise ValueError("KNOWN dividend lacks dated amount or entitlement evidence")
            if max(row.announcement_date, row.entitlement_public_date) >= row.selection_date:
                raise ValueError("KNOWN classification contradicts selection date")
        if row.information_status == "NOT_KNOWN_AS_OF_TRADE" and pd.isna(row.announcement_date):
            raise ValueError("Unavailable dividend lacks a dated later announcement")

    # The cached builder added PV per trade-date/symbol/expiry, not per strike.
    periods = chain.loc[
        chain.pv_dividends.gt(0), ["trade_date", "symbol", "expiry"]
    ].drop_duplicates()
    upcoming = periods.merge(
        dividends[["symbol", "ex_date", "dividend_per_share"]], on="symbol", how="left"
    )
    upcoming = upcoming.loc[
        upcoming.ex_date.gt(upcoming.trade_date) & upcoming.ex_date.le(upcoming.expiry)
    ].copy()
    upcoming = upcoming.merge(
        proof[
            [
                "symbol",
                "ex_date",
                "announcement_date",
                "entitlement_public_date",
                "information_status",
            ]
        ],
        on=["symbol", "ex_date"],
        how="left",
        validate="many_to_one",
    )
    upcoming["information_status"] = upcoming.information_status.fillna("NO_DATED_EVIDENCE")
    upcoming["public_after"] = upcoming[["announcement_date", "entitlement_public_date"]].max(
        axis=1
    )
    upcoming.loc[
        upcoming.information_status.isin(["UNRESOLVED", "NO_DATED_EVIDENCE"]), "public_after"
    ] = pd.NaT
    upcoming["included"] = upcoming.public_after.notna() & upcoming.trade_date.gt(
        upcoming.public_after
    )
    upcoming["pv"] = upcoming.dividend_per_share * np.exp(
        -rate * (upcoming.ex_date - upcoming.trade_date).dt.days / 365
    )
    key = ["trade_date", "symbol", "expiry"]
    original = upcoming.groupby(key, as_index=False).agg(
        original_pv=("pv", "sum"), original_n=("ex_date", "count")
    )
    included = (
        upcoming.loc[upcoming.included]
        .groupby(key, as_index=False)
        .agg(pit_pv=("pv", "sum"), pit_n=("ex_date", "count"))
    )
    rebuilt = chain.merge(original, on=key, how="left", validate="many_to_one")
    if not np.allclose(rebuilt.pv_dividends, rebuilt.original_pv.fillna(0), atol=1e-6):
        raise AssertionError("Canonical dividends do not reconstruct cached chain PV")
    if not np.array_equal(rebuilt.n_dividends, rebuilt.original_n.fillna(0).astype(int)):
        raise AssertionError("Canonical dividends do not reconstruct cached chain counts")
    rebuilt = rebuilt.merge(included, on=key, how="left", validate="many_to_one")
    rebuilt["pit_pv"] = rebuilt.pit_pv.fillna(0.0)
    rebuilt["pit_n"] = rebuilt.pit_n.fillna(0).astype(int)
    changed = ~np.isclose(rebuilt.pv_dividends, rebuilt.pit_pv, atol=1e-8)
    rebuilt["pv_dividends"] = rebuilt.pit_pv
    rebuilt["n_dividends"] = rebuilt.pit_n
    rebuilt["spot_adjusted"] = rebuilt.spot - rebuilt.pv_dividends
    for idx, row in rebuilt.loc[
        changed, ["close", "spot_adjusted", "strike", "time_to_expiry", "option_type"]
    ].iterrows():
        iv = solve_iv(
            row.close, row.spot_adjusted, row.strike, row.time_to_expiry, rate, row.option_type
        )
        rebuilt.at[idx, "iv"] = iv
        rebuilt.at[idx, "delta"] = bs_delta(
            row.spot_adjusted, row.strike, row.time_to_expiry, rate, iv, row.option_type
        )
        rebuilt.at[idx, "abs_delta"] = abs(rebuilt.at[idx, "delta"])
    event_summary = upcoming.groupby(
        ["symbol", "ex_date", "information_status"], as_index=False
    ).agg(
        dividend_amount=("dividend_per_share", "first"),
        option_periods=("trade_date", "count"),
        included_periods=("included", "sum"),
        first_candidate_date=("trade_date", "min"),
        last_candidate_date=("trade_date", "max"),
    )
    event_summary = event_summary.merge(
        proof[
            [
                "symbol",
                "ex_date",
                "selection_date",
                "announcement_date",
                "entitlement_public_date",
                "primary_source",
                "entitlement_source",
            ]
        ],
        on=["symbol", "ex_date"],
        how="left",
        validate="one_to_one",
    )
    return rebuilt[chain.columns], event_summary, int(changed.sum())
