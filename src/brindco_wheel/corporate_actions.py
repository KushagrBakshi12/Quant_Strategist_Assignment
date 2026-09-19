"""Reconstruct cached NSE corporate actions from the notebook's raw JSON table."""

import re
from pathlib import Path

import pandas as pd

from .acquisition import session

COLUMNS = [
    "symbol",
    "series",
    "ex_date",
    "record_date",
    "action_type",
    "purpose",
    "face_value",
    "dividend_per_share",
    "split_old",
    "split_new",
    "bonus_old",
    "bonus_new",
]
API = "https://www.nseindia.com/api/corporates-corporateActions"


def fetch_symbol(symbol, client=None):
    if client is None:
        with session() as s:
            return fetch_symbol(symbol, s)
    r = client.get(
        API,
        params={"index": "equities", "symbol": symbol},
        headers={"Referer": "https://www.nseindia.com/companies-listing/corporate-filings-actions"},
        timeout=30,
    )
    r.raise_for_status()
    data = r.json()
    if not isinstance(data, list):
        raise ValueError("Unexpected NSE corporate-action response")
    return pd.DataFrame(data)


def classify(purpose):
    text = str(purpose).upper()
    if "DIVIDEND" in text:
        return "dividend"
    if any(z in text for z in ["FACE VALUE SPLIT", "SUB-DIVISION", "SUB DIVISION"]):
        return "split"
    if "BONUS" in text and not any(z in text for z in ["DEBENTURE", "NCRPS", "NCRP"]):
        return "bonus"
    return "other"


def dividend_amount(purpose):
    for pattern in [
        r"RS\.?\s*[-:]?\s*(\d+(?:\.\d+)?)",
        r"RE\.?\s*[-:]?\s*(\d+(?:\.\d+)?)",
        r"₹\s*[-:]?\s*(\d+(?:\.\d+)?)",
    ]:
        match = re.search(pattern, str(purpose), re.I)
        if match:
            return float(match.group(1))
    return None


def split_ratio(purpose):
    values = re.findall(r"\b(?:Rs|Re)\.?\s*(\d+(?:\.\d+)?)", str(purpose), re.I)
    return (float(values[0]), float(values[1])) if len(values) >= 2 else (None, None)


def bonus_ratio(purpose):
    match = re.search(r"BONUS\s+(\d+(?:\.\d+)?)\s*:\s*(\d+(?:\.\d+)?)", str(purpose), re.I)
    return (float(match.group(1)), float(match.group(2))) if match else (None, None)


def normalize_actions(raw, start="2020-01-01", end="2026-06-30"):
    x = raw.copy()
    x["symbol"] = x.symbol.astype(str).str.strip().str.upper()
    x["series"] = x.series.astype(str).str.strip().str.upper()
    x = x.loc[x.series.eq("EQ")].copy()
    x["ex_date"] = pd.to_datetime(x.exDate, errors="coerce")
    x["record_date"] = pd.to_datetime(x.recDate, errors="coerce", dayfirst=True)
    x = x.loc[x.ex_date.between(start, end)].copy()
    x["purpose"] = x.subject.astype(str).str.strip()
    x["face_value"] = pd.to_numeric(x.faceVal, errors="coerce")
    x["action_type"] = x.purpose.apply(classify)
    x["dividend_per_share"] = [
        dividend_amount(p) if a == "dividend" else None for p, a in zip(x.purpose, x.action_type)
    ]
    x["bonus_new"], x["bonus_old"] = zip(
        *[
            bonus_ratio(p) if a == "bonus" else (None, None)
            for p, a in zip(x.purpose, x.action_type)
        ]
    )
    x["split_old"], x["split_new"] = zip(
        *[
            split_ratio(p) if a == "split" else (None, None)
            for p, a in zip(x.purpose, x.action_type)
        ]
    )
    mask = (
        x.symbol.eq("VEDL")
        & x.ex_date.eq(pd.Timestamp("2022-03-09"))
        & x.action_type.eq("dividend")
    )
    x.loc[mask, "dividend_per_share"] = 13.0
    x = x[COLUMNS].sort_values(["ex_date", "symbol"]).reset_index(drop=True)
    if x.empty or x.ex_date.isna().any():
        raise ValueError("Invalid corporate actions")
    return x


def rebuild_actions(raw_path: Path, output: Path, start, end):
    if not raw_path.exists():
        raise FileNotFoundError(raw_path)
    x = normalize_actions(pd.read_parquet(raw_path), start, end)
    output.parent.mkdir(parents=True, exist_ok=True)
    temp = output.with_suffix(".building.parquet")
    x.to_parquet(temp, index=False)
    if len(pd.read_parquet(temp)) != len(x):
        raise AssertionError("Corporate action output validation failed")
    temp.replace(output)
    return x
