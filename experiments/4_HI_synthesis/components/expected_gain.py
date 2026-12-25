"""Training-calibrated confidence bins and per-image quality selection."""

from __future__ import annotations

import math
from bisect import bisect_right
from dataclasses import dataclass, replace
from typing import Any

from .decisions import (DecisionResult, DecisionState, ExponentialBudgetDecision,
                        LinearBudgetDecision, confidence_from_probabilities)
from .hi_constants import DEFAULT_ADAPTIVE_THRESHOLD_MAX, DEFAULT_CURVATURE, DEFAULT_THRESHOLD_MIN


@dataclass(frozen=True)
class GainCalibration:
    boundaries: tuple[float, ...]
    sample_counts: tuple[int, ...]
    edge_accuracy: tuple[float, ...]
    cloud_accuracy: dict[str, tuple[float, ...]]

    @classmethod
    def fit(cls, edge: list[dict[str, Any]], clouds: dict[str, dict[str, dict[str, Any]]],
            qualities: list[str], bins: int = 10) -> GainCalibration:
        if not edge or not qualities or bins < 1:
            raise ValueError("Expected-gain calibration needs training images, qualities and positive bins")
        confidences = [confidence_from_probabilities(row.get("probabilities")) for row in edge]
        ordered = sorted(confidences)
        cuts = [math.ceil(len(edge) * index / min(bins, len(edge)))
                for index in range(1, min(bins, len(edge)))]
        # Never split identical confidence values between calibration bins.
        boundaries = tuple(sorted({ordered[index] for index in cuts
                                   if ordered[index - 1] < ordered[index]}))
        groups: list[list[dict[str, Any]]] = [[] for _ in range(len(boundaries) + 1)]
        for row, confidence in zip(edge, confidences):
            groups[bisect_right(boundaries, confidence)].append(row)
        return cls(
            boundaries, tuple(len(group) for group in groups),
            tuple(sum(row["prediction"] == row["true_label"] for row in group) / len(group)
                  for group in groups),
            {quality: tuple(
                sum(clouds[quality][row["image"]]["prediction"] == row["true_label"] for row in group)
                / len(group) for group in groups) for quality in qualities})

    def bin_index(self, confidence: float) -> int:
        if not math.isfinite(confidence) or not 0 <= confidence <= 1:
            raise ValueError("Expected-gain confidence must be finite and between 0 and 1")
        return bisect_right(self.boundaries, confidence)


class ExpectedGainDecision:
    def __init__(self, calibration: GainCalibration):
        self.calibration = calibration
        self.confidence_gate: LinearBudgetDecision | None = None

    def decide(self, edge_record: dict[str, Any], confidence: float,
               state: DecisionState) -> DecisionResult:
        if not math.isfinite(state.available_budget_s):
            raise ValueError("Expected-gain decisions require a finite available airtime budget")
        if not state.quality_candidates:
            raise ValueError("Expected-gain decisions require candidate qualities")
        index = self.calibration.bin_index(confidence)
        edge_accuracy = self.calibration.edge_accuracy[index]
        best_quality = None
        best_cloud_accuracy = None
        best_gain = 0.0
        best_score = 0.0
        thresholds: dict[str, float] = {}
        for candidate in state.quality_candidates:
            if (not math.isfinite(candidate.airtime_s) or candidate.airtime_s <= 0
                    or candidate.image_bytes < 0):
                raise ValueError("Quality candidates require positive finite airtime and nonnegative bytes")
            cloud_accuracy = self.calibration.cloud_accuracy[candidate.quality][index]
            gain = cloud_accuracy - edge_accuracy
            threshold = None
            if self.confidence_gate is not None:
                threshold = self.confidence_gate.threshold_for(
                    replace(state, image_airtime_s=candidate.airtime_s))
                thresholds[candidate.quality] = threshold
            if (candidate.airtime_s > state.available_budget_s
                    or state.image_queue_bytes + candidate.image_bytes > state.image_queue_capacity_bytes
                    or (threshold is not None and confidence > threshold)):
                continue
            score = gain / candidate.airtime_s
            if score > best_score:
                best_score = score
                best_quality = candidate.quality
                best_cloud_accuracy = cloud_accuracy
                best_gain = gain
        diagnostics: dict[str, Any] = {
            "estimated_edge_accuracy": edge_accuracy,
            "estimated_cloud_accuracy": best_cloud_accuracy,
            "estimated_accuracy_gain": best_gain,
            "estimated_gain_per_airtime_s": best_score,
        }
        if thresholds:
            diagnostics["quality_thresholds"] = thresholds
            diagnostics["decision_threshold"] = (thresholds[best_quality] if best_quality is not None
                                                  else max(thresholds.values()))
        return DecisionResult(best_quality is not None, best_quality, diagnostics)


class LinearWithGainDecision(ExpectedGainDecision):
    def __init__(self, calibration: GainCalibration, threshold: float = DEFAULT_THRESHOLD_MIN, *,
                 threshold_max: float = DEFAULT_ADAPTIVE_THRESHOLD_MAX):
        super().__init__(calibration)
        self.confidence_gate = LinearBudgetDecision(threshold, threshold_max=threshold_max)


class ExponentialWithGainDecision(ExpectedGainDecision):
    def __init__(self, calibration: GainCalibration, threshold: float = DEFAULT_THRESHOLD_MIN,
                 curvature: float = DEFAULT_CURVATURE, *,
                 threshold_max: float = DEFAULT_ADAPTIVE_THRESHOLD_MAX):
        super().__init__(calibration)
        self.confidence_gate = ExponentialBudgetDecision(
            threshold, curvature, threshold_max=threshold_max)
