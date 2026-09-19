#!/usr/bin/env python3
"""Validate freeze_manifest.json against the artifacts on disk.

The manifest is the submission's audit record. Before this script existed
nothing checked it: the reproduction test reads hash *values* out of the JSON
but never confirms the referenced files exist, so the manifest was free to rot
while the suite stayed green. It had, in three separate ways.

Exit 0 means every gating key resolves to a file whose SHA256 matches.

    python3 tools/verify_manifest.py
    python3 tools/verify_manifest.py --regenerate-source-hashes

Sections are separated by lifetime, because conflating them is what caused the
rot. Output and input hashes are the frozen contract and must never drift.
Engine source hashes are provenance only: reformatting changes them without
changing a single number, so they are advisory and regenerated on demand.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "outputs/audits/final_baseline/freeze_manifest.json"

GATING_SECTIONS = ("frozen_outputs_sha256", "frozen_inputs_sha256")
ADVISORY_SECTION = "engine_source_sha256"


def sha256(path: Path) -> str:
    """Streamed SHA256, so a 90 MB parquet does not land in memory."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def check_section(manifest: dict, section: str) -> tuple[list[str], list[str]]:
    """Return (ok_messages, failure_messages) for one manifest section."""
    ok: list[str] = []
    failures: list[str] = []
    for key, expected in manifest.get(section, {}).items():
        if key.startswith("_"):
            continue
        path = ROOT / key
        if not path.is_file():
            failures.append(f"MISSING  [{section}] {key}")
        elif (actual := sha256(path)) != expected:
            failures.append(
                f"MISMATCH [{section}] {key}\n    expected {expected}\n    actual   {actual}"
            )
        else:
            ok.append(f"MATCH    [{section}] {key}")
    return ok, failures


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--regenerate-source-hashes",
        action="store_true",
        help="rewrite advisory engine source hashes after an intentional code change",
    )
    args = parser.parse_args()

    manifest = json.loads(MANIFEST.read_text())
    failures: list[str] = []

    for section in GATING_SECTIONS:
        ok, bad = check_section(manifest, section)
        for line in ok:
            print(line)
        failures.extend(bad)

    source = manifest.get(ADVISORY_SECTION, {})
    changed = False
    for key, expected in source.items():
        if key.startswith("_"):
            continue
        path = ROOT / key
        if not path.is_file():
            failures.append(f"MISSING  [{ADVISORY_SECTION}] {key}")
        elif (actual := sha256(path)) != expected:
            if args.regenerate_source_hashes:
                source[key] = actual
                changed = True
                print(f"UPDATED  [{ADVISORY_SECTION}] {key}")
            else:
                print(
                    f"DRIFT    [{ADVISORY_SECTION}] {key} (advisory; "
                    "rerun with --regenerate-source-hashes)"
                )
        else:
            print(f"MATCH    [{ADVISORY_SECTION}] {key}")

    if changed:
        MANIFEST.write_text(json.dumps(manifest, indent=2) + "\n")
        print(f"\nrewrote {MANIFEST.relative_to(ROOT)}")

    if failures:
        print()
        for failure in failures:
            print(failure, file=sys.stderr)
        print(f"\n{len(failures)} gating failure(s)", file=sys.stderr)
        return 1

    print("\nfreeze manifest is self-consistent")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
