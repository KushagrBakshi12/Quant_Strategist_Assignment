"""Stream canonical daily tables from validated cached NSE payloads.

A replacement is written to a temporary parquet file and promoted only after
its schema, dates, and row count validate.
"""

import logging
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
from tqdm import tqdm

from .acquisition import (
    CASH_COLUMNS,
    FO_COLUMNS,
    TRANSITION,
    cash_url,
    fo_url,
    normalize_cash,
    normalize_flat_cash,
    normalize_fo,
    read_payload,
)

logger = logging.getLogger(__name__)


def rebuild_daily(
    kind: str, dates, raw_root: Path, output: Path, start, end, expected_rows: int | None = None
):
    if kind not in {"cash", "fo"}:
        raise ValueError(kind)
    builder = cash_url if kind == "cash" else fo_url
    normalizer = normalize_cash if kind == "cash" else normalize_fo
    columns = CASH_COLUMNS if kind == "cash" else FO_COLUMNS
    output.parent.mkdir(parents=True, exist_ok=True)
    temp = output.with_suffix(".building.parquet")
    writer = None
    schema = None
    rows = 0
    try:
        for date in tqdm(
            sorted(pd.DatetimeIndex(dates).unique()), desc=f"Building {kind}", unit="date"
        ):
            if kind == "cash":
                path = raw_root / "cash" / f"cash_{date:%Y%m%d}.zip"
            elif date < TRANSITION:
                path = raw_root / "fo" / f"fo_{date:%Y%m%d}.zip"
            else:
                name = builder(date)[1]
                path = raw_root / kind / str(date.year) / name
            if not path.exists():
                raise FileNotFoundError(path)
            x = (
                normalize_flat_cash(path.read_bytes(), date)
                if kind == "cash"
                else normalizer(read_payload(path, kind), date)
            )[columns]
            if kind == "fo":
                # The submitted canonical table stores these counts as float64;
                # fix the streaming schema before the first daily batch.
                x[["contracts", "open_interest", "change_in_oi"]] = x[
                    ["contracts", "open_interest", "change_in_oi"]
                ].astype("float64")
            table = pa.Table.from_pandas(x, preserve_index=False)
            if writer is None:
                schema = table.schema
                writer = pq.ParquetWriter(temp, schema, compression="zstd")
            elif table.schema != schema:
                table = table.cast(schema, safe=False)
            writer.write_table(table)
            rows += len(x)
        if writer is None:
            raise ValueError("No raw sessions")
        writer.close()
        writer = None
        q = pq.ParquetFile(temp)
        if q.metadata.num_rows != rows or not set(columns).issubset(q.schema.names):
            raise AssertionError("Rebuilt table failed schema/row validation")
        if expected_rows is not None and rows != expected_rows:
            raise AssertionError(
                f"Rebuilt {kind} has {rows:,} rows versus the validated research artifact's "
                f"{expected_rows:,}. The cached raw source differs; canonical was not replaced."
            )
        coverage = pd.read_parquet(temp, columns=["trade_date"]).trade_date
        if coverage.min() > pd.Timestamp(start) or coverage.max() < pd.Timestamp(end):
            raise AssertionError("Rebuilt table lacks requested dates")
        temp.replace(output)
        logger.info("Rebuilt %s: %s rows", kind, rows)
    finally:
        if writer is not None:
            writer.close()
        if temp.exists():
            temp.unlink()
    return output
