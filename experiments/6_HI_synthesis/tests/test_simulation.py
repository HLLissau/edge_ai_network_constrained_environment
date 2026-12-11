import csv
import json
import math
import os
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from components.decisions import DecisionState, ExponentialBudgetDecision, LinearBudgetDecision, ThresholdDecision
from components.hi_constants import DEFAULT_EDGE_RUN, DEFAULT_THRESHOLD
from components.hi_io import baseline_accuracies, load_config_arguments
from components.plot_results import plot_results
from components.simulation import Budget, Simulation, confidence_from_logits
from components.timing import Timings, airtime_s, image_packets


@pytest.fixture
def timings():
    return Timings(
        capture_s=0.1, resize_s=0.2, preprocess_s=0.3, inference_s=0.4,
        fragment_s=0.2, fragment_overhead_s=0.1, result_ack_wait_s=0.1,
        ack_timeout_s=1.0, encode_s={50: 0.1},
        cloud_decode_s={"50": 0.1}, cloud_inference_s={"50": 0.1},
    )


def records(count=1, size=1):
    edge = [{"image": str(i), "true_label": "dog", "prediction": "cat",
             "scores": {"cat": 0.0, "dog": 0.0}} for i in range(count)]
    cloud = {str(i): {"image": str(i), "true_label": "dog",
                      "prediction": "dog", "size_bytes": size} for i in range(count)}
    return edge, cloud


def test_error_plot_uses_requested_offloads_and_leaves_no_decisions_undefined(monkeypatch, tmp_path):
    from matplotlib.figure import Figure

    saved = {}
    savefig = Figure.savefig

    def capture_plot(figure, filename, **kwargs):
        ax = figure.axes[0]
        saved[filename.name] = (ax.get_ylabel(), list(ax.lines[0].get_ydata()))
        savefig(figure, filename, **kwargs)

    monkeypatch.setattr(Figure, "savefig", capture_plot)
    runs = [{
        "threshold": 0.5, "trace": [(0, 972)],
        "baseline_accuracies": {"edge_raw": 0.9, "cloud_raw": 0.97},
        "summary": {"quality": quality, "classifications": 100,
                    "accuracy_all": 0.95, "HI_decisions": decisions,
                    "missed_offloads": missed},
    } for quality, decisions, missed in [("50", 4, 2), ("15", 0, 0)]]

    plot_results(runs, tmp_path)

    assert saved["threshold_1_error_rate.png"] == ("Missed offload error rate", [0.5, None])
    assert saved["threshold_1_accuracy.png"][1] == [0.95, 0.95]
    assert (tmp_path / "threshold_1_error_rate.png").stat().st_size > 0
    assert not (tmp_path / "threshold_1_offload_rate.png").exists()
    assert not (tmp_path / "best_quality_by_threshold.png").exists()


def test_best_quality_plot_compares_thresholds_in_order_and_labels_winners(monkeypatch, tmp_path):
    from matplotlib.figure import Figure

    captured = {}
    savefig = Figure.savefig

    def capture_plot(figure, filename, **kwargs):
        if filename.name == "best_quality_by_threshold.png":
            ax = figure.axes[0]
            captured["thresholds"] = list(ax.lines[0].get_xdata())
            captured["accuracies"] = list(ax.lines[0].get_ydata())
            captured["qualities"] = [text.get_text() for text in ax.texts]
        savefig(figure, filename, **kwargs)

    monkeypatch.setattr(Figure, "savefig", capture_plot)
    runs = [{
        "threshold": threshold, "trace": [(0, 972)],
        "baseline_accuracies": {"edge_raw": 0.9, "cloud_raw": 0.97},
        "summary": {"quality": quality, "accuracy_all": accuracy,
                    "HI_decisions": 4, "missed_offloads": 1},
    } for threshold, quality, accuracy in [
        (0.9, "50", 0.94), (0.9, "raw", 0.96),
        (0.7, "50", 0.93), (0.7, "raw", 0.92),
        (0.8, "50", 0.95), (0.8, "raw", 0.95),
    ]]

    plot_results(runs, tmp_path)

    assert captured == {"thresholds": [0.7, 0.8, 0.9],
                        "accuracies": [0.93, 0.95, 0.96],
                        "qualities": ["Q50", "Q50", "raw"]}
    assert (tmp_path / "best_quality_by_threshold.png").stat().st_size > 0
    assert not (tmp_path / "decision_comparison.png").exists()


