"""Cache-first NSE daily bhavcopy acquisition and canonical normalization.

URL conventions come from notebooks/02_data_cleaning.ipynb (cash) and
notebooks/02_data_cleaning_v2.ipynb (F&O).
"""

import logging
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from tqdm import tqdm
from urllib3.util.retry import Retry

logger = logging.getLogger(__name__)

TRANSITION = pd.Timestamp("2024-07-08")
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/124.0.0.0 Safari/537.36",
    "Accept": "*/*",
    "Referer": "https://www.nseindia.com/",
}
CASH_COLUMNS = [
    "trade_date",
    "symbol",
    "series",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "turnover",
]
FO_COLUMNS = [
    "trade_date",
    "instrument",
    "symbol",
    "expiry",
    "strike",
    "option_type",
    "open",
    "high",
    "low",
    "close",
    "settlement_price",
    "contracts",
    "turnover_lakh",
    "open_interest",
    "change_in_oi",
]


def cash_url(date):
    d = pd.Timestamp(date)
    if d < TRANSITION:
        name = f"sec_bhavdata_full_{d:%d%m%Y}.csv"
        return f"https://archives.nseindia.com/products/content/{name}", name, "legacy"
    name = f"BhavCopy_NSE_CM_0_0_0_{d:%Y%m%d}_F_0000.csv.zip"
    return f"https://archives.nseindia.com/content/cm/{name}", name, "udiff"


def fo_url(date):
    d = pd.Timestamp(date)
    if d < TRANSITION:
        name = f"fo{d.strftime('%d%b%Y').upper()}bhav.csv.zip"
        return (
            f"https://archives.nseindia.com/content/historical/DERIVATIVES/{d.year}/{d.strftime('%b').upper()}/{name}",
            name,
            "legacy",
        )
    name = f"BhavCopy_NSE_FO_0_0_0_{d:%Y%m%d}_F_0000.csv.zip"
    return f"https://nsearchives.nseindia.com/content/fo/{name}", name, "udiff"


def flat_cash_url(date):
    """NSE ZIP route used by the original flat CASH raw cache."""
    d = pd.Timestamp(date)
    if d < TRANSITION:
        name = f"cm{d.strftime('%d%b%Y').upper()}bhav.csv.zip"
        return (
            f"https://archives.nseindia.com/content/historical/EQUITIES/{d.year}/{d.strftime('%b').upper()}/{name}",
            "legacy",
        )
    name = f"BhavCopy_NSE_CM_0_0_0_{d:%Y%m%d}_F_0000.csv.zip"
    return f"https://nsearchives.nseindia.com/content/cm/{name}", "udiff"


def validate_flat_fo(payload, date):
    """The flat F&O cache contains the same NSE ZIP payload as the dated source."""
    if not payload.startswith(b"PK"):
        raise ValueError("Flat F&O payload must be ZIP")
    return normalize_fo(read_payload(payload, "fo"), date)


def validate_flat_cash(payload, date):
    """Validate a flat raw ZIP, including its internal trading date."""
    return normalize_flat_cash(payload, date)


def normalize_flat_cash(payload, date):
    """Normalize the original ZIP source used by the frozen CASH table."""
    d = pd.Timestamp(date).normalize()
    if not payload.startswith(b"PK"):
        raise ValueError("Flat CASH payload must be ZIP")
    raw = read_payload(payload, "cash")
    if d >= TRANSITION:
        return normalize_cash(raw, d)
    raw.columns = raw.columns.str.strip()
    required = {
        "TIMESTAMP",
        "SYMBOL",
        "SERIES",
        "OPEN",
        "HIGH",
        "LOW",
        "CLOSE",
        "TOTTRDQTY",
        "TOTTRDVAL",
    }
    if not required.issubset(raw.columns):
        raise ValueError("Missing legacy ZIP cash columns")
    dates = pd.to_datetime(raw.TIMESTAMP, format="%d-%b-%Y", errors="coerce")
    if raw.empty or dates.isna().any() or len(dates.unique()) != 1 or dates.iloc[0] != d:
        raise ValueError("Flat CASH internal trade date mismatch/empty")
    if (
        pd.to_numeric(raw.CLOSE, errors="coerce").isna().any()
        or (pd.to_numeric(raw.CLOSE, errors="coerce") <= 0).any()
    ):
        raise ValueError("Invalid flat CASH closes")
    if raw.duplicated(["SYMBOL", "SERIES"]).any():
        raise ValueError("Duplicate flat CASH keys")
    normalized = raw.rename(
        columns={
            "TIMESTAMP": "trade_date",
            "SYMBOL": "symbol",
            "SERIES": "series",
            "OPEN": "open",
            "HIGH": "high",
            "LOW": "low",
            "CLOSE": "close",
            "TOTTRDQTY": "volume",
            "TOTTRDVAL": "turnover",
        }
    )[CASH_COLUMNS].copy()
    normalized["trade_date"] = dates
    for col in ["symbol", "series"]:
        normalized[col] = normalized[col].astype(str).str.strip().str.upper()
    for col in ["open", "high", "low", "close", "volume", "turnover"]:
        normalized[col] = pd.to_numeric(normalized[col], errors="coerce")
    return normalized


