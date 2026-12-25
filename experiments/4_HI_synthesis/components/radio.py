"""Validated LoRa profile and duty-cycle airtime budget settings."""

from __future__ import annotations

import math
from dataclasses import dataclass

from .hi_constants import (BANDWIDTH_HZ, CODING_RATE, DEFAULT_DUTY_CYCLE_PERCENT,
                          DEFAULT_DUTY_WINDOW_S, DEFAULT_SPREADING_FACTOR,
                          MAX_PACKET_BYTES, PERIOD_S, PREAMBLE_SYMBOLS)
from .timing import airtime_s


@dataclass(frozen=True)
class RadioSettings:
    spreading_factor: int = DEFAULT_SPREADING_FACTOR
    bandwidth_hz: int = BANDWIDTH_HZ
    coding_rate: int = CODING_RATE
    preamble_symbols: int = PREAMBLE_SYMBOLS
    duty_cycle_percent: float = DEFAULT_DUTY_CYCLE_PERCENT
    duty_window_s: float = DEFAULT_DUTY_WINDOW_S
    initial_budget_s: float | None = None

    def __post_init__(self) -> None:
        packet_airtime = self.airtime_s(MAX_PACKET_BYTES)
        if not math.isfinite(self.duty_cycle_percent) or not 0 < self.duty_cycle_percent <= 100:
            raise ValueError("duty_cycle_percent must be finite, greater than 0 and at most 100")
        if not math.isfinite(self.duty_window_s) or self.duty_window_s < PERIOD_S:
            raise ValueError(f"duty_window_s must be finite and at least {PERIOD_S:g} seconds")
        if not math.isfinite(self.budget_capacity_s):
            raise ValueError("Duty-cycle airtime capacity must be finite")
        if (not math.isfinite(self.initial_balance_s)
                or not 0 <= self.initial_balance_s <= self.budget_capacity_s):
            raise ValueError("initial_budget_s must be finite, nonnegative and at most the "
                             "duty-cycle airtime capacity")
        if self.budget_capacity_s < packet_airtime:
            raise ValueError(f"Duty-cycle airtime capacity must fit a maximum-size LoRa packet "
                             f"({packet_airtime:g} s)")

    @property
    def budget_capacity_s(self) -> float:
        return self.duty_window_s * self.duty_cycle_percent / 100

    @property
    def budget_refill_s(self) -> float:
        return PERIOD_S * self.duty_cycle_percent / 100

    @property
    def initial_balance_s(self) -> float:
        return self.budget_capacity_s if self.initial_budget_s is None else self.initial_budget_s

    def airtime_s(self, packet_bytes: int) -> float:
        return airtime_s(packet_bytes, self.spreading_factor, bandwidth_hz=self.bandwidth_hz,
                         coding_rate=self.coding_rate, preamble_symbols=self.preamble_symbols)
