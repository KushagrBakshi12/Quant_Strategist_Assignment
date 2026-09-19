"""Clear validation for small, submitted FINAL_BASELINE_V1 research inputs."""

import logging
from hashlib import sha256
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

logger = logging.getLogger(__name__)

FINAL_PIT_CHAIN_SHA256 = "24410a6eabd051f3b9035ef75b08b18799a14ff3b2c5809a2b10b13730c310fc"
FINAL_PIT_CHAIN_SEMANTIC_SHA256 = "7bf9cd37e0f66603907ed053e4289b60f4257287cd18eddbbde6355ab24fb4ea"
FINAL_PIT_CHAIN_ROWS = 257763
FINAL_PIT_CHAIN_COLUMNS = [
    "trade_date",
    "symbol",
    "backtest_year",
    "is_universe_member",
    "spot",
    "spot_adjusted",
    "expiry",
    "dte",
    "option_type",
    "strike",
    "moneyness",
    "open",
    "high",
    "low",
    "close",
    "settlement_price",
    "contracts",
    "turnover_lakh",
    "open_interest",
    "change_in_oi",
    "lot_size",
    "pv_dividends",
    "n_dividends",
    "time_to_expiry",
    "iv",
    "delta",
    "abs_delta",
    "lot_source",
    "lot_confidence",
    "lot_confidence_score",
]


def final_chain_matches_frozen(path: Path):
    path = Path(path)
    if not path.is_file():
        return False
    if sha256(path.read_bytes()).hexdigest() == FINAL_PIT_CHAIN_SHA256:
        return True
    try:
        frame = pd.read_parquet(path)
        if len(frame) != FINAL_PIT_CHAIN_ROWS or list(frame.columns) != FINAL_PIT_CHAIN_COLUMNS:
            return False
        float_cols = list(frame.select_dtypes(include=["float"]).columns)
        frame = frame.copy()
        frame[float_cols] = frame[float_cols].round(6)
        row_hashes = pd.util.hash_pandas_object(frame, index=False).to_numpy(dtype="uint64")
        return sha256(row_hashes.tobytes()).hexdigest() == FINAL_PIT_CHAIN_SEMANTIC_SHA256
    except (OSError, ValueError, pa.ArrowInvalid) as exc:
        # An unreadable chain is not a fingerprint mismatch. Say which it was,
        # or a corrupt file looks exactly like a legitimately different one.
        logger.warning("Could not read chain for semantic fingerprint: %s: %s", path, exc)
        return False


def require_research_input(path: Path, columns, format: str):
    path = Path(path)
    if not path.is_file():
        raise RuntimeError(
            f"Missing required research input: {path}\n"
            "This file is a submitted input required to reproduce FINAL_BASELINE_V1."
        )
    try:
        if format == "csv":
            sample = pd.read_csv(path, nrows=1)
            names = set(sample.columns)
            valid = not sample.empty
        elif format == "parquet":
            source = pq.ParquetFile(path)
            names = set(source.schema.names)
            valid = source.metadata.num_rows > 0
        else:
            raise ValueError(format)
    except Exception as exc:
        raise RuntimeError(f"Invalid required research input: {path}: {exc}") from exc
    missing = set(columns) - names
    if missing or not valid:
        raise RuntimeError(
            f"Invalid required research input: {path}; "
            f"missing columns={sorted(missing)}, nonempty={valid}"
        )
    return path


def load_required_calendar(path: Path, start, end):
    require_research_input(path, ["date"], "csv")
    dates = pd.to_datetime(pd.read_csv(path).date, errors="coerce")
    if dates.isna().any() or dates.duplicated().any() or not dates.is_monotonic_increasing:
        raise RuntimeError(f"Invalid required research input: {path}; session dates are invalid")
    if pd.Timestamp(start) < dates.min() or pd.Timestamp(end) > dates.max():
        raise RuntimeError(
            f"Required-session calendar does not cover {start} through {end}: {path}"
        )
    return pd.DataFrame({"date": dates})


def require_final_inputs(data: Path):
    require_research_input(
        data / "processed/lot_sizes/lot_size_regimes_2020_2026.parquet",
        [
            "symbol",
            "expiry",
            "effective_from",
            "effective_to",
            "lot_size",
            "source",
            "confidence",
            "confidence_score",
        ],
        "parquet",
    )
    require_research_input(
        data / "metadata/dividend_evidence.csv",
        [
            "symbol",
            "ex_date",
            "selection_date",
            "announcement_date",
            "entitlement_public_date",
            "information_status",
        ],
        "csv",
    )
    require_research_input(
        data / "metadata/corporate_actions/option_rights_adjustments.csv",
        [
            "symbol",
            "action_type",
            "ex_date",
            "right_sale_date",
            "rights_denominator",
            "theoretical_benefit_per_share",
        ],
        "csv",
    )