def acquire_flat_cash_dates(dates, root: Path, manifest: Path, download: bool = True):
    """Check the original ZIP cache against an independent required-date calendar."""
    rows = []
    missing = []
    for date in sorted(pd.DatetimeIndex(dates).normalize().unique()):
        path = root / f"cash_{date:%Y%m%d}.zip"
        url, fmt = flat_cash_url(date)
        if path.exists():
            try:
                validate_flat_cash(path.read_bytes(), date)
                rows.append(
                    dict(
                        date=date,
                        status="exists",
                        file=str(path),
                        source_format=fmt,
                        validation="valid",
                    )
                )
                continue
            except Exception as exc:
                logger.warning("Invalid flat CASH %s: %s", date.date(), exc)
        logger.info("  detected missing required CASH trading date: %s", date.date())
        missing.append((date, url, path, fmt))
    logger.info("flat CASH raw files: %s valid, %s missing/invalid", len(rows), len(missing))
    if missing and not download:
        raise FileNotFoundError(
            f"CASH: {len(missing)} required flat ZIP dates missing; first {missing[0][0].date()}"
        )
    if missing:
        logger.info("  downloading %s missing CASH file(s)...", len(missing))
        with session() as client:
            for date, url, path, fmt in missing:
                try:
                    response = client.get(url, timeout=30)
                    response.raise_for_status()
                    validate_flat_cash(response.content, date)
                    path.parent.mkdir(parents=True, exist_ok=True)
                    temp = path.with_suffix(".zip.tmp")
                    temp.write_bytes(response.content)
                    temp.replace(path)
                    rows.append(
                        dict(
                            date=date,
                            status="downloaded",
                            file=str(path),
                            source_format=fmt,
                            validation="valid",
                        )
                    )
                    logger.info("  %s downloaded and validated", date.date())
                except Exception as exc:
                    rows.append(
                        dict(
                            date=date,
                            status="failed",
                            file="",
                            source_format=fmt,
                            validation=str(exc),
                        )
                    )
    result = pd.DataFrame(rows).sort_values("date")
    manifest.parent.mkdir(parents=True, exist_ok=True)
    result.to_csv(manifest, index=False)
    if result.status.eq("failed").any():
        raise RuntimeError(
            f"Flat CASH acquisition failed on {result.status.eq('failed').sum()} trading dates; see {manifest}"
        )
    return result


def acquire_flat_fo_dates(dates, root: Path, manifest: Path, download: bool = True):
    """Validate and recover every required flat F&O ZIP by trading date."""
    rows = []
    missing = []
    for date in sorted(pd.DatetimeIndex(dates).normalize().unique()):
        path = root / f"fo_{date:%Y%m%d}.zip"
        url, _, fmt = fo_url(date)
        if path.exists():
            try:
                validate_flat_fo(path.read_bytes(), date)
                rows.append(
                    dict(
                        date=date,
                        status="exists",
                        file=str(path),
                        source_format=fmt,
                        validation="valid",
                    )
                )
                continue
            except Exception as exc:
                logger.warning("Invalid flat F&O %s: %s", date.date(), exc)
        logger.info("  detected missing required F&O trading date: %s", date.date())
        missing.append((date, url, path, fmt))
    logger.info("flat F&O raw files: %s valid, %s missing/invalid", len(rows), len(missing))
    if missing and not download:
        raise FileNotFoundError(
            f"F&O: {len(missing)} required flat ZIP dates missing; first {missing[0][0].date()}"
        )
    if missing:
        logger.info("  downloading %s missing F&O file(s)...", len(missing))
        with session() as client:
            for date, url, path, fmt in missing:
                try:
                    response = client.get(url, timeout=30)
                    response.raise_for_status()
                    validate_flat_fo(response.content, date)
                    path.parent.mkdir(parents=True, exist_ok=True)
                    temp = path.with_suffix(".zip.tmp")
                    temp.write_bytes(response.content)
                    temp.replace(path)
                    rows.append(
                        dict(
                            date=date,
                            status="downloaded",
                            file=str(path),
                            source_format=fmt,
                            validation="valid",
                        )
                    )
                    logger.info("  %s downloaded and validated", date.date())
                except Exception as exc:
                    rows.append(
                        dict(
                            date=date,
                            status="failed",
                            file="",
                            source_format=fmt,
                            validation=str(exc),
                        )
                    )
    result = pd.DataFrame(rows).sort_values("date")
    manifest.parent.mkdir(parents=True, exist_ok=True)
    result.to_csv(manifest, index=False)
    if result.status.eq("failed").any():
        raise RuntimeError(
            f"Flat F&O acquisition failed on {result.status.eq('failed').sum()} trading dates; see {manifest}"
        )
    return result


