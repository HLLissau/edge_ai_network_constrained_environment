import csv
import json
import math
import re
import subprocess
import sys
from dataclasses import asdict, replace
from pathlib import Path
from urllib.parse import unquote

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from components.decisions import (DecisionState, QualityCandidate, confidence_from_logits)
from components.expected_gain import ExpectedGainDecision, GainCalibration
from components.hi_constants import (ADAPTIVE_DECISIONS, DEFAULT_DECISION, EXPECTED_GAIN_DECISION,
                                     GREEDY_DECISION)
from components.simulation import Simulation
from components.timing import Timings, airtime_s, image_packets


SCRIPT = Path(__file__).resolve().parents[1] / "run_experiment.py"


def edge_row(image, confidence, correct):
    return {"image": image, "true_label": "dog", "prediction": "dog" if correct else "cat",
            "scores": {"dog": math.log(confidence / (1 - confidence)), "cat": 0.0}}


def test_calibration_uses_only_training_rows_and_keeps_equal_confidences_together():
    edge = [edge_row(str(index), confidence, correct) for index, (confidence, correct) in enumerate(
        [(0.6, False), (0.6, False), (0.9, True), (0.9, True)])]
    clouds = {
        "15": {row["image"]: {**row, "prediction": "dog" if index % 2 else "cat"}
               for index, row in enumerate(edge)},
        "50": {row["image"]: {**row, "prediction": "dog"} for row in edge},
    }
    clouds["15"]["not-training"] = {"prediction": "dog", "true_label": "dog"}
    calibration = GainCalibration.fit(edge, clouds, ["15", "50"], bins=10)
    assert calibration.sample_counts == (2, 2)
    assert calibration.edge_accuracy == (0, 1)
    assert calibration.cloud_accuracy == {"15": (0.5, 0.5), "50": (1, 1)}
    assert calibration.bin_index(confidence_from_logits(edge[0]["scores"])) == 0
    assert calibration.bin_index(confidence_from_logits(edge[2]["scores"])) == 1
    assert GainCalibration.fit(list(reversed(edge)), clouds, ["15", "50"], 10) == calibration
    assert GainCalibration.fit(edge[:2], clouds, ["15", "50"], 10).sample_counts == (2,)
    with pytest.raises(ValueError, match="training images"):
        GainCalibration.fit([], clouds, ["15"], 10)


class ForbiddenRecord(dict):
    def __getitem__(self, key):
        raise AssertionError("A decision must not inspect the current image's correctness")

    def get(self, *args):
        raise AssertionError("A decision must not inspect the current image's correctness")


def policy_and_state():
    calibration = GainCalibration((0.8,), (100, 100), (0.4, 0.95),
                                  {"15": (0.6, 0.9), "50": (0.9, 1.0)})
    state = DecisionState(
        time_s=1, edge_budget_s=10, available_budget_s=10, receiver_budget_s=10,
        queue_length=0, quality="adaptive", image_queue_capacity_bytes=1000,
        quality_candidates=(QualityCandidate("15", 100, 1), QualityCandidate("50", 400, 4)))
    return ExpectedGainDecision(calibration), state


def test_selection_maximizes_gain_per_airtime_and_changes_quality_with_confidence():
    policy, state = policy_and_state()
    cheap = policy.decide(ForbiddenRecord(), 0.6, state)
    accurate = policy.decide(ForbiddenRecord(), 0.95, state)
    assert cheap.quality == "15"
    assert cheap.diagnostics["estimated_edge_accuracy"] == 0.4
    assert cheap.diagnostics["estimated_cloud_accuracy"] == 0.6
    assert accurate.quality == "50"
    assert accurate.diagnostics["estimated_edge_accuracy"] == 0.95
    assert accurate.diagnostics["estimated_cloud_accuracy"] == 1


