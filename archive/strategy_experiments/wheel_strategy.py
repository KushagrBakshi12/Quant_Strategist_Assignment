"""Run the frozen FINAL_BASELINE_V1 Wheel from submitted processed inputs.

Usage: python3 strategies/wheel_strategy.py
"""
from pathlib import Path
import logging
import sys

ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0,str(ROOT))

from src.brindco_wheel.final_runner import run


if __name__=="__main__":
    logging.basicConfig(level=logging.INFO,format="%(message)s")
    run()