def session():
    s = requests.Session()
    s.headers.update(HEADERS)
    retry = Retry(
        total=3,
        backoff_factor=1,
        status_forcelist=[429, 500, 502, 503, 504],
        allowed_methods=["GET", "POST"],
    )
    s.mount("https://", HTTPAdapter(max_retries=retry))
    return s


def read_payload(path_or_bytes, kind):
    data = path_or_bytes.read_bytes() if isinstance(path_or_bytes, Path) else path_or_bytes
    if data.lstrip().lower().startswith((b"<html", b"<!doctype html")):
        raise ValueError("HTML response is not a bhavcopy")
    if data.startswith(b"PK"):
        with ZipFile(BytesIO(data)) as z:
            names = z.namelist()
            if "[Content_Types].xml" in names and any(x.startswith("xl/") for x in names):
                if kind != "cash":
                    raise ValueError("Unexpected XLSX F&O payload")
                return pd.read_excel(BytesIO(data))
            csv = [n for n in names if n.lower().endswith(".csv")]
            if len(csv) != 1:
                raise ValueError("Expected one CSV in ZIP")
            with z.open(csv[0]) as f:
                return pd.read_csv(f, low_memory=False)
    if kind == "fo":
        raise ValueError("F&O payload must be ZIP")
    return pd.read_csv(BytesIO(data), low_memory=False)


def normalize_cash(raw, date):
    d = pd.Timestamp(date)
    x = raw.copy()
    x.columns = x.columns.str.strip()
    if d < TRANSITION:
        x = x.rename(
            columns={
                "DATE1": "trade_date",
                "SYMBOL": "symbol",
                "SERIES": "series",
                "OPEN_PRICE": "open",
                "HIGH_PRICE": "high",
                "LOW_PRICE": "low",
                "CLOSE_PRICE": "close",
                "TTL_TRD_QNTY": "volume",
                "TURNOVER_LACS": "turnover",
            }
        )
        x["turnover"] = pd.to_numeric(x["turnover"], errors="coerce") * 100_000
        x["trade_date"] = pd.to_datetime(
            x["trade_date"].astype(str).str.strip(), format="%d-%b-%Y", errors="coerce"
        )
    else:
        x = x.rename(
            columns={
                "TradDt": "trade_date",
                "TckrSymb": "symbol",
                "SctySrs": "series",
                "OpnPric": "open",
                "HghPric": "high",
                "LwPric": "low",
                "ClsPric": "close",
                "TtlTradgVol": "volume",
                "TtlTrfVal": "turnover",
            }
        )
        x["trade_date"] = pd.to_datetime(x["trade_date"], format="%Y-%m-%d", errors="coerce")
    if set(CASH_COLUMNS) - set(x.columns):
        raise ValueError("Missing cash columns")
    x = x[CASH_COLUMNS].copy()
    for col in ["symbol", "series"]:
        x[col] = x[col].astype(str).str.strip().str.upper()
    for col in ["open", "high", "low", "close", "volume", "turnover"]:
        x[col] = pd.to_numeric(x[col], errors="coerce")
    if (
        x.empty
        or x.trade_date.isna().any()
        or len(x.trade_date.unique()) != 1
        or x.trade_date.iloc[0] != d
    ):
        raise ValueError("Cash internal trade date mismatch/empty")
    if x.close.isna().any() or (x.close <= 0).any():
        raise ValueError("Invalid cash closes")
    if x.duplicated(["trade_date", "symbol", "series"]).any():
        raise ValueError("Duplicate cash keys")
    return x