@pytest.mark.parametrize("thresholds", [[0.9], [0.9, 0.7]])
def test_algorithm_comparison_selects_best_quality_independently(monkeypatch, tmp_path, thresholds):
    from matplotlib.figure import Figure

    captured = {}
    savefig = Figure.savefig

    def capture_plot(figure, filename, **kwargs):
        ax = figure.axes[0]
        if filename.parent.name == "decision_2" and filename.name == "best_quality_by_threshold.png":
            captured["adaptive_xlabel"] = ax.get_xlabel()
        if filename.name == "decision_comparison.png":
            captured["xlabel"] = ax.get_xlabel()
            captured["limits"] = ax.get_ylim()
            captured["lines"] = [(line.get_label(), list(line.get_xdata()), list(line.get_ydata()))
                                 for line in ax.lines]
            captured["qualities"] = [text.get_text() for text in ax.texts]
        savefig(figure, filename, **kwargs)

    monkeypatch.setattr(Figure, "savefig", capture_plot)
    runs = [{
        "decision": decision, "threshold": threshold, "trace": [(0, 972)],
        "baseline_accuracies": {"edge_raw": 0.9, "cloud_raw": 0.97},
        "summary": {"quality": quality, "accuracy_all": accuracy,
                    "HI_decisions": 4, "missed_offloads": 1,
                    "threshold_max": 0.97 if decision == "linear" else None},
    } for decision, qualities in [
        ("fixed", [("50", 0.94), ("raw", 0.96)]),
        ("linear", [("50", 0.95), ("raw", 0.93)]),
    ] for threshold in thresholds for quality, accuracy in qualities]
    plot_results(runs, tmp_path)
    assert captured["lines"] == [
        ("fixed", sorted(thresholds), [0.96] * len(thresholds)),
        ("linear", sorted(thresholds), [0.95] * len(thresholds)),
    ]
    assert captured["qualities"] == ["raw"] * len(thresholds) + ["Q50"] * len(thresholds)
    assert captured["limits"] == pytest.approx((0.949, 0.961))
    assert "upper = 0.97" in captured["xlabel"]
    if len(thresholds) > 1:
        assert captured["adaptive_xlabel"] == "Adaptive lower bound (upper bound = 0.97)"
    assert (tmp_path / "decision_1" / "threshold_1_accuracy.png").is_file()
    assert (tmp_path / "decision_2" / "threshold_1_accuracy.png").is_file()


@pytest.mark.parametrize("accuracy,expected_limits", [
    (0.95, (0.949, 0.951)), (0.0, (0.0, 0.001)), (1.0, (0.999, 1.0)),
])
def test_comparison_axis_handles_equal_accuracies_and_probability_limits(
        monkeypatch, tmp_path, accuracy, expected_limits):
    from matplotlib.figure import Figure
    from components.plot_results import _plot_algorithm_comparison

    captured = []
    savefig = Figure.savefig

    def capture_plot(figure, filename, **kwargs):
        captured.append(figure.axes[0].get_ylim())
        savefig(figure, filename, **kwargs)

    monkeypatch.setattr(Figure, "savefig", capture_plot)
    run = {"threshold": 0.9, "summary": {"quality": "40", "accuracy_all": accuracy}}
    _plot_algorithm_comparison({"fixed": [run], "linear": [run]}, tmp_path)
    assert captured[0] == pytest.approx(expected_limits)


def test_firmware_airtime_and_partial_fragment():
    assert airtime_s(255) == pytest.approx(0.099904)
    assert airtime_s(11) == pytest.approx(0.010304)
    assert airtime_s(255, 12) == pytest.approx(1.927168)
    assert airtime_s(11, 12) == pytest.approx(0.247808)
    assert image_packets(245) == [255, 12, 53]


def test_softmax_and_inclusive_threshold():
    confidence = confidence_from_logits({"a": 1000.0, "b": 1000.0})
    state = DecisionState(0, 972, 972, 972, 0, "50")
    assert confidence == 0.5
    assert ThresholdDecision(0.5).decide({}, confidence, state)
    assert not ThresholdDecision(0.49).decide({}, confidence, state)


@pytest.mark.parametrize("policy_class", [LinearBudgetDecision, ExponentialBudgetDecision])
@pytest.mark.parametrize("upper", [0.97, 1.0])
def test_adaptive_thresholds_follow_remaining_budget_and_strict_confidence(policy_class, upper):
    policy = policy_class(0.60, threshold_max=upper)
    state = DecisionState(0, 1000, 600, 1000, 0, "50",
                          image_airtime_s=100, budget_capacity_s=1000)
    fraction = 0.5 if policy_class is LinearBudgetDecision else math.expm1(1.5) / math.expm1(3)
    expected = 0.60 + (upper - 0.60) * fraction
    assert policy.threshold_for(state) == pytest.approx(expected)
    threshold = policy.threshold_for(state)
    assert policy.decide({}, threshold - 0.0001, state)
    assert not policy.decide({}, threshold, state)
    assert policy.threshold_for(replace(state, available_budget_s=100)) == pytest.approx(0.60)
    assert policy.threshold_for(replace(state, available_budget_s=2000)) == pytest.approx(upper)
    assert not policy.decide({}, 0, replace(state, available_budget_s=99))
    assert not policy.decide({}, 0, replace(state, available_budget_s=-1))
    assert policy.decide({}, 0.59, replace(state, available_budget_s=100))
    assert not policy_class(0).decide({}, 0, replace(state, available_budget_s=100))


