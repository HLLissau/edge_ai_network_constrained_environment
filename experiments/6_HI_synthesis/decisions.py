"""Replaceable HI decision policies."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol


@dataclass(frozen=True)
class DecisionState:
    time_s: float
    edge_budget_s: float
    available_budget_s: float
    receiver_budget_s: float
    queue_length: int
    quality: str
    image_queue_bytes: int = 0
    result_queue_bytes: int = 0
    image_queue_capacity_bytes: int = 0
    result_queue_capacity_bytes: int = 0


class DecisionPolicy(Protocol):
    def decide(self, edge_record: dict[str, Any], confidence: float,
               state: DecisionState) -> bool: ...


class ThresholdDecision:
    def __init__(self, threshold: float):
        self.threshold = threshold

    def decide(self, edge_record: dict[str, Any], confidence: float,
               state: DecisionState) -> bool:
        return confidence <= self.threshold
