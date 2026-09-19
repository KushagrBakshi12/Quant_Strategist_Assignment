"""Repo-root pytest configuration.

Makes the project importable on a fresh clone without an install step, so a
bare `pytest` works immediately. `pip install -e .` remains the supported
path for normal use.

Both the repo root and `src/` go on the path: the root so `rebuild_data` is
importable, and `src/` so the package resolves as `brindco_wheel`.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"

for entry in (ROOT, SRC):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))