def test_exponential_adaptation_is_stable_for_small_and_large_curvature():
    state = DecisionState(0, 1000, 600, 1000, 0, "50",
                          image_airtime_s=100, budget_capacity_s=1000)
    assert ExponentialBudgetDecision(0.6, 1e-12).threshold_for(state) == pytest.approx(0.8)
    policy = ExponentialBudgetDecision(0.6, 1000)
    assert math.isfinite(policy.threshold_for(state))
    assert policy.threshold_for(replace(state, available_budget_s=100)) == pytest.approx(0.6)
    assert policy.threshold_for(replace(state, available_budget_s=1100)) == pytest.approx(1.0)


def test_adaptive_policy_rejects_invalid_bounds_curvature_and_budget_inputs():
    for policy_class in [LinearBudgetDecision, ExponentialBudgetDecision]:
        for minimum, maximum in [(-0.1, 1), (1, 1), (1.1, 1), (math.nan, 1),
                                 (0.97, 0.97), (0.98, 0.97), (0.6, 1.1),
                                 (0.6, math.nan), (0.6, math.inf)]:
            with pytest.raises(ValueError, match="lower bound"):
                policy_class(minimum, threshold_max=maximum)
    for curvature in [0, -1, math.inf]:
        with pytest.raises(ValueError, match="curvature"):
            ExponentialBudgetDecision(0.6, curvature)
    policy = LinearBudgetDecision(0.95)
    state = DecisionState(0, 1000, 600, 1000, 0, "50",
                          image_airtime_s=100, budget_capacity_s=1000)
    for changes in [{"image_airtime_s": None}, {"image_airtime_s": math.nan},
                    {"budget_capacity_s": 0}, {"available_budget_s": math.inf}]:
        with pytest.raises(ValueError):
            policy.decide({}, 0.5, replace(state, **changes))


def test_default_threshold_selects_a_quarter_of_the_source_dataset():
    source = DEFAULT_EDGE_RUN / "results" / "edge_raw.json"
    with source.open(encoding="utf-8") as file:
        rows = json.load(file)
    selected = sum(confidence_from_logits(row["scores"]) <= DEFAULT_THRESHOLD for row in rows)
    assert selected == math.ceil(len(rows) * 0.25)


def test_queued_images_classify_on_schedule(timings):
    edge, cloud = records(2)
    slow = Timings(**{**timings.__dict__, "fragment_overhead_s": 10.0})
    sim = Simulation(edge, cloud, "50", ThresholdDecision(0.5), slow, error_rate=0)
    rows, summary, _ = sim.run()
    assert [r["decision_time_s"] for r in rows] == [1.0, 6.0]
    assert rows[0]["result_time_s"] > rows[1]["decision_time_s"]
    assert rows[1]["result_time_s"] > rows[0]["result_time_s"]
    assert summary["offloaded"] == 2
    assert summary["accuracy_all"] == 1
    assert rows[1]["available_budget_at_decision_s"] < rows[1]["edge_budget_at_decision_s"]


def test_budget_fallback_waits_for_result_refill(timings):
    edge, cloud = records()
    sim = Simulation(edge, cloud, "50", ThresholdDecision(0.5), timings, error_rate=0)
    sim.edge_budget = Budget(balance=0)
    rows, summary, trace = sim.run()
    assert rows[0]["HI_decision"] and not rows[0]["offloaded"]
    assert rows[0]["error_message"] == "Insufficient LoRa budget for image"
    assert rows[0]["result_delivered"]
    assert rows[0]["result_time_s"] >= 60
    assert summary["missed_offloads"] == 1
    assert summary["accuracy_all"] == 0
    assert any(t == 60 and balance == pytest.approx(5.4) for t, balance in trace)


def test_loss_retries_use_airtime_and_fallback(monkeypatch, timings):
    edge, cloud = records()

    class Losses:
        def __init__(self, seed):
            self.values = iter([0.0, 0.0, 0.0, 0.0, 1.0, 1.0])

        def random(self):
            return next(self.values)

    monkeypatch.setattr("components.simulation.random.Random", Losses)
    sim = Simulation(edge, cloud, "50", ThresholdDecision(0.5), timings,
                     error_rate=0.5, max_retries=3)
    initial = sum(airtime_s(packet) for packet in image_packets(1))
    sim.edge_budget = Budget(balance=initial)
    rows, summary, trace = sim.run()
    row = rows[0]
    assert row["HI_decision"] and not row["offloaded"] and row["result_delivered"]
    assert row["error_message"] == "LoRa transmission failed due to packet loss"
    assert summary["retries"] == 3
    assert summary["edge_airtime_s"] == pytest.approx(4 * airtime_s(12) + airtime_s(19))
    assert min(balance for _, balance in trace) < 0
    assert row["result_time_s"] >= 60


