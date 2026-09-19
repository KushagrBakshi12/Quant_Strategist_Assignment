"""Systematic Wheel strategy on NSE single-stock derivatives (FINAL_BASELINE_V1).

Entry points:
    python3 -m src.brindco_wheel.final_runner        frozen baseline
    python3 -m src.brindco_wheel.sensitivity_runner  delta/slippage sweep

The strategy engine is `baseline` (an alias for the V4 production path).
`baseline_v3` is the frozen predecessor, kept as a provenance anchor.
"""

__version__ = "1.0.0"