@pytest.mark.parametrize("changes", [
    {"available_budget_s": 0},
    {"available_budget_s": 3},
    {"image_queue_bytes": 700},
])
def test_selection_keeps_edge_when_no_positive_gain_quality_fits(changes):
    policy, state = policy_and_state()
    assert policy.decide(ForbiddenRecord(), 0.95, replace(state, **changes)).quality is None
    assert policy.decide(ForbiddenRecord(), 0.95, replace(
        state, available_budget_s=4, image_queue_capacity_bytes=400)).quality == "50"


def test_nonpositive_gain_is_not_offloaded_and_equal_scores_use_configured_quality_order():
    calibration = GainCalibration((), (100,), (0,), {"15": (0.25,), "50": (1,)})
    _, state = policy_and_state()
    assert ExpectedGainDecision(calibration).decide(ForbiddenRecord(), 0.5, state).quality == "15"
    calibration = replace(calibration, edge_accuracy=(1,))
    assert ExpectedGainDecision(calibration).decide(ForbiddenRecord(), 0.5, state).quality is None
    with pytest.raises(ValueError, match="finite"):
        ExpectedGainDecision(calibration).decide(ForbiddenRecord(), float("nan"), state)


def test_simulation_uses_selected_quality_for_size_encoding_cloud_prediction_and_latency():
    policy, _ = policy_and_state()
    edge = [edge_row("low", 0.6, False), edge_row("high", 0.95, False)]
    clouds = {
        "15": {row["image"]: {**row, "prediction": "dog" if index == 0 else "cat", "size_bytes": 1}
               for index, row in enumerate(edge)},
        "50": {row["image"]: {**row, "prediction": "cat" if index == 0 else "dog", "size_bytes": 3000}
               for index, row in enumerate(edge)},
    }
    timings = Timings(
        capture_s=0.1, resize_s=0.1, preprocess_s=0.1, inference_s=0.1,
        fragment_s=0.2, fragment_overhead_s=0.1, result_ack_wait_s=0.1,
        ack_timeout_s=1, encode_s={15: 0.1, 50: 0.8},
        cloud_decode_s={"15": 0.1, "50": 0.2}, cloud_inference_s={"15": 0.2, "50": 0.4})
    records, summary, _ = Simulation(
        edge, clouds["15"], "adaptive", policy, timings, interval_s=0.1, error_rate=0,
        cloud_variants=clouds).run()
    assert [row["quality"] for row in records] == ["15", "50"]
    assert summary["correct"] == summary["offloaded"] == 2
    for row in records:
        quality = row["quality"]
        assert row["cloud"] == clouds[quality][row["edge"]["image"]]
        assert row["image_transfer_start_s"] - row["decision_time_s"] == pytest.approx(timings.encode(quality))
        assert row["result_time_s"] - row["image_transfer_end_s"] == pytest.approx(timings.cloud(quality))
        assert row["prediction"] == "dog"
        assert row["estimated_accuracy_gain"] > 0


def read_summary(path):
    with path.open(newline="") as file:
        return list(csv.DictReader(file))