def test_failed_result_is_excluded_from_delivered_accuracy(timings):
    edge, cloud = records()
    sim = Simulation(edge, cloud, "50", ThresholdDecision(0), timings,
                     error_rate=1, max_retries=1)
    rows, summary, _ = sim.run()
    assert not rows[0]["result_delivered"]
    assert "packet loss" in rows[0]["error_message"]
    assert summary["accuracy_delivered"] is None
    assert summary["accuracy_all"] == 0
    assert summary["retries"] == 1


def test_lost_ack_retries_and_charges_receiver_budget(monkeypatch, timings):
    edge, cloud = records()

    class Losses:
        def __init__(self, seed):
            self.values = iter([1.0, 0.0, 1.0, 1.0])

        def random(self):
            return next(self.values)

    monkeypatch.setattr("components.simulation.random.Random", Losses)
    sim = Simulation(edge, cloud, "50", ThresholdDecision(0), timings,
                     error_rate=0.5, max_retries=1)
    sim.receiver_budget = Budget(balance=0)
    rows, summary, _ = sim.run()
    assert rows[0]["result_delivered"]
    assert summary["retries"] == 1
    assert summary["edge_airtime_s"] == pytest.approx(2 * airtime_s(19))
    assert summary["receiver_airtime_s"] == pytest.approx(2 * airtime_s(11))
    assert summary["receiver_budget_final_s"] == pytest.approx(-2 * airtime_s(11))


def test_cli_accepts_policy_and_plotter_plugins(tmp_path):
    (tmp_path / "custom_policy.py").write_text(
        "class NeverOffload:\n"
        "    def __init__(self, threshold):\n"
        "        self.threshold = threshold\n"
        "    def decide(self, edge_record, confidence, state):\n"
        "        assert state.queue_length >= 0\n"
        "        return False\n",
        encoding="utf-8",
    )
    (tmp_path / "custom_plotter.py").write_text(
        "def plot_results(runs, output_dir):\n"
        "    assert len(runs) == 1\n"
        "    (output_dir / 'plugin_plot.txt').write_text('plotted')\n",
        encoding="utf-8",
    )
    output = tmp_path / "output"
    env = os.environ.copy()
    env["PYTHONPATH"] = str(tmp_path)
    script = Path(__file__).resolve().parents[1] / "run_experiment.py"
    subprocess.run([sys.executable, str(script), "--count", "2", "--error-rate", "0",
                    "--decision", "custom_policy:NeverOffload",
                    "--plotter", "custom_plotter", "--output", str(output)],
                   env=env, check=True, capture_output=True, text=True)
    directory = output / "results" / "threshold_1_quality_50"
    summary = json.loads((directory / "summary.json").read_text())
    assert summary["HI_decisions"] == 0
    assert (directory / "results.json").is_file()
    assert (directory / "budget.csv").is_file()
    assert (output / "config.json").is_file()
    assert (output / "summary.csv").is_file()
    assert json.loads((output / "config.json").read_text())["thresholds"] == [DEFAULT_THRESHOLD]
    assert not (output / "threshold_1_quality_50").exists()
    assert (output / "plugin_plot.txt").read_text() == "plotted"
    assert "No PNG plots were produced" in (output / "result.md").read_text()


