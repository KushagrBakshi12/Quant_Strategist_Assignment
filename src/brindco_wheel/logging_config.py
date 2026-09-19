"""Logging setup for the command-line entry points.

Library modules only ever call `logging.getLogger(__name__)`; configuration
belongs to whoever runs the program. Before this existed nothing configured
logging at all, so every logging.info() in the acquisition path was discarded
at the default WARNING level while print() output always showed — progress
reporting was effectively inverted.

Set BRINDCO_LOG_LEVEL to override the level chosen by -v/-vv.
"""

from __future__ import annotations

import logging
import os
import sys

FORMAT = "%(asctime)s %(levelname)-7s %(name)s: %(message)s"
DATEFMT = "%H:%M:%S"


def configure(verbosity: int = 0, *, stream=sys.stderr) -> None:
    """Configure root logging. Call once, from a CLI entry point only."""
    level = logging.DEBUG if verbosity >= 1 else logging.INFO

    override = os.environ.get("BRINDCO_LOG_LEVEL")
    if override:
        level = getattr(logging, override.upper(), level)

    logging.basicConfig(
        level=level,
        format=FORMAT,
        datefmt=DATEFMT,
        stream=stream,
        force=True,
    )

    # Third-party loggers are chatty at DEBUG and say nothing useful here.
    for noisy in ("matplotlib", "urllib3", "yfinance", "peewee"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
