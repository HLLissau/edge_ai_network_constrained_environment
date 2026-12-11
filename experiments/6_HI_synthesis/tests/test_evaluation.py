import csv
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path
from urllib.parse import unquote

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from components.evaluation import select_training_winners, stratified_split
from components.hi_io import ExperimentData
from components.timing import Timings


SCRIPT = Path(__file__).resolve().parents[1] / "run_experiment.py"
DECISIONS = [f"components.decisions:{name}Decision" for name in
             ["Threshold", "LinearBudget", "ExponentialBudget", "GreedyBudget"]]


def example_data():
    edge = [{"image": f"{label}_{index}", "true_label": label,
             "prediction": label if index % 3 == 0 else "wrong"}
            for label, count in [("a", 7), ("b", 9), ("c", 14)] for index in range(count)]
    raw = {row["image"]: {**row, "prediction": row["true_label"] if index % 2 == 0 else "wrong"}
           for index, row in enumerate(edge)}
    timings = Timings(
        capture_s=0.1, resize_s=0.1, preprocess_s=0.1, inference_s=0.1,
        fragment_s=0.2, fragment_overhead_s=0.1, result_ack_wait_s=0.1,
        ack_timeout_s=1, encode_s={50: 0.1}, cloud_decode_s={"50": 0.1},
        cloud_inference_s={"50": 0.1})
    return ExperimentData(edge, {"raw": raw, "50": raw}, timings,
                          {"edge_raw": 0.123, "cloud_raw": 0.456})


def test_stratified_split_is_disjoint_exact_reproducible_and_has_phase_only_references():
    data = example_data()
    train, val = stratified_split(data, 0.8, 42)
    train_ids = {row["image"] for row in train.edge}
    val_ids = {row["image"] for row in val.edge}
    assert len(train.edge) == 24 and len(val.edge) == 6
    assert train_ids.isdisjoint(val_ids)
    assert train_ids | val_ids == {row["image"] for row in data.edge}
    assert Counter(row["true_label"] for row in train.edge) == {"a": 6, "b": 7, "c": 11}
    reversed_data = ExperimentData(list(reversed(data.edge)), data.clouds, data.timings, data.baselines)
    repeated, _ = stratified_split(reversed_data, 0.8, 42)
    different, _ = stratified_split(data, 0.8, 7)
    assert {row["image"] for row in repeated.edge} == train_ids
    assert {row["image"] for row in different.edge} != train_ids
    for subset in [train, val]:
        assert set(row["true_label"] for row in subset.edge) == {"a", "b", "c"}
        ids = {row["image"] for row in subset.edge}
        assert all(set(records) == ids for records in subset.clouds.values())
        assert subset.baselines == {
            "edge_raw": sum(row["prediction"] == row["true_label"] for row in subset.edge) / len(ids),
            "cloud_raw": sum(row["prediction"] == row["true_label"]
                             for row in subset.clouds["raw"].values()) / len(ids),
        }


def test_split_rejects_too_small_classes_and_impossible_fractions():
    data = example_data()
    small = ExperimentData(data.edge[:1], data.clouds, data.timings, None)
    with pytest.raises(ValueError, match="at least two"):
        stratified_split(small, 0.8, 42)
    with pytest.raises(ValueError, match="retain every class"):
        stratified_split(data, 0.99, 42)
    with pytest.raises(ValueError, match="strictly between"):
        stratified_split(data, float("nan"), 42)


def test_training_selection_preserves_algorithm_order_and_first_tie():
    runs = [
        {"decision": decision, "summary": {"accuracy_all": accuracy}}
        for decision, accuracy in [("threshold", 0.9), ("linear", 0.85),
                                   ("threshold", 0.95), ("linear", 0.93), ("threshold", 0.95)]
    ]
    winners = select_training_winners(runs)
    assert winners == [runs[2], runs[3]]
    assert winners[0] is runs[2]


def read_summary(path):
    with path.open(newline="") as file:
        return list(csv.DictReader(file))


def settings(row):
    return row["decision"], row["threshold"], row["threshold_max"], row["quality"]