@pytest.mark.parametrize("policy_name", ["LinearBudgetDecision", "ExponentialBudgetDecision"])
def test_adaptive_cli_defaults_and_lower_bound_sweeps(tmp_path, policy_name):
    script = Path(__file__).resolve().parents[1] / "run_experiment.py"
    default_output = tmp_path / "default"
    command = [sys.executable, str(script), "--count", "2", "--no-plots",
               "--decision", f"components.decisions:{policy_name}"]
    subprocess.run(command + ["--output", str(default_output)], check=True,
                   capture_output=True, text=True)
    default_config = json.loads((default_output / "config.json").read_text())
    assert default_config["adaptive_threshold_max"] == 1.0
    assert default_config["thresholds"] == [DEFAULT_THRESHOLD]

    output = tmp_path / "sweep"
    subprocess.run(command + ["--sweep", "--thresholds", "0.8", "0.95",
                             "--qualities", "50", "15",
                             "--curvature", "2", "--output", str(output)], check=True,
                   capture_output=True, text=True)
    config = json.loads((output / "config.json").read_text())
    assert config["adaptive_threshold_max"] == 1.0
    assert config["thresholds"] == [0.8, 0.95]
    if policy_name == "ExponentialBudgetDecision":
        assert config["curvature"] == 2
    for number, threshold in enumerate(config["thresholds"], 1):
        for quality in config["qualities"]:
            directory = output / "results" / f"threshold_{number}_quality_{quality}"
            summary = json.loads((directory / "summary.json").read_text())
            assert summary["threshold_min"] == threshold
            assert summary["threshold_max"] == 1.0
            assert summary["threshold"] == threshold
            rows = json.loads((directory / "results.json").read_text())
            assert all(row["image_airtime_at_decision_s"] > 0 for row in rows)
            assert summary["budget_fallbacks"] == 0

    invalid_output = tmp_path / "invalid"
    invalid = subprocess.run(command + ["--threshold-min", "0.9", "--threshold-max", "0.8",
                                        "--output", str(invalid_output)],
                             capture_output=True, text=True)
    assert invalid.returncode != 0
    assert "strictly less than --threshold-max" in invalid.stderr
    assert not invalid_output.exists()

    custom_output = tmp_path / "custom"
    subprocess.run(command + ["--threshold-min", "0.6", "--output", str(custom_output)],
                   check=True, capture_output=True, text=True)
    summary = json.loads((custom_output / "results" / "threshold_1_quality_50"
                          / "summary.json").read_text())
    assert summary["threshold_min"] == 0.6
    assert summary["threshold_max"] == 1.0


def test_multi_algorithm_cli_saves_all_combinations_and_validates_bounds(tmp_path):
    script = Path(__file__).resolve().parents[1] / "run_experiment.py"
    output = tmp_path / "comparison"
    decisions = ["components.decisions:ThresholdDecision", "components.decisions:LinearBudgetDecision",
                 "components.decisions:ExponentialBudgetDecision"]
    command = [sys.executable, str(script), "--count", "2", "--no-plots",
               "--decisions", *decisions, "--output", str(output)]
    result = subprocess.run(command + ["--sweep", "--thresholds", "0.9", "0.95",
                                      "--threshold-max", "0.97",
                                      "--qualities", "50", "15"], check=True,
                            capture_output=True, text=True)
    assert "0/12 (0.0%)" in result.stdout
    assert "12/12 (100.0%)" in result.stdout
    assert "Model 3/3: components.decisions:ExponentialBudgetDecision" in result.stdout
    assert "Threshold 2/2: 0.95" in result.stdout
    assert "Quality 2/2: 15" in result.stdout
    assert "\x1b[" not in result.stdout
    config = json.loads((output / "config.json").read_text())
    assert config["decisions"] == decisions
    assert config["adaptive_threshold_max"] == 0.97
    assert config["curvature"] == 3
    assert (output / "result.md").is_file()
    with (output / "summary.csv").open(newline="") as file:
        rows = list(csv.DictReader(file))
    assert len(rows) == 12
    assert {row["decision"] for row in rows} == set(decisions)
    for number, decision in enumerate(decisions, 1):
        report = (output / f"decision_{number}" / "result.md").read_text()
        assert decision in report
        assert "Plotting disabled." in report
        assert ("Exponential curvature" in report) == (number == 3)
        for threshold in [1, 2]:
            for quality in ["50", "15"]:
                folder = (output / "results" / f"decision_{number}"
                          / f"threshold_{threshold}_quality_{quality}")
                summary = json.loads((folder / "summary.json").read_text())
                assert summary["decision"] == decision
                assert summary["threshold_min"] == (summary["threshold"] if number > 1 else None)
                assert summary["threshold_max"] == (0.97 if number > 1 else None)

    default_output = tmp_path / "defaults"
    default_command = command[:-1] + [str(default_output)]
    subprocess.run(default_command, check=True, capture_output=True, text=True)
    assert json.loads((default_output / "config.json").read_text())["thresholds"] == [DEFAULT_THRESHOLD]

    invalid_output = tmp_path / "invalid"
    invalid_command = command[:-1] + [str(invalid_output), "--threshold", "-0.1"]
    invalid = subprocess.run(invalid_command, capture_output=True, text=True)
    assert invalid.returncode != 0
    assert "Thresholds must be between" in invalid.stderr
    assert not invalid_output.exists()


