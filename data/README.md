# Data included with the submission

The repository contains the compact set of research and processed artifacts required to reproduce `FINAL_BASELINE_V1` without bundling the full NSE derivatives history.

## Normal reviewer workflow

The canonical command is:

    python3 -m src.brindco_wheel.final_runner

This workflow uses the submitted processed data directly and performs no raw NSE download.

The approximately 75.6 million-row full historical F&O parquet is intentionally excluded from the compact package.

Instead, option valuation for the frozen strategy uses:

    processed/options/contract_marks.parquet

This contains 69,832 historical mark observations covering 1,237 option contracts required by the frozen baseline and submitted 20Δ/25Δ/30Δ delta sensitivities.

The final point-in-time option chain is included for canonical execution. The dynamic candidate chain is retained for research provenance and validation.

## Research inputs

Curated/frozen research inputs include:

- required exchange-session calendars;
- dated dividend evidence;
- corporate-action evidence;
- the BHARTIARTL rights adjustment;
- the frozen annual-universe reference;
- historical lot-size regimes.

## Reconstruction-only data

The following large artifacts are intentionally not bundled:

- full `fo_bhavcopy_2020_2026.parquet`;
- replaceable daily NSE CASH raw caches;
- replaceable daily NSE F&O raw caches;
- bulky contract-metadata working caches.

`rebuild_data.py` contains the historical validation/reconstruction pipeline.

Tests that require the omitted full/raw history are marked `reconstruction`.

The compact reviewer test suite is:

    pytest -q -m "not reconstruction"

See `SUBMISSION_DATA_MANIFEST.csv` for the artifact-by-artifact submission boundary.
