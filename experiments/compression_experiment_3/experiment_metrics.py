"""Per-variant metrics shared by the experiments and the results comparison."""

import math
from collections import Counter
from pathlib import Path

import numpy as np

FRAGMENT_PAYLOAD = 244


def wilson_interval(correct: int, total: int, z: float = 1.959964) -> tuple[float, float]:
    if total == 0:
        return math.nan, math.nan
    p = correct / total
    centre = (p + z * z / (2 * total)) / (1 + z * z / total)
    margin = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / (1 + z * z / total)
    return centre - margin, centre + margin


def summarize(name: str, model: str, quality, records: list[dict]) -> dict:
    total = len(records)
    correct_flags = [record["prediction"] == record["true_label"] for record in records]
    counts = Counter(record["true_label"] for record in records)
    hits = Counter(record["true_label"] for record, ok in zip(records, correct_flags) if ok)
    per_class = [hits[label] / count for label, count in counts.items()]
    sizes = np.array([record["size_bytes"] for record in records], dtype=np.float64)
    subset = [ok for record, ok in zip(records, correct_flags) if "ILSVRC2012_val" in Path(record["image"]).name]
    low, high = wilson_interval(sum(correct_flags), total)
    return {
        "Variant": name, "Model": model, "Quality": "" if quality is None else quality,
        "Images": total, "Accuracy": sum(correct_flags) / total,
        "AccuracyCI95Low": low, "AccuracyCI95High": high,
        "MeanClassAccuracy": sum(per_class) / len(per_class),
        "WorstClassAccuracy": min(per_class), "BestClassAccuracy": max(per_class),
        "MeanBytes": float(sizes.mean()), "MedianBytes": float(np.median(sizes)),
        "MinBytes": int(sizes.min()), "MaxBytes": int(sizes.max()),
        "MeanFragments": float(np.mean(np.ceil(sizes / FRAGMENT_PAYLOAD))),
        "IlsvrcValImages": len(subset),
        "IlsvrcValAccuracy": (sum(subset) / len(subset)) if subset else math.nan,
    }