def test_json_config_runs_sweep_with_cli_overrides_and_relative_output(tmp_path):
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps({
        "sweep": True, "count": 2, "no_plots": True,
        "decisions": ["decisions:ThresholdDecision", "decisions:LinearBudgetDecision"],
        "thresholds": [0.9, 0.95], "threshold_max": 0.97,
        "qualities": [50, 15], "output": "configured-output",
    }), encoding="utf-8")
    script = Path(__file__).resolve().parents[1] / "run_experiment.py"
    subprocess.run([sys.executable, str(script), "--config", str(settings),
                    "--count", "1", "--thresholds", "0.96", "--threshold-max", "0.98"], check=True,
                   capture_output=True, text=True)
    output = tmp_path / "configured-output"
    config = json.loads((output / "config.json").read_text())
    assert config["count"] == 1
    assert config["thresholds"] == [0.96]
    assert config["adaptive_threshold_max"] == 0.98
    assert config["qualities"] == ["50", "15"]
    assert len(config["decisions"]) == 2
    assert config["plotter"] is None
    assert len(list((output / "results").glob("decision_*\\threshold_*"))) == 4

    override_output = tmp_path / "override-output"
    subprocess.run([sys.executable, str(script), "--config", str(settings),
                    "--decision", "decisions:ThresholdDecision",
                    "--thresholds", "1.0",
                    "--output", str(override_output)], check=True,
                   capture_output=True, text=True)
    config = json.loads((override_output / "config.json").read_text())
    assert config["decision"] == "components.decisions:ThresholdDecision"
    assert config["thresholds"] == [1.0]
    assert "adaptive_threshold_max" not in config
    assert "decisions" not in config
    assert (override_output / "results" / "threshold_1_quality_50").is_dir()

    settings.write_text(json.dumps({
        "decision": "decisions:ThresholdDecision", "count": 1, "no_plots": True,
    }), encoding="utf-8")
    multiple_output = tmp_path / "multiple"
    subprocess.run([sys.executable, str(script), "--config", str(settings),
                    "--decisions", "decisions:LinearBudgetDecision",
                    "decisions:ExponentialBudgetDecision", "--output", str(multiple_output)],
                   check=True, capture_output=True, text=True)
    config = json.loads((multiple_output / "config.json").read_text())
    assert config["thresholds"] == [DEFAULT_THRESHOLD]
    assert config["decisions"] == ["components.decisions:LinearBudgetDecision",
                                   "components.decisions:ExponentialBudgetDecision"]


def test_json_upper_bound_controls_both_adaptive_policies_in_spawned_workers(tmp_path):
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps({
        "decisions": ["decisions:LinearBudgetDecision", "decisions:ExponentialBudgetDecision"],
        "threshold_min": 0.6, "threshold_max": 0.7,
        "count": 8, "workers": 2, "no_plots": True,
    }))
    output = tmp_path / "output"
    script = Path(__file__).resolve().parents[1] / "run_experiment.py"
    subprocess.run([sys.executable, str(script), "--config", str(settings), "--output", str(output)],
                   check=True, capture_output=True, text=True)
    config = json.loads((output / "config.json").read_text())
    assert config["adaptive_threshold_max"] == 0.7
    for model, policy_class in enumerate([LinearBudgetDecision, ExponentialBudgetDecision], 1):
        rows = json.loads((output / "results" / f"decision_{model}" / "threshold_1_quality_50"
                           / "results.json").read_text())
        expected_policy = policy_class(0.6, threshold_max=0.7)
        default_policy = policy_class(0.6)
        differs_from_default = False
        for row in rows:
            state = DecisionState(
                0, 0, row["available_budget_at_decision_s"], 0, 0, "50",
                image_airtime_s=row["image_airtime_at_decision_s"])
            expected = expected_policy.decide(row["edge"], row["edge_confidence"], state)
            assert row["HI_decision"] == expected
            differs_from_default |= default_policy.decide(row["edge"], row["edge_confidence"], state) != expected
        assert differs_from_default


@pytest.mark.parametrize("maximum,thresholds,message", [
    (0.97, [0.97], "strictly less"),
    (0.97, [0.98], "strictly less"),
    (0.0, [0.6], "greater than 0 and at most 1"),
    (1.01, [0.6], "greater than 0 and at most 1"),
    ("nan", [0.6], "greater than 0 and at most 1"),
    ("inf", [0.6], "greater than 0 and at most 1"),
])
def test_json_invalid_adaptive_bounds_fail_before_creating_output(tmp_path, maximum, thresholds, message):
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps({
        "decisions": ["decisions:ExponentialBudgetDecision"],
        "sweep": True, "thresholds": thresholds, "threshold_max": maximum,
    }))
    output = tmp_path / "invalid"
    script = Path(__file__).resolve().parents[1] / "run_experiment.py"
    result = subprocess.run([sys.executable, str(script), "--config", str(settings),
                             "--output", str(output)], capture_output=True, text=True)
    assert result.returncode != 0
    assert message in result.stderr
    assert not output.exists()


