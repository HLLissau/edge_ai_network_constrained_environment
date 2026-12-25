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

from components.decisions import ThresholdDecision
from components.evaluation import select_training_winners, stratified_split, validation_replay
from components.hi_io import ExperimentData
from components.simulation import Simulation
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


def test_validation_replay_reshuffles_only_heldout_images_reproducibly_without_mutating_input():
    train, val = stratified_split(example_data(), 0.8, 42)
    original = list(val.edge)
    replay, manifest = validation_replay(val, 4, 42)
    repeated, repeated_manifest = validation_replay(val, 4, 42)
    _, different_manifest = validation_replay(val, 4, 7)
    original_ids = [row["image"] for row in original]
    assert manifest == repeated_manifest
    assert replay.edge == repeated.edge
    assert manifest["passes"][0] == original_ids
    assert manifest["passes"][1:] != different_manifest["passes"][1:]
    assert all(sorted(order) == sorted(original_ids) for order in manifest["passes"])
    assert all(left != right for left, right in zip(manifest["passes"], manifest["passes"][1:]))
    assert {row["image"] for row in replay.edge}.isdisjoint(row["image"] for row in train.edge)
    assert replay.validation_pass_size == len(val.edge)
    assert len(replay.edge) == 4 * len(val.edge)
    assert replay.baselines == val.baselines
    assert val.edge == original
    assert validation_replay(val, 1, 42)[0].edge == original
    with pytest.raises(ValueError, match="positive run count"):
        validation_replay(val, 0, 42)


def test_continuous_validation_preserves_budgets_and_batches_across_pass_boundaries():
    data = example_data()
    edge = [{**row, "probabilities": {"a": 1.0}} for row in data.edge]
    cloud = {row["image"]: {**row, "size_bytes": 100} for row in edge}
    data = ExperimentData(edge, {"50": cloud}, data.timings, None)
    replay, _ = validation_replay(data, 3, 42)
    records, summary, _ = Simulation(
        replay.edge, cloud, "50", ThresholdDecision(0), data.timings,
        interval_s=0.1, error_rate=0).run()
    assert summary["classifications"] == 90
    assert [row["classification_start_s"] for row in records] == pytest.approx(
        [index * 0.1 for index in range(90)])
    assert records[0]["result_packet_count"] == 34
    assert records[0]["result_packet_id"] == records[30]["result_packet_id"]
    assert records[0]["edge_result_transfer_start_s"] > records[30]["decision_time_s"]
    assert records[60]["edge_budget_at_decision_s"] < records[0]["edge_budget_at_decision_s"]
    assert summary["result_packets"] == 3


def read_summary(path):
    with path.open(newline="") as file:
        return list(csv.DictReader(file))


def settings(row):
    return row["decision"], row["threshold"], row["threshold_max"], row["curvature"], row["quality"]