def normalize_fo(raw, date):
    d = pd.Timestamp(date)
    x = raw.copy()
    x.columns = x.columns.str.strip()
    if d < TRANSITION:
        x = x.rename(
            columns={
                "TIMESTAMP": "trade_date",
                "INSTRUMENT": "instrument",
                "SYMBOL": "symbol",
                "EXPIRY_DT": "expiry",
                "STRIKE_PR": "strike",
                "OPTION_TYP": "option_type",
                "OPEN": "open",
                "HIGH": "high",
                "LOW": "low",
                "CLOSE": "close",
                "SETTLE_PR": "settlement_price",
                "CONTRACTS": "contracts",
                "VAL_INLAKH": "turnover_lakh",
                "OPEN_INT": "open_interest",
                "CHG_IN_OI": "change_in_oi",
            }
        )
        x["trade_date"] = pd.to_datetime(x.trade_date, format="%d-%b-%Y", errors="coerce")
        x["expiry"] = pd.to_datetime(x.expiry, format="%d-%b-%Y", errors="coerce")
    else:
        x["instrument"] = x["FinInstrmTp"].map(
            {"IDO": "OPTIDX", "IDF": "FUTIDX", "STO": "OPTSTK", "STF": "FUTSTK"}
        )
        x = x.rename(
            columns={
                "TradDt": "trade_date",
                "TckrSymb": "symbol",
                "XpryDt": "expiry",
                "StrkPric": "strike",
                "OptnTp": "option_type",
                "OpnPric": "open",
                "HghPric": "high",
                "LwPric": "low",
                "ClsPric": "close",
                "SttlmPric": "settlement_price",
                "TtlTradgVol": "contracts",
                "TtlTrfVal": "turnover_lakh",
                "OpnIntrst": "open_interest",
                "ChngInOpnIntrst": "change_in_oi",
            }
        )
        x["turnover_lakh"] = pd.to_numeric(x["turnover_lakh"], errors="coerce") / 100_000
        x["trade_date"] = pd.to_datetime(x.trade_date, format="%Y-%m-%d", errors="coerce")
        x["expiry"] = pd.to_datetime(x.expiry, format="%Y-%m-%d", errors="coerce")
    if set(FO_COLUMNS) - set(x.columns):
        raise ValueError("Missing F&O columns")
    x = x[FO_COLUMNS].copy()
    for col in ["instrument", "symbol", "option_type"]:
        x[col] = x[col].astype(str).str.strip().str.upper()
    for col in [
        "strike",
        "open",
        "high",
        "low",
        "close",
        "settlement_price",
        "contracts",
        "turnover_lakh",
        "open_interest",
        "change_in_oi",
    ]:
        x[col] = pd.to_numeric(x[col], errors="coerce")
    if (
        x.empty
        or x.trade_date.isna().any()
        or len(x.trade_date.unique()) != 1
        or x.trade_date.iloc[0] != d
    ):
        raise ValueError("F&O internal trade date mismatch/empty")
    if x.instrument.isna().all() or (x.expiry < x.trade_date).any():
        raise ValueError("Invalid F&O instruments or expiry")
    opts = x.instrument.isin(["OPTSTK", "OPTIDX"])
    if (~x.loc[opts, "option_type"].isin(["CE", "PE"])).any() or (x.loc[opts, "strike"] <= 0).any():
        raise ValueError("Invalid F&O option type or strike")
    return x


def acquire_dates(kind, dates, root: Path, manifest: Path, download: bool = True):
    """Validate cached trading-day files; request only missing or invalid dates."""
    builder = cash_url if kind == "cash" else fo_url
    normalize = normalize_cash if kind == "cash" else normalize_fo
    rows = []
    missing = []
    for date in sorted(pd.DatetimeIndex(dates).normalize().unique()):
        url, name, fmt = builder(date)
        path = root / kind / str(date.year) / name
        if path.exists():
            try:
                normalize(read_payload(path, kind), date)
                rows.append(
                    dict(
                        date=date,
                        status="exists",
                        file=str(path.relative_to(root.parent)),
                        source_format=fmt,
                        validation="valid",
                    )
                )
                continue
            except Exception as exc:
                logger.warning("Invalid cached %s %s: %s", kind, date.date(), exc)
        missing.append((date, url, path, fmt))
    logger.info("%s raw files: %s valid, %s missing/invalid", kind, len(rows), len(missing))
    if missing and not download:
        raise FileNotFoundError(
            f"{kind}: {len(missing)} required dates missing; first {missing[0][0].date()}"
        )
    if missing:
        with session() as client:
            for date, url, path, fmt in tqdm(missing, desc=f"{kind} bhavcopies", unit="date"):
                try:
                    resp = client.get(url, timeout=30)
                    resp.raise_for_status()
                    normalize(read_payload(resp.content, kind), date)
                    path.parent.mkdir(parents=True, exist_ok=True)
                    temp = path.with_suffix(path.suffix + ".tmp")
                    temp.write_bytes(resp.content)
                    temp.replace(path)
                    rows.append(
                        dict(
                            date=date,
                            status="downloaded",
                            file=str(path.relative_to(root.parent)),
                            source_format=fmt,
                            validation="valid",
                        )
                    )
                except Exception as exc:
                    rows.append(
                        dict(
                            date=date,
                            status="failed",
                            file="",
                            source_format=fmt,
                            validation=str(exc),
                        )
                    )
    result = pd.DataFrame(rows).sort_values("date")
    manifest.parent.mkdir(parents=True, exist_ok=True)
    result.to_csv(manifest, index=False)
    if result.status.eq("failed").any():
        raise RuntimeError(
            f"{kind} acquisition failed on {result.status.eq('failed').sum()} trading dates; see {manifest}"
        )
    return result