@pytest.mark.parametrize("settings", [
    [], {"sweep": "false"}, {"no_plots": 1}, {"count": None},
    {"qualities": []}, {"count": {"value": 2}}, {"config": "nested.json"},
    {"threshold": 0.95, "threshold_min": 0.6},
])
def test_json_config_rejects_invalid_structure(tmp_path, settings):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps(settings), encoding="utf-8")
    with pytest.raises(ValueError):
        load_config_arguments(path)


@pytest.mark.parametrize("settings", [
    {"unknown_option": 1}, {"count": 1.5}, {"quality": "invalid"},
    {"decision": "decisions:ThresholdDecision", "decisions": ["decisions:LinearBudgetDecision"]},
])
def test_json_config_rejects_invalid_options_before_creating_output(tmp_path, settings):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps(settings), encoding="utf-8")
    output = tmp_path / "output"
    script = Path(__file__).resolve().parents[1] / "run_experiment.py"
    result = subprocess.run([sys.executable, str(script), "--config", str(path),
                             "--output", str(output)], capture_output=True, text=True)
    assert result.returncode != 0
    assert result.stderr
    assert not output.exists()


def test_cli_help_describes_config_and_adaptive_default():
    script = Path(__file__).resolve().parents[1] / "run_experiment.py"
    result = subprocess.run([sys.executable, str(script), "--help"], check=True,
                            capture_output=True, text=True)
    assert "--config" in result.stdout
    assert "25% offload threshold" in " ".join(result.stdout.split())


def test_baselines_come_from_selected_experiment_metrics(tmp_path):
    (tmp_path / "metrics.csv").write_text(
        "Variant,Accuracy\nedge_raw,0.875\ncloud_raw,0.975\ncloud_q50,0.9\n",
        encoding="utf-8",
    )
    assert baseline_accuracies(tmp_path) == {"edge_raw": 0.875, "cloud_raw": 0.975}
    (tmp_path / "metrics.csv").write_text("Variant,Accuracy\nedge_raw,0.875\n", encoding="utf-8")
    with pytest.raises(ValueError, match="cloud_raw"):
        baseline_accuracies(tmp_path)


def test_accuracy_plot_includes_experiment_baselines(tmp_path, monkeypatch):
    from matplotlib.figure import Figure
    from components.plot_results import plot_results

    captured = {}
    original_savefig = Figure.savefig

    def capture(self, path, *args, **kwargs):
        ax = self.axes[0]
        captured[path.name] = (ax.get_ylim(), [(line.get_label(), list(line.get_ydata()))
                                               for line in ax.lines])
        return original_savefig(self, path, *args, **kwargs)

    monkeypatch.setattr(Figure, "savefig", capture)
    runs = [{
        "threshold": 0.9, "trace": [(0, 972), (1, 971)],
        "summary": {"quality": "50", "accuracy_all": 0.93,
                    "HI_decisions": 5, "missed_offloads": 3},
        "baseline_accuracies": {"edge_raw": 0.875, "cloud_raw": 0.975},
    }]
    plot_results(runs, tmp_path)
    limits, lines = captured["threshold_1_accuracy.png"]
    assert limits == (0.8, 1.0)
    assert lines[1] == ("Mean edge accuracy (87.50%)", [0.875, 0.875])
    assert lines[2] == ("Mean cloud raw accuracy (97.50%)", [0.975, 0.975])
    assert len(captured["threshold_1_error_rate.png"][1]) == 1


def test_invalid_scores_are_rejected():
    with pytest.raises(ValueError):
        confidence_from_logits({"a": math.nan})


def test_image_memory_counts_active_and_waiting_images(timings):
    edge, cloud = records(3, size=501)
    sim = Simulation(edge, cloud, "50", ThresholdDecision(0.5), timings,
                     interval_s=0.01, error_rate=0, image_queue_bytes=1002)
    rows, summary, _ = sim.run()
    assert [row["offloaded"] for row in rows] == [True, True, False]
    assert rows[2]["HI_decision"]
    assert rows[2]["error_message"] == "Image queue memory exhausted"
    assert rows[2]["result_delivered"]
    assert summary["peak_image_queue_bytes"] == 1002
    assert summary["memory_fallbacks"] == 1
    assert summary["budget_fallbacks"] == 0
    assert summary["image_queue_final_bytes"] == 0


def test_full_result_batch_and_final_partial_batch(timings):
    edge, cloud = records(35)
    sim = Simulation(edge, cloud, "50", ThresholdDecision(0), timings,
                     interval_s=0.01, error_rate=0)
    rows, summary, _ = sim.run()
    assert summary["result_packets"] == 2
    assert [row["result_packet_count"] for row in rows] == [34] * 34 + [1]
    assert rows[0]["result_packet_bytes"] == 250
    assert rows[-1]["result_packet_bytes"] == 19
    assert rows[0]["result_time_s"] == rows[33]["result_time_s"]
    assert rows[0]["edge_result_transfer_start_s"] < rows[-1]["decision_time_s"]
    assert summary["result_queue_final_bytes"] == 0


