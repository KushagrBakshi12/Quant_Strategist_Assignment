from dataclasses import dataclass, replace


@dataclass(frozen=True)
class Config:
    start_date: str = "2020-03-02"
    end_date: str = "2026-06-30"
    initial_capital: float = 20_000_000
    cash_buffer_pct: float = 0.05

    put_target_delta: float = 0.25
    put_delta_min: float = 0.20
    put_delta_max: float = 0.30

    call_target_delta: float = 0.25
    call_delta_min: float = 0.20
    call_delta_max: float = 0.30

    min_dte: int = 20
    max_dte: int = 35

    put_lots: int = 1
    sizing_mode: str = "FIXED"
    max_assignment_pct_per_symbol: float = 0.10

    call_strike_above_basis: bool = True
    include_costs: bool = False
    slippage_bps: float = 5.0

    cash_yield_mode: str = "ZERO"
    assumed_cash_rate: float = 0.05
    reserved_cash_earns_yield: bool = False

    def validate(self):
        if not (
            0
            < self.put_delta_min
            <= self.put_target_delta
            <= self.put_delta_max
            < 1
        ):
            raise ValueError("Invalid put delta band")

        if not (
            0
            < self.call_delta_min
            <= self.call_target_delta
            <= self.call_delta_max
            < 1
        ):
            raise ValueError("Invalid call delta band")

        if not (
            0 <= self.cash_buffer_pct < 1
            and self.initial_capital > 0
        ):
            raise ValueError("Invalid capital or buffer")

        if not (
            0 <= self.min_dte <= self.max_dte
        ):
            raise ValueError("Invalid DTE window")

        if self.cash_yield_mode not in {
            "ZERO",
            "FIXED",
            "RISK_FREE",
        }:
            raise ValueError("Unknown cash yield mode")

        if self.sizing_mode not in {
            "FIXED",
            "CAPITAL_EFFICIENT",
        }:
            raise ValueError("Unknown sizing mode")

        if not (
            0
            < self.max_assignment_pct_per_symbol
            <= 1
        ):
            raise ValueError(
                "Invalid per-symbol assignment cap"
            )
        if self.slippage_bps < 0:
            raise ValueError("Slippage cannot be negative")


def delta_sensitivity_configs():
    """Contract-selection configurations used by submitted delta sensitivities."""
    base = Config()

    return {
        "baseline_25d_5bps": base,
        "low_delta_20d": replace(
            base,
            put_target_delta=0.20,
            put_delta_min=0.15,
            put_delta_max=0.25,
            call_target_delta=0.20,
            call_delta_min=0.15,
            call_delta_max=0.25,
        ),
        "high_delta_30d": replace(
            base,
            put_target_delta=0.30,
            put_delta_min=0.25,
            put_delta_max=0.35,
            call_target_delta=0.30,
            call_delta_min=0.25,
            call_delta_max=0.35,
        ),
    }