"""Replaceable HI decision policies."""

from __future__ import annotations

import math
import importlib
from dataclasses import dataclass, field
from typing import Any, Callable, Protocol

from .hi_constants import (CAPACITY_S, DEFAULT_ADAPTIVE_THRESHOLD_MAX,
                          DEFAULT_CURVATURE, DEFAULT_THRESHOLD_MIN)


def confidence_from_probabilities(probabilities: dict[str, float] | None) -> float:
    if not isinstance(probabilities, dict) or not probabilities:
        raise ValueError("Device edge results must contain class probabilities")
    values = list(probabilities.values())
    if any(type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= 1
           for value in values) or not math.isclose(sum(values), 1.0, abs_tol=1e-4):
        raise ValueError("Device edge probabilities must be finite values summing to one")
    return max(values)


@dataclass(frozen=True)
class QualityCandidate:
    quality: str
    image_bytes: int
    airtime_s: float


@dataclass(frozen=True)
class DecisionResult:
    offload: bool
    quality: str | None
    diagnostics: dict[str, Any] = field(default_factory=dict)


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
    image_airtime_s: float | None = None
    budget_capacity_s: float = CAPACITY_S
    quality_candidates: tuple[QualityCandidate, ...] = ()


class DecisionPolicy(Protocol):
    def decide(self, edge_record: dict[str, Any], confidence: float,
               state: DecisionState) -> bool | DecisionResult: ...


class ThresholdDecision:
    def __init__(self, threshold: float):
        self.threshold = threshold

    def decide(self, edge_record: dict[str, Any], confidence: float,
               state: DecisionState) -> bool:
        return confidence <= self.threshold


def _image_fits_budget(state: DecisionState) -> bool:
    if (state.image_airtime_s is None or not math.isfinite(state.image_airtime_s)
            or state.image_airtime_s < 0):
        raise ValueError("Budget-aware decisions require a finite, nonnegative image airtime")
    if not math.isfinite(state.available_budget_s):
        raise ValueError("Available airtime budget must be finite")
    return state.image_airtime_s <= state.available_budget_s


class GreedyBudgetDecision:
    def decide(self, edge_record: dict[str, Any], confidence: float,
               state: DecisionState) -> bool:
        return _image_fits_budget(state)


class LinearBudgetDecision:
    def __init__(self, threshold: float = DEFAULT_THRESHOLD_MIN, *,
                 threshold_max: float = DEFAULT_ADAPTIVE_THRESHOLD_MAX):
        if not 0 <= threshold < threshold_max <= 1:
            raise ValueError("Threshold lower bound must satisfy 0 <= lower bound < upper bound <= 1")
        self.threshold_min = threshold
        self.threshold_max = threshold_max

    def _budget_score(self, state: DecisionState) -> tuple[float, bool]:
        eligible = _image_fits_budget(state)
        if not math.isfinite(state.budget_capacity_s) or state.budget_capacity_s <= 0:
            raise ValueError("Maximum airtime budget must be positive and finite")
        assert state.image_airtime_s is not None
        score = max(0.0, min(1.0, (state.available_budget_s - state.image_airtime_s)
                            / state.budget_capacity_s))
        return score, eligible

    def _adaptation(self, score: float) -> float:
        return score

    def _threshold(self, score: float) -> float:
        return self.threshold_min + (self.threshold_max - self.threshold_min) * self._adaptation(score)

    def threshold_for(self, state: DecisionState) -> float:
        score, _ = self._budget_score(state)
        return self._threshold(score)

    def decide(self, edge_record: dict[str, Any], confidence: float,
               state: DecisionState) -> bool:
        score, eligible = self._budget_score(state)
        return eligible and confidence <= self._threshold(score)


class ExponentialBudgetDecision(LinearBudgetDecision):
    def __init__(self, threshold: float = DEFAULT_THRESHOLD_MIN, curvature: float = DEFAULT_CURVATURE,
                 *, threshold_max: float = DEFAULT_ADAPTIVE_THRESHOLD_MAX):
        super().__init__(threshold, threshold_max=threshold_max)
        if not math.isfinite(curvature) or curvature <= 0:
            raise ValueError("Exponential curvature must be positive and finite")
        self.curvature = curvature

    def _adaptation(self, score: float) -> float:
        # Equivalent to expm1(k * score) / expm1(k), without overflow for large k.
        return (math.exp(self.curvature * (score - 1.0))
                * -math.expm1(-self.curvature * score) / -math.expm1(-self.curvature))


def decision_threshold(policy: DecisionPolicy, state: DecisionState) -> float | None:
    """Return a built-in confidence cutoff; budget-only/custom policies have none."""
    if isinstance(policy, ThresholdDecision):
        return policy.threshold
    if isinstance(policy, LinearBudgetDecision):
        return policy.threshold_for(state)
    return None


def resolve_decision(policy: DecisionPolicy, edge_record: dict[str, Any],
                     confidence: float, state: DecisionState) -> DecisionResult:
    """Adapt legacy boolean policies to the generic offload/quality result."""
    choice = policy.decide(edge_record, confidence, state)
    if isinstance(choice, bool):
        return DecisionResult(choice, state.quality,
                              {"decision_threshold": decision_threshold(policy, state)})
    if not isinstance(choice, DecisionResult):
        raise TypeError("Decision plugin must return a bool or DecisionResult")
    if choice.offload and choice.quality is None:
        raise ValueError("An offload decision must select a quality")
    return DecisionResult(choice.offload, choice.quality,
                          {"decision_threshold": None, **choice.diagnostics})


def canonical_decision(decision: str) -> str:
    return f"components.{decision}" if decision.startswith("decisions:") else decision


def load_policy(decision: str, curvature: float = DEFAULT_CURVATURE,
                threshold_max: float = DEFAULT_ADAPTIVE_THRESHOLD_MAX) -> Callable[[float], DecisionPolicy]:
    decision = canonical_decision(decision)
    module_name, separator, class_name = decision.partition(":")
    if not separator or not module_name or not class_name:
        raise ValueError("--decision must be module:class")
    policy_class = getattr(importlib.import_module(module_name), class_name)
    if policy_class is GreedyBudgetDecision:
        return lambda _threshold: GreedyBudgetDecision()
    if policy_class is ExponentialBudgetDecision:
        return lambda threshold: ExponentialBudgetDecision(threshold, curvature, threshold_max=threshold_max)
    if policy_class is LinearBudgetDecision:
        return lambda threshold: LinearBudgetDecision(threshold, threshold_max=threshold_max)
    return policy_class