def test_result_batches_preempt_images_only_between_packets(timings):
    edge, cloud = records(35, size=244 * 4)

    class FirstImageOnly:
        def decide(self, record, confidence, state):
            return record["image"] == "0"

    sim = Simulation(edge, cloud, "50", FirstImageOnly(), timings,
                     interval_s=0.005, error_rate=0)
    rows, summary, _ = sim.run()
    start = rows[0]["image_transfer_start_s"]
    batch_start = rows[1]["edge_result_transfer_start_s"]
    assert batch_start >= start + airtime_s(255) + timings.fragment_overhead_s
    assert rows[1]["result_time_s"] < rows[0]["image_transfer_end_s"]
    assert rows[0]["offloaded"]
    assert summary["result_packets"] == 1
    assert summary["peak_image_queue_bytes"] == 244 * 4


def test_result_memory_overflow_drops_new_result(timings):
    edge, cloud = records(3)
    sim = Simulation(edge, cloud, "50", ThresholdDecision(0), timings,
                     interval_s=0.01, error_rate=0, result_queue_bytes=26)
    rows, summary, _ = sim.run()
    assert [row["result_delivered"] for row in rows] == [True, True, False]
    assert rows[2]["error_message"] == "Result queue memory exhausted"
    assert summary["peak_result_queue_bytes"] == 26
    assert summary["dropped_results"] == 1
    assert summary["result_queue_final_bytes"] == 0
    assert summary["result_packets"] == 1


def test_failed_batch_marks_every_member_undelivered(timings):
    edge, cloud = records(3)
    sim = Simulation(edge, cloud, "50", ThresholdDecision(0), timings,
                     interval_s=0.01, error_rate=1, max_retries=1)
    rows, summary, _ = sim.run()
    assert summary["result_packets"] == 1
    assert summary["retries"] == 1
    assert summary["undelivered"] == 3
    assert summary["result_queue_final_bytes"] == 0
    assert all("packet loss" in row["error_message"] for row in rows)


def test_failed_image_releases_memory_before_result_fallback(timings):
    edge, cloud = records(1, size=501)
    sim = Simulation(edge, cloud, "50", ThresholdDecision(0.5), timings,
                     error_rate=1, max_retries=0, image_queue_bytes=501)
    rows, summary, _ = sim.run()
    assert rows[0]["offload_attempted"]
    assert not rows[0]["offloaded"]
    assert summary["image_queue_final_bytes"] == 0
    assert summary["result_queue_final_bytes"] == 0


def test_in_flight_batch_still_consumes_result_memory(timings):
    edge, cloud = records(35)
    sim = Simulation(edge, cloud, "50", ThresholdDecision(0), timings,
                     interval_s=0.01, error_rate=0, result_queue_bytes=250)
    rows, summary, _ = sim.run()
    assert all(row["result_delivered"] for row in rows[:34])
    assert not rows[34]["result_delivered"]
    assert rows[34]["error_message"] == "Result queue memory exhausted"
    assert summary["peak_result_queue_bytes"] == 250
    assert summary["dropped_results"] == 1


def test_decision_plugin_receives_queue_memory_state(timings):
    edge, cloud = records(2, size=501)
    states = []

    class ObserveMemory:
        def decide(self, record, confidence, state):
            states.append(state)
            return True

    sim = Simulation(edge, cloud, "50", ObserveMemory(), timings,
                     interval_s=0.01, error_rate=0, image_queue_bytes=501)
    sim.run()
    assert states[0].image_queue_bytes == 0
    assert states[1].image_queue_bytes == 501
    assert states[1].image_queue_capacity_bytes == 501
    assert states[1].result_queue_capacity_bytes == 102400
    expected_airtime = sum(airtime_s(size) for size in image_packets(501))
    assert all(state.image_airtime_s == pytest.approx(expected_airtime) for state in states)
    assert all(state.budget_capacity_s == 972 for state in states)


@pytest.mark.parametrize("policy_class", [LinearBudgetDecision, ExponentialBudgetDecision])
def test_adaptive_policy_uses_image_cost_and_unreserved_budget(timings, policy_class):
    edge, cloud = records(2, size=501)
    needed = sum(airtime_s(size) for size in image_packets(501))
    sim = Simulation(edge, cloud, "50", policy_class(0.95), timings,
                     interval_s=0.01, error_rate=0)
    sim.edge_budget = Budget(balance=needed * 1.5)
    rows, summary, _ = sim.run()
    assert rows[0]["HI_decision"]
    assert rows[1]["available_budget_at_decision_s"] < needed
    assert not rows[1]["HI_decision"]
    assert summary["offloaded"] == 1
    assert summary["budget_fallbacks"] == 0