def test_mixed_cli_fits_training_only_runs_adaptive_quality_once_and_freezes_validation(tmp_path):
    output = tmp_path / "comparison"
    decisions = [DEFAULT_DECISION, *ADAPTIVE_DECISIONS, GREEDY_DECISION, EXPECTED_GAIN_DECISION]
    result = subprocess.run([
        sys.executable, str(SCRIPT), "--train-fraction", "0.8", "--validation-runs", "2",
        "--count", "100", "--sweep", "--decisions", *decisions,
        "--thresholds", "0.6", "0.9", "--threshold-max", "0.8", "0.97", "--curvature", "1", "3",
        "--qualities", "15", "50", "100", "--gain-bins", "4", "--workers", "2",
        "--plot-mode", "overview", "--output", str(output),
    ], check=True, capture_output=True, text=True, timeout=90)
    training = read_summary(output / "train" / "summary.csv")
    validation = read_summary(output / "val" / "summary.csv")
    assert len(training) == 37
    assert len(validation) == 5
    for rows in [training, validation]:
        gain, = [row for row in rows if row["decision"] == EXPECTED_GAIN_DECISION]
        assert gain["quality"] == "adaptive"
        assert gain["threshold"] == gain["threshold_max"] == gain["curvature"] == ""
    calibration_record = json.loads((output / "expected_gain_calibration.json").read_text())
    split = json.loads((output / "split.json").read_text())
    assert set(calibration_record["training_images"]) == set(split["train"]["images"])
    assert set(calibration_record["training_images"]).isdisjoint(split["val"]["images"])
    assert sum(calibration_record["sample_counts"]) == 80
    config = json.loads((output / "val" / "config.json").read_text())
    source = Path(config["source"]) / "results"
    edge = {row["image"]: row for row in json.loads((source / "edge_raw.json").read_text())}
    clouds = {quality: {row["image"]: row for row in json.loads(
        (source / f"cloud_q{quality}.json").read_text())} for quality in ["15", "50", "100"]}
    calibration = GainCalibration.fit([edge[image] for image in split["train"]["images"]],
                                      clouds, ["15", "50", "100"], 4)
    assert json.loads(json.dumps(asdict(calibration))) == {
        key: value for key, value in calibration_record.items()
        if key not in ("training_images", "requested_bins")}
    for phase in ["train", "val"]:
        directory = output / phase / "results" / "decision_5"
        assert {path.name for path in directory.iterdir()} == {"quality_adaptive"}
        records = json.loads((directory / "quality_adaptive" / "results.json").read_text())
        usage = json.loads((directory / "quality_adaptive" / "quality_usage.json").read_text())
        assert sum(usage["offloaded_by_quality"].values()) == sum(row["offloaded"] for row in records)
        assert usage["edge_only"] == sum(not row["offloaded"] for row in records)
        for row in records:
            candidates = tuple(QualityCandidate(
                quality, int(clouds[quality][row["edge"]["image"]]["size_bytes"]),
                sum(airtime_s(size) for size in image_packets(
                    int(clouds[quality][row["edge"]["image"]]["size_bytes"]))))
                for quality in ["15", "50", "100"])
            state = DecisionState(
                time_s=row["decision_time_s"], edge_budget_s=row["edge_budget_at_decision_s"],
                available_budget_s=row["available_budget_at_decision_s"], receiver_budget_s=0,
                queue_length=0, quality="adaptive",
                image_queue_bytes=row["image_queue_bytes_at_decision"],
                image_queue_capacity_bytes=config["image_queue_bytes"], quality_candidates=candidates)
            choice = ExpectedGainDecision(calibration).decide(ForbiddenRecord(), row["edge_confidence"], state)
            assert row["quality"] == choice.quality
            for key, value in choice.diagnostics.items():
                assert row[key] == value
        if phase == "val":
            assert len(records) == 40
    assert (output / "decision_5_quality_selection.png").exists()
    assert (output / "train" / "decision_5" / "quality_selection.png").exists()
    assert len(list(output.glob("*.png"))) == 8
    assert "37/37 (100.0%)" in result.stdout
    assert "8/8 (100.0%)" in result.stdout
    assert "Quality: adaptive" in result.stdout
    assert "N/A (expected gain)" in (output / "result.md").read_text()
    for report in output.rglob("result.md"):
        for target in re.findall(r"\[[^\]]+\]\(([^)]+)\)", report.read_text()):
            assert (report.parent / unquote(target)).exists(), (report, target)


@pytest.mark.parametrize("options,message", [
    ([], "requires --train-fraction"),
    (["--train-fraction", "0.8", "--gain-bins", "0"], "positive integer"),
])
def test_expected_gain_rejects_missing_training_split_and_invalid_bins(tmp_path, options, message):
    output = tmp_path / "invalid"
    result = subprocess.run([
        sys.executable, str(SCRIPT), "--decision", EXPECTED_GAIN_DECISION,
        "--output", str(output), *options,
    ], capture_output=True, text=True, timeout=30)
    assert result.returncode != 0
    assert message in result.stderr
    assert not output.exists()
