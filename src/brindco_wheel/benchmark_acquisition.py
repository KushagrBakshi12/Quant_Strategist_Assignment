"""Extend official NIFTY 50 TRI and notebook India VIX cache by missing dates."""

import json
import logging
from pathlib import Path

import pandas as pd
import pyarrow as pa

from .acquisition import session

logger = logging.getLogger(__name__)

TRI_URL = "https://www.niftyindices.com/BackPage/getTotalReturnIndexString"
TRI_HEADERS = {
    "Accept": "application/json, text/javascript, */*; q=0.01",
    "Content-Type": "application/json; charset=UTF-8",
    "Origin": "https://www.niftyindices.com",
    "Referer": "https://www.niftyindices.com/reports/historical-data",
    "X-Requested-With": "XMLHttpRequest",
}


def get_tri_chunk(client, start, end):
    start, end = pd.Timestamp(start), pd.Timestamp(end)
    if (end - start).days > 365:
        raise ValueError("NSE Indices limit: 365 days")
    cinfo = (
        "{'name':'NIFTY 50','startDate':'"
        + start.strftime("%d-%b-%Y")
        + "','endDate':'"
        + end.strftime("%d-%b-%Y")
        + "','indexName':'NIFTY 50'}"
    )
    r = client.post(TRI_URL, headers=TRI_HEADERS, json={"cinfo": cinfo}, timeout=30)
    r.raise_for_status()
    obj = json.loads(r.text.lstrip("\ufeff"))
    if not isinstance(obj, list) or not obj:
        raise ValueError("No TRI observations from official endpoint")
    x = pd.DataFrame(obj).rename(
        columns={
            "Index Name": "index_name",
            "Date": "date",
            "TotalReturnsIndex": "tri",
            "NTR_Value": "ntr",
        }
    )
    if not {"date", "index_name", "tri"}.issubset(x.columns):
        raise ValueError("Unexpected TRI schema")
    x["date"] = pd.to_datetime(x.date, format="%d %b %Y")
    x["tri"] = pd.to_numeric(x.tri, errors="raise")
    if "ntr" in x.columns:
        x["ntr"] = pd.to_numeric(x.ntr, errors="coerce")
    if not x.index_name.eq("Nifty 50").all() and not x.index_name.str.upper().eq("NIFTY 50").all():
        raise ValueError("Unexpected TRI index identity")
    return x[["date", "index_name", "tri", "ntr"]]


def ensure_tri(path: Path, start, end, required_dates=None):
    start, end = pd.Timestamp(start), pd.Timestamp(end)
    try:
        old = (
            pd.read_parquet(path)
            if path.exists()
            else pd.DataFrame(columns=["date", "index_name", "tri", "ntr"])
        )
        if not old.empty and (
            not {"date", "index_name", "tri"}.issubset(old.columns)
            or old.date.isna().any()
            or old.date.duplicated().any()
            or old.tri.isna().any()
            or old.tri.le(0).any()
        ):
            raise ValueError("Invalid TRI cache")
    except (OSError, ValueError, pa.ArrowInvalid) as exc:
        logger.warning("Rebuilding unusable TRI cache %s: %s", path, exc)
        old = pd.DataFrame(columns=["date", "index_name", "tri", "ntr"])
    old = old.sort_values("date")
    spans = []
    if old.empty:
        spans = [(start, end)]
    else:
        if old.date.min() > start:
            spans.append((start, old.date.min() - pd.Timedelta(days=1)))
        if old.date.max() < end:
            spans.append((old.date.max() + pd.Timedelta(days=1), end))
        if required_dates is not None:
            expected = pd.DatetimeIndex(required_dates).normalize()
            interior = expected[
                (expected >= old.date.min()) & (expected <= old.date.max())
            ].difference(pd.DatetimeIndex(old.date).normalize())
            spans.extend((date, date) for date in interior)
    if not spans:
        return old
    pieces = [old]
    with session() as client:
        for first, last in spans:
            current = first
            while current <= last:
                chunk_end = min(current + pd.Timedelta(days=364), last)
                pieces.append(get_tri_chunk(client, current, chunk_end))
                current = chunk_end + pd.Timedelta(days=1)
    x = (
        pd.concat(pieces, ignore_index=True)
        .drop_duplicates("date", keep="last")
        .sort_values("date")
    )
    if (
        x.date.min() > start
        or x.date.max() < end
        or x.date.duplicated().any()
        or x.tri.isna().any()
        or (x.tri <= 0).any()
    ):
        raise ValueError("TRI extension failed validation")
    if required_dates is not None and len(
        pd.DatetimeIndex(required_dates).difference(pd.DatetimeIndex(x.date))
    ):
        raise ValueError("TRI recovery left required interior sessions missing")
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".building.parquet")
    x.to_parquet(temp, index=False)
    temp.replace(path)
    return x


def ensure_vix(path: Path, start, end, required_dates=None):
    start, end = pd.Timestamp(start), pd.Timestamp(end)
    try:
        old = (
            pd.read_parquet(path)
            if path.exists()
            else pd.DataFrame(columns=["date", "open", "high", "low", "close"])
        )
        if not old.empty and (
            not {"date", "close"}.issubset(old.columns)
            or old.date.isna().any()
            or old.date.duplicated().any()
            or old.close.isna().any()
            or old.close.le(0).any()
        ):
            raise ValueError("Invalid VIX cache")
    except (OSError, ValueError, pa.ArrowInvalid) as exc:
        logger.warning("Rebuilding unusable VIX cache %s: %s", path, exc)
        old = pd.DataFrame(columns=["date", "open", "high", "low", "close"])
    expected = pd.DatetimeIndex(required_dates).normalize() if required_dates is not None else None
    if expected is not None:
        expected = expected[(expected >= start) & (expected <= end)]
        missing = expected.difference(pd.DatetimeIndex(old.date).normalize())
        if old.empty:
            spans = [(start, end)]
        else:
            spans = [(date, date) for date in missing]
    else:
        if not old.empty and old.date.min() <= start and old.date.max() >= end:
            return old
        first = start if old.empty else old.date.max() + pd.Timedelta(days=1)
        spans = [(first, end)] if first <= end else []
    if not spans:
        return old
    import yfinance as yf

    pieces = [old]
    for first, last in spans:
        new = yf.download(
            "^INDIAVIX",
            start=str(first.date()),
            end=str((last + pd.Timedelta(days=1)).date()),
            auto_adjust=False,
            progress=False,
        )
        if isinstance(new.columns, pd.MultiIndex):
            new.columns = new.columns.get_level_values(0)
        new = new.reset_index().rename(
            columns={"Date": "date", "Open": "open", "High": "high", "Low": "low", "Close": "close"}
        )
        if not {"date", "close"}.issubset(new.columns) or new.empty:
            raise ValueError(f"No India VIX observations returned for {first.date()}")
        pieces.append(new[["date", "open", "high", "low", "close"]])
    x = (
        pd.concat(pieces, ignore_index=True)
        .drop_duplicates("date", keep="last")
        .sort_values("date")
    )
    if x.date.max() < end or x.close.isna().any() or (x.close <= 0).any():
        raise ValueError("India VIX extension failed validation")
    if expected is not None and len(expected.difference(pd.DatetimeIndex(x.date))):
        raise ValueError("India VIX recovery left required interior sessions missing")
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".building.parquet")
    x.to_parquet(temp, index=False)
    temp.replace(path)
    return x