@pytest.mark.parametrize("plots", [False, True])
def test_heldout_cli_freezes_training_winners_and_never_sweeps_validation(tmp_path, plots):
    output = tmp_path / "evaluation"
    configuration = tmp_path / "settings.json"
    configuration.write_text(json.dumps({
        "Evaluation_settings": {"train_fraction": 0.7, "split_seed": 7},
    }))
    result = subprocess.run([
        sys.executable, str(SCRIPT), "--config", str(configuration),
        "--train-fraction", "0.8", "--split-seed", "42",
        "--count", "100", "--workers", "2", "--sweep", *([] if plots else ["--no-plots"]),
        "--decisions", *DECISIONS, "--thresholds", "0.6", "0.9",
        "--threshold-max", "0.8", "0.97", "--qualities", "50", "15", "--output", str(output),
    ], check=True, capture_output=True, text=True, timeout=60)
    manifest = json.loads((output / "split.json").read_text())
    assert manifest["train_fraction"] == 0.8
    assert manifest["split_seed"] == 42
    train_ids = set(manifest["train"]["images"])
    val_ids = set(manifest["val"]["images"])
    assert len(train_ids) == 80 and len(val_ids) == 20
    assert train_ids.isdisjoint(val_ids)
    assert sum(manifest["train"]["class_counts"].values()) == 80
    assert set(manifest["train"]["class_counts"]) == set(manifest["val"]["class_counts"])
    training = read_summary(output / "train" / "summary.csv")
    validation = read_summary(output / "val" / "summary.csv")
    assert len(training) == 18
    assert len(validation) == 4
    assert [row["decision"] for row in validation] == DECISIONS
    for row in validation:
        candidates = [candidate for candidate in training if candidate["decision"] == row["decision"]]
        best = max(candidates, key=lambda candidate: float(candidate["accuracy_all"]))
        assert settings(row) == settings(best)
        assert int(row["classifications"]) == 20
    for phase, ids in [("train", train_ids), ("val", val_ids)]:
        config = json.loads((output / phase / "config.json").read_text())
        assert config["initial_budget_s"] == 0
        assert config["count"] == len(ids)
        for path in (output / phase / "results").rglob("results.json"):
            records = json.loads(path.read_text())
            assert {row["edge"]["image"] for row in records} == ids
            assert records[0]["edge_budget_at_decision_s"] == 0
    frozen = json.loads((output / "selected_configurations.json").read_text())
    assert len(frozen) == 4
    assert [row["decision"] for row in frozen] == DECISIONS
    assert len(read_summary(output / "summary.csv")) == 8
    assert "evaluating 4 frozen training winner(s)" in result.stdout
    assert bool(list(output.rglob("*.png"))) is plots
    if plots:
        assert len(list(output.rglob("*.png"))) == 13
        assert "7/7 (100.0%)" in result.stdout
        assert "6/6 (100.0%)" in result.stdout
        for phase in ["train", "val"]:
            assert (output / phase / "thresholds_over_time_best_runs.png").exists()
            assert "Phase-specific edge/raw-cloud references" in (output / phase / "result.md").read_text()
        assert (output / "train" / "accuracy_by_algorithm_threshold_boxplot.png").exists()
        assert not (output / "val" / "accuracy_by_algorithm_threshold_boxplot.png").exists()
    assert "No settings are selected using these validation scores" in (
        output / "val" / "result.md").read_text()
    assert "selected only on training data" in (output / "val" / "result.md").read_text()
    for report in output.rglob("result.md"):
        for target in re.findall(r"\[[^\]]+\]\(([^)]+)\)", report.read_text()):
            assert (report.parent / unquote(target)).exists(), (report, target)


@pytest.mark.parametrize("options,message", [
    (["--train-fraction", "nan"], "--train-fraction"),
    (["--train-fraction", "1"], "--train-fraction"),
    (["--split-seed", "7"], "requires --train-fraction"),
    (["--train-fraction", "0.8", "--count", "1"], "at least two"),
])
def test_invalid_heldout_settings_fail_before_creating_output(tmp_path, options, message):
    output = tmp_path / "invalid"
    result = subprocess.run([sys.executable, str(SCRIPT), "--no-plots", "--output", str(output), *options],
                            capture_output=True, text=True, timeout=30)
    assert result.returncode != 0
    assert message in result.stderr
    assert not output.exists()