@pytest.mark.parametrize("plots", [False, True])
def test_heldout_cli_freezes_training_winners_and_never_sweeps_validation(tmp_path, plots, hi_source):
    output = tmp_path / "evaluation"
    configuration = tmp_path / "settings.json"
    configuration.write_text(json.dumps({
        "Evaluation_settings": {"train_fraction": 0.7, "split_seed": 7},
    }))
    result = subprocess.run([
        sys.executable, str(SCRIPT), "--source", str(hi_source), "--config", str(configuration),
        "--train-fraction", "0.8", "--split-seed", "42",
        "--count", "100", "--workers", "2", "--sweep", *([] if plots else ["--no-plots"]),
        "--decisions", *DECISIONS, "--thresholds", "0.6", "0.9",
        "--threshold-max", "0.8", "0.97", "--qualities", "50", "15", "--output", str(output),
        "--curvature", "3", "1",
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
    replay = json.loads((output / "validation_replay.json").read_text())
    assert replay["validation_runs"] == 10
    assert replay["images_per_pass"] == 20
    assert replay["continuous"] is True
    assert len(replay["passes"]) == 10
    assert len(training) == 24
    assert len(validation) == 4
    assert [row["decision"] for row in validation] == DECISIONS
    for row in validation:
        candidates = [candidate for candidate in training if candidate["decision"] == row["decision"]]
        best = max(candidates, key=lambda candidate: float(candidate["accuracy_all"]))
        assert settings(row) == settings(best)
        assert int(row["classifications"]) == 200
        assert int(row["unique_images"]) == 20
        assert int(row["validation_runs"]) == 10
    for phase, ids in [("train", train_ids), ("val", val_ids)]:
        config = json.loads((output / phase / "config.json").read_text())
        assert config["initial_budget_s"] == 0
        assert config["count"] == len(ids) * (10 if phase == "val" else 1)
        for path in (output / phase / "results").rglob("results.json"):
            records = json.loads(path.read_text())
            assert {row["edge"]["image"] for row in records} == ids
            assert records[0]["edge_budget_at_decision_s"] == 0
            if phase == "val":
                assert [row["edge"]["image"] for row in records] == [
                    image for order in replay["passes"] for image in order]
                assert Counter(row["edge"]["image"] for row in records) == dict.fromkeys(ids, 10)
                assert [row["validation_pass"] for row in records] == [
                    index // 20 + 1 for index in range(200)]
                assert [row["validation_position"] for row in records] == list(range(1, 21)) * 10
                assert records[-1]["classification_start_s"] == 199 * config["classification_interval_s"]
    frozen = json.loads((output / "selected_configurations.json").read_text())
    assert len(frozen) == 4
    assert [row["decision"] for row in frozen] == DECISIONS
    for saved, row in zip(frozen, validation):
        assert saved["curvature"] == (float(row["curvature"]) if row["curvature"] else None)
    assert len(read_summary(output / "summary.csv")) == 8
    assert "evaluating 4 frozen training winner(s)" in result.stdout
    assert bool(list(output.rglob("*.png"))) is plots
    if plots:
        assert len(list(output.rglob("*.png"))) == 14
        assert len(list(output.glob("*.png"))) == 7
        assert not list((output / "val").rglob("*.png"))
        assert "7/7 (100.0%)" in result.stdout
        assert (output / "thresholds_over_time_best_runs.png").exists()
        assert (output / "budget_over_time.png").exists()
        assert (output / "decision_1_best_quality_by_threshold.png").exists()
        assert (output / "train" / "thresholds_over_time_best_runs.png").exists()
        for phase in ["train", "val"]:
            assert "Phase-specific edge/raw-cloud references" in (output / phase / "result.md").read_text()
        assert (output / "train" / "accuracy_by_algorithm_threshold_boxplot.png").exists()
        assert not (output / "val" / "accuracy_by_algorithm_threshold_boxplot.png").exists()
    assert "No settings are selected using these validation scores" in (
        output / "val" / "result.md").read_text()
    assert "selected only on training data" in (output / "val" / "result.md").read_text()
    assert "200 classifications" in result.stdout
    report = (output / "result.md").read_text()
    assert "10 continuous passes" in report
    assert ("[budget_over_time.png](budget_over_time.png)" in report) is plots
    for report in output.rglob("result.md"):
        for target in re.findall(r"\[[^\]]+\]\(([^)]+)\)", report.read_text()):
            assert (report.parent / unquote(target)).exists(), (report, target)


def test_exponential_only_json_curvature_sweep_plots_the_frozen_validation_winner(tmp_path, hi_source):
    output = tmp_path / "evaluation"
    configuration = tmp_path / "settings.json"
    configuration.write_text(json.dumps({
        "Evaluation_settings": {"train_fraction": 0.8, "validation_runs": 3},
        "Decision_settings": {
            "sweep": True, "decision": DECISIONS[2], "thresholds": [0.6],
            "threshold_max": 0.97, "qualities": [50], "curvature": [4, 1],
        },
    }))
    result = subprocess.run([
        sys.executable, str(SCRIPT), "--source", str(hi_source), "--config", str(configuration), "--count", "100",
        "--workers", "2", "--validation-runs", "2", "--output", str(output),
    ], check=True, capture_output=True, text=True, timeout=60)
    training = read_summary(output / "train" / "summary.csv")
    validation = read_summary(output / "val" / "summary.csv")
    assert [float(row["curvature"]) for row in training] == [4, 1]
    assert len(validation) == 1
    assert int(validation[0]["classifications"]) == 40
    assert int(validation[0]["validation_runs"]) == 2
    best = max(training, key=lambda row: float(row["accuracy_all"]))
    assert settings(validation[0]) == settings(best)
    index = [4, 1].index(float(best["curvature"])) + 1
    assert (output / "val" / "results" / f"curvature_{index}" /
            "threshold_1_quality_50" / "results.json").exists()
    assert (output / "threshold_1_accuracy.png").exists()
    assert len(list((output / "train").rglob("*.png"))) == 2
    assert not list((output / "val").rglob("*.png"))
    assert len(list(output.glob("*.png"))) == 5
    assert (output / "budget_over_time.png").exists()
    assert "Active 2" in result.stdout
    assert "2/2 (100.0%)" in result.stdout
    assert "5/5 (100.0%)" in result.stdout
    for report in output.rglob("result.md"):
        for target in re.findall(r"\[[^\]]+\]\(([^)]+)\)", report.read_text()):
            assert (report.parent / unquote(target)).exists(), (report, target)


@pytest.mark.parametrize("options,message", [
    (["--train-fraction", "nan"], "--train-fraction"),
    (["--train-fraction", "1"], "--train-fraction"),
    (["--split-seed", "7"], "requires --train-fraction"),
    (["--train-fraction", "0.8", "--count", "1"], "at least two"),
    (["--train-fraction", "0.8", "--validation-runs", "0"], "positive integer"),
    (["--train-fraction", "0.8", "--validation-runs", "-2"], "positive integer"),
    (["--train-fraction", "0.8", "--validation-runs", "1.5"], "invalid int value"),
    (["--validation-runs", "10"], "requires --train-fraction"),
])
def test_invalid_heldout_settings_fail_before_creating_output(tmp_path, options, message, hi_source):
    output = tmp_path / "invalid"
    result = subprocess.run([sys.executable, str(SCRIPT), "--source", str(hi_source),
                             "--no-plots", "--output", str(output), *options],
                            capture_output=True, text=True, timeout=30)
    assert result.returncode != 0
    assert message in result.stderr
    assert not output.exists()
