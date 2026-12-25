"""Reproducible, class-stratified tuning and held-out evaluation."""

from __future__ import annotations

import math
import random
from collections import Counter, defaultdict
from typing import Any

from .hi_io import ExperimentData


def _subset(data: ExperimentData, edge: list[dict[str, Any]]) -> ExperimentData:
    clouds = {quality: {row["image"]: records[row["image"]] for row in edge}
              for quality, records in data.clouds.items()}
    baselines = None
    if data.baselines is not None:
        if "raw" not in clouds:
            raise ValueError("Split-specific cloud references require raw cloud predictions")
        baselines = {
            "edge_raw": sum(row["prediction"] == row["true_label"] for row in edge) / len(edge),
            "cloud_raw": sum(row["prediction"] == row["true_label"]
                             for row in clouds["raw"].values()) / len(edge),
        }
    return ExperimentData(edge, clouds, data.timings, baselines)


def stratified_split(data: ExperimentData, train_fraction: float,
                     seed: int) -> tuple[ExperimentData, ExperimentData]:
    if not 0 < train_fraction < 1:
        raise ValueError("Training fraction must be finite and strictly between 0 and 1")
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in data.edge:
        groups[row["true_label"]].append(row)
    if not groups or any(len(group) < 2 for group in groups.values()):
        raise ValueError("Stratified splitting needs at least two selected images per class; "
                         "increase --count or use the full dataset")
    labels = sorted(groups)
    target = math.floor(len(data.edge) * train_fraction)
    if not len(labels) <= target <= len(data.edge) - len(labels):
        raise ValueError("Training fraction cannot retain every class in both subsets")
    ideal = {label: len(groups[label]) * train_fraction for label in labels}
    counts = {label: max(1, min(len(groups[label]) - 1, math.floor(ideal[label]))) for label in labels}
    difference = target - sum(counts.values())
    while difference:
        direction = 1 if difference > 0 else -1
        candidates = [label for label in labels
                      if (counts[label] < len(groups[label]) - 1 if direction > 0 else counts[label] > 1)]
        label = max(candidates, key=lambda item: direction * (ideal[item] - counts[item]))
        counts[label] += direction
        difference -= direction
    rng = random.Random(seed)
    train_images = set()
    for label in labels:
        group = sorted(groups[label], key=lambda row: row["image"])
        rng.shuffle(group)
        train_images.update(row["image"] for row in group[:counts[label]])
    train = [row for row in data.edge if row["image"] in train_images]
    val = [row for row in data.edge if row["image"] not in train_images]
    return _subset(data, train), _subset(data, val)


def split_manifest(train: ExperimentData, val: ExperimentData, fraction: float,
                   seed: int) -> dict[str, Any]:
    return {
        "strategy": "class_stratified", "train_fraction": fraction, "split_seed": seed,
        **{name: {"count": len(data.edge), "images": [row["image"] for row in data.edge],
                  "class_counts": dict(sorted(Counter(row["true_label"] for row in data.edge).items()))}
           for name, data in [("train", train), ("val", val)]},
    }


def validation_replay(data: ExperimentData, runs: int,
                      seed: int) -> tuple[ExperimentData, dict[str, Any]]:
    if runs < 1 or not data.edge:
        raise ValueError("Validation replay requires a positive run count and nonempty images")
    rng = random.Random(seed)
    edge = []
    orders = []
    for index in range(runs):
        order = list(data.edge)
        if index:
            rng.shuffle(order)
        edge.extend(order)
        orders.append([row["image"] for row in order])
    manifest = {
        "validation_runs": runs, "images_per_pass": len(data.edge),
        "classifications": len(edge), "continuous": True, "shuffle_seed": seed,
        "ordering": "split order for the first pass; seeded reshuffle for each subsequent pass",
        "passes": orders,
    }
    return ExperimentData(edge, data.clouds, data.timings, data.baselines, len(data.edge),
                          data.gain_calibration), manifest


def select_training_winners(runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for run in runs:
        groups[run["decision"]].append(run)
    return [max(group, key=lambda run: run["summary"]["accuracy_all"]) for group in groups.values()]


def frozen_settings(winners: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{"decision": run["decision"], "threshold": run["threshold"],
             "threshold_max": run["summary"]["threshold_max"],
             "curvature": run["summary"].get("curvature"),
             "quality": run["summary"]["quality"],
             "training_accuracy": run["summary"]["accuracy_all"]}
            for run in winners]
