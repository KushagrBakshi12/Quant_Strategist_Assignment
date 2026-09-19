"""Canonical engine alias, resolving to the V4 production path.

Import from here rather than a versioned module name, so callers do not have
to track which version is current:

    from brindco_wheel.baseline import run_baseline

The frozen V3 engine stays available as `brindco_wheel.baseline_v3` for
regression provenance. Its run_baseline is NOT signature-compatible — V4
requires a 5th positional `rights_market` argument — so the two are
deliberately not interchangeable.
"""

from .baseline_v4 import reconstruct_portfolio_positions, run_baseline

__all__ = ["run_baseline", "reconstruct_portfolio_positions"]
