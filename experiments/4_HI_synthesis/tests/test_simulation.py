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

from components.decisions import (DecisionResult, DecisionState, ExponentialBudgetDecision, GreedyBudgetDecision,
                                 LinearBudgetDecision, ThresholdDecision)
from components.hi_constants import DEFAULT_THRESHOLD
from components.hi_io import baseline_accuracies, load_config_arguments, load_inputs
from components.plot_results import plot_results
from components.simulation import Budget, Simulation, confidence_from_probabilities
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
             "probabilities": {"cat": 0.5, "dog": 0.5}} for i in range(count)]
    cloud = {str(i): {"image": str(i), "true_label": "dog",
                      "prediction": "dog", "size_bytes": size} for i in range(count)}
    return edge, cloud


def test_custom_quality_policy_needs_no_expected_gain_calibration(timings):
    class CustomQualityPolicy:
        def decide(self, edge_record, confidence, state):
            quality = {"0": "15", "1": "50", "2": None}[edge_record["image"]]
            assert {candidate.quality for candidate in state.quality_candidates} == {"15", "50"}
            return DecisionResult(quality is not None, quality, {"selection_reason": quality or "edge"})

    edge, cloud = records(count=3, size=300)
    clouds = {
        "15": {image: {**row, "prediction": "cat", "size_bytes": 1} for image, row in cloud.items()},
        "50": cloud,
    }
    timings = replace(timings, encode_s={15: 0.1, 50: 0.1},
                      cloud_decode_s={"15": 0.1, "50": 0.1},
                      cloud_inference_s={"15": 0.1, "50": 0.1})
    rows, summary, _ = Simulation(
        edge, cloud, "adaptive", CustomQualityPolicy(), timings,
        interval_s=0.01, error_rate=0, cloud_variants=clouds).run()
    assert [row["quality"] for row in rows] == ["15", "50", None]
    assert [row["HI_decision"] for row in rows] == [True, True, False]
    assert [row["selection_reason"] for row in rows] == ["15", "50", "edge"]
    assert rows[0]["cloud"] == clouds["15"]["0"]
    assert rows[1]["cloud"] == clouds["50"]["1"]
    assert "cloud" not in rows[2]
    assert summary["offloaded"] == 2
    assert summary["correct"] == 1
    assert not any(key.startswith("estimated_") for row in rows for key in row)


@pytest.mark.parametrize("choice,message", [
    (DecisionResult(True, "unavailable"), "unavailable quality"),
    (DecisionResult(True, None), "must select a quality"),
    (DecisionResult(False, None, {"offloaded": True}), "diagnostics conflict"),
])
def test_invalid_policy_results_are_rejected(timings, choice, message):
    class InvalidPolicy:
        def decide(self, edge_record, confidence, state):
            return choice

    edge, cloud = records()
    with pytest.raises(ValueError, match=message):
        Simulation(edge, cloud, "50", InvalidPolicy(), timings).run()


def test_error_plot_uses_requested_offloads_and_leaves_no_decisions_undefined(monkeypatch, tmp_path, capsys):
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

    plot_results(runs, tmp_path, plot_mode="all")

    assert saved["threshold_1_error_rate.png"] == ("Missed offload error rate", [0.5, None])
    assert saved["threshold_1_accuracy.png"][1] == [0.95, 0.95]
    assert (tmp_path / "threshold_1_error_rate.png").stat().st_size > 0
    assert not (tmp_path / "threshold_1_offload_rate.png").exists()
    assert not (tmp_path / "best_quality_by_threshold.png").exists()
    assert "3/3 (100.0%)" in capsys.readouterr().out


def test_plot_save_failure_does_not_increment_progress_or_report_completion(monkeypatch, tmp_path, capsys):
    from matplotlib.figure import Figure
    import matplotlib.pyplot as plt

    savefig = Figure.savefig

    def fail_accuracy(figure, path, **kwargs):
        if path.name.endswith("_accuracy.png"):
            raise OSError("Intentional plot save failure")
        savefig(figure, path, **kwargs)

    monkeypatch.setattr(Figure, "savefig", fail_accuracy)
    runs = [{
        "threshold": 0.9, "trace": [(0, 972)],
        "baseline_accuracies": {"edge_raw": 0.88, "cloud_raw": 0.97},
        "summary": {"quality": "50", "accuracy_all": 0.95,
                    "HI_decisions": 1, "missed_offloads": 0},
    }]
    with pytest.raises(OSError, match="Intentional plot save failure"):
        plot_results(runs, tmp_path, plot_mode="all")
    text = capsys.readouterr().out
    assert "1/3 (33.3%)" in text
    assert "2/3" not in text
    assert "100.0%" not in text
    assert (tmp_path / "threshold_1_budget.png").exists()
    assert not (tmp_path / "threshold_1_accuracy.png").exists()
    assert not plt.get_fignums()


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

    plot_results(runs, tmp_path, plot_mode="all")

    assert captured == {"thresholds": [0.7, 0.8, 0.9],
                        "accuracies": [0.93, 0.95, 0.96],
                        "qualities": ["Q50", "Q50", "raw"]}
    assert (tmp_path / "best_quality_by_threshold.png").stat().st_size > 0
    assert not (tmp_path / "decision_comparison.png").exists()


@pytest.mark.parametrize("thresholds", [[0.9], [0.9, 0.7]])
def test_algorithm_comparison_selects_best_result_at_each_threshold(monkeypatch, tmp_path, thresholds, capsys):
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
    plot_results(runs, tmp_path, plot_mode="all")
    assert captured["lines"] == [
        ("fixed", sorted(thresholds), [0.96] * len(thresholds)),
        ("linear", sorted(thresholds), [0.95] * len(thresholds)),
    ]
    assert captured["limits"] == pytest.approx((0.949, 0.961))
    assert captured["xlabel"] == "Threshold (lower bound for adaptive policies)"
    if len(thresholds) > 1:
        assert captured["adaptive_xlabel"] == "Adaptive lower bound (upper bound = 0.97)"
    assert (tmp_path / "decision_1" / "threshold_1_accuracy.png").is_file()
    assert (tmp_path / "decision_2" / "threshold_1_accuracy.png").is_file()
    count = len(list(tmp_path.rglob("*.png")))
    assert f"{count}/{count} (100.0%)" in capsys.readouterr().out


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


def test_custom_radio_charges_images_results_acks_and_reserves_correct_airtime(timings):
    edge, cloud = records(count=2, size=300)
    edge[1]["probabilities"] = {"cat": 1.0, "dog": 0.0}
    sim = Simulation(
        edge, cloud, "50", ThresholdDecision(0.5), timings, interval_s=0.01, error_rate=0,
        spreading_factor=9, bandwidth_hz=125000, coding_rate=6, preamble_symbols=12,
        duty_cycle_percent=2.5, duty_window_s=600, initial_budget_s=3)
    rows, summary, _ = sim.run()
    image_airtime = sum(sim.radio.airtime_s(size) for size in image_packets(300))
    result_airtime = sim.radio.airtime_s(19)
    assert summary["offloaded"] == 1
    assert summary["delivered"] == 2
    assert [row["decision_threshold"] for row in rows] == [0.5, 0.5]
    assert rows[0]["image_airtime_at_decision_s"] == pytest.approx(image_airtime)
    assert rows[1]["available_budget_at_decision_s"] == pytest.approx(3 - image_airtime)
    assert summary["edge_airtime_s"] == pytest.approx(image_airtime + result_airtime)
    assert summary["receiver_airtime_s"] == pytest.approx(4 * sim.radio.airtime_s(11))
    assert summary["edge_budget_final_s"] == pytest.approx(3 - image_airtime - result_airtime)


def test_custom_duty_budget_starts_empty_refills_and_caps_at_configured_capacity(timings):
    states = []

    class ObserveBudget:
        def decide(self, edge_record, confidence, state):
            states.append(state)
            return False

    edge, cloud = records()
    sim = Simulation(edge, cloud, "50", ObserveBudget(), timings, error_rate=0,
                     duty_cycle_percent=2.5, duty_window_s=600, initial_budget_s=0)
    assert sim.edge_budget.next_time(0, 1.6) == 120
    rows, summary, _ = sim.run()
    assert states[0].budget_capacity_s == 15
    assert states[0].available_budget_s == states[0].receiver_budget_s == 0
    assert rows[0]["edge_result_transfer_start_s"] == 60
    assert summary["edge_budget_final_s"] == pytest.approx(1.5 - airtime_s(19))
    assert summary["receiver_budget_final_s"] == pytest.approx(1.5 - airtime_s(11))
    sim.edge_budget.update(6000)
    assert sim.edge_budget.balance == 15
    full = Simulation(edge, cloud, "50", ObserveBudget(), timings,
                      duty_cycle_percent=2.5, duty_window_s=600)
    assert full.edge_budget.balance == full.receiver_budget.balance == 15


@pytest.mark.parametrize("policy_class", [LinearBudgetDecision, ExponentialBudgetDecision])
def test_adaptive_policies_normalize_against_custom_duty_capacity(timings, policy_class):
    edge, cloud = records()
    edge[0]["probabilities"] = {"cat": 0.8, "dog": 0.2}
    sim = Simulation(edge, cloud, "50", policy_class(0.6, threshold_max=0.97), timings,
                     error_rate=0, duty_cycle_percent=2.5, duty_window_s=600)
    rows, summary, _ = sim.run()
    assert rows[0]["edge_confidence"] == pytest.approx(0.8)
    assert rows[0]["HI_decision"]
    assert summary["offloaded"] == 1
    score = (15 - rows[0]["image_airtime_at_decision_s"]) / 15
    adaptation = score if policy_class is LinearBudgetDecision else math.expm1(3 * score) / math.expm1(3)
    assert rows[0]["decision_threshold"] == pytest.approx(0.6 + (0.97 - 0.6) * adaptation)


def test_probabilities_and_inclusive_threshold():
    confidence = confidence_from_probabilities({"a": 0.5, "b": 0.5})
    state = DecisionState(0, 972, 972, 972, 0, "50")
    assert confidence == 0.5
    assert ThresholdDecision(0.5).decide({}, confidence, state)
    assert not ThresholdDecision(0.49).decide({}, confidence, state)


@pytest.mark.parametrize("available,confidence,expected", [
    (10, 1.0, True), (9.99, 0.0, False), (10.01, 0.0, True),
    (0, 1.0, False), (-1, 0.5, False),
])
def test_greedy_requires_full_unreserved_image_budget_not_low_confidence(available, confidence, expected):
    state = DecisionState(0, 1000, available, 1000, 0, "50", image_airtime_s=10)
    assert GreedyBudgetDecision().decide({}, confidence, state) is expected


@pytest.mark.parametrize("changes", [
    {"image_airtime_s": None}, {"image_airtime_s": float("nan")},
    {"image_airtime_s": -1}, {"available_budget_s": float("inf")},
])
def test_greedy_rejects_missing_or_invalid_image_budget(changes):
    state = DecisionState(0, 1000, 1000, 1000, 0, "50", image_airtime_s=10)
    with pytest.raises(ValueError, match="finite"):
        GreedyBudgetDecision().decide({}, 1.0, replace(state, **changes))


def test_greedy_offloads_high_confidence_and_does_not_spend_reserved_budget_twice(timings):
    edge, cloud = records(count=2, size=300)
    for record in edge:
        record["probabilities"] = {"cat": 1.0, "dog": 0.0}
    needed = sum(airtime_s(size) for size in image_packets(300))
    sim = Simulation(edge, cloud, "50", GreedyBudgetDecision(), timings,
                     interval_s=0.01, error_rate=0, initial_budget_s=needed)
    rows, summary, _ = sim.run()
    assert [row["edge_confidence"] for row in rows] == [1, 1]
    assert [row["HI_decision"] for row in rows] == [True, False]
    assert rows[1]["edge_budget_at_decision_s"] == pytest.approx(needed)
    assert rows[1]["available_budget_at_decision_s"] == pytest.approx(0)
    assert all(row["decision_threshold"] is None for row in rows)
    assert summary["offloaded"] == 1
    assert summary["delivered"] == 2
    assert summary["budget_fallbacks"] == 0


@pytest.mark.parametrize("policy_class", [LinearBudgetDecision, ExponentialBudgetDecision])
@pytest.mark.parametrize("upper", [0.97, 1.0])
def test_adaptive_thresholds_follow_remaining_budget_and_inclusive_confidence(policy_class, upper):
    policy = policy_class(0.60, threshold_max=upper)
    state = DecisionState(0, 1000, 600, 1000, 0, "50",
                          image_airtime_s=100, budget_capacity_s=1000)
    fraction = 0.5 if policy_class is LinearBudgetDecision else math.expm1(1.5) / math.expm1(3)
    expected = 0.60 + (upper - 0.60) * fraction
    assert policy.threshold_for(state) == pytest.approx(expected)
    threshold = policy.threshold_for(state)
    assert policy.decide({}, threshold - 0.0001, state)
    assert policy.decide({}, threshold, state)
    assert not policy.decide({}, threshold + 0.0001, state)
    assert policy.threshold_for(replace(state, available_budget_s=100)) == pytest.approx(0.60)
    assert policy.threshold_for(replace(state, available_budget_s=2000)) == pytest.approx(upper)
    assert not policy.decide({}, 0, replace(state, available_budget_s=99))
    assert not policy.decide({}, 0, replace(state, available_budget_s=-1))
    assert policy.decide({}, 0.59, replace(state, available_budget_s=100))
    assert policy.decide({}, 0.60, replace(state, available_budget_s=100))
    assert policy_class(0).decide({}, 0, replace(state, available_budget_s=100))
    assert policy.decide({}, upper, replace(state, available_budget_s=2000))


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


def test_device_confidence_is_not_softmaxed_again(timings):
    edge, cloud = records()
    edge[0]["probabilities"] = {"cat": 0.9, "dog": 0.1}
    edge[0]["scores"] = {"cat": 0.9, "dog": 0.1}
    rows, _, _ = Simulation(edge, cloud, "50", ThresholdDecision(0.8), timings, error_rate=0).run()
    assert rows[0]["edge_confidence"] == pytest.approx(0.9)
    assert not rows[0]["HI_decision"]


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


def test_cli_accepts_policy_and_plotter_plugins(tmp_path, hi_source):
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
    subprocess.run([sys.executable, str(script), "--source", str(hi_source), "--count", "2", "--error-rate", "0",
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
def test_adaptive_cli_defaults_and_lower_bound_sweeps(tmp_path, policy_name, hi_source):
    script = Path(__file__).resolve().parents[1] / "run_experiment.py"
    default_output = tmp_path / "default"
    command = [sys.executable, str(script), "--source", str(hi_source), "--count", "2", "--no-plots",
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


def test_multi_algorithm_cli_saves_all_combinations_and_validates_bounds(tmp_path, hi_source):
    script = Path(__file__).resolve().parents[1] / "run_experiment.py"
    output = tmp_path / "comparison"
    decisions = ["components.decisions:ThresholdDecision", "components.decisions:LinearBudgetDecision",
                 "components.decisions:ExponentialBudgetDecision"]
    command = [sys.executable, str(script), "--source", str(hi_source), "--count", "2", "--no-plots",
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
    assert "Plots [" not in result.stdout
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


def test_json_config_runs_sweep_with_cli_overrides_and_relative_output(tmp_path, hi_source):
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps({
        "sweep": True, "count": 2, "no_plots": True,
        "decisions": ["decisions:ThresholdDecision", "decisions:LinearBudgetDecision"],
        "thresholds": [0.9, 0.95], "threshold_max": 0.97,
        "qualities": [50, 15], "output": "configured-output",
    }), encoding="utf-8")
    script = Path(__file__).resolve().parents[1] / "run_experiment.py"
    subprocess.run([sys.executable, str(script), "--source", str(hi_source), "--config", str(settings),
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
    subprocess.run([sys.executable, str(script), "--source", str(hi_source), "--config", str(settings),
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
    subprocess.run([sys.executable, str(script), "--source", str(hi_source), "--config", str(settings),
                    "--decisions", "decisions:LinearBudgetDecision",
                    "decisions:ExponentialBudgetDecision", "--output", str(multiple_output)],
                   check=True, capture_output=True, text=True)
    config = json.loads((multiple_output / "config.json").read_text())
    assert config["thresholds"] == [DEFAULT_THRESHOLD]
    assert config["decisions"] == ["components.decisions:LinearBudgetDecision",
                                   "components.decisions:ExponentialBudgetDecision"]


def test_json_upper_bound_controls_both_adaptive_policies_in_spawned_workers(tmp_path, hi_source):
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps({
        "decisions": ["decisions:LinearBudgetDecision", "decisions:ExponentialBudgetDecision"],
        "threshold_min": 0.6, "threshold_max": 0.7,
        "count": 8, "workers": 2, "no_plots": True,
    }))
    output = tmp_path / "output"
    script = Path(__file__).resolve().parents[1] / "run_experiment.py"
    subprocess.run([sys.executable, str(script), "--source", str(hi_source), "--config", str(settings), "--output", str(output)],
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
    assert str(DEFAULT_THRESHOLD) in result.stdout
    assert "--source" in result.stdout


def test_cli_requires_explicit_source(tmp_path):
    script = Path(__file__).resolve().parents[1] / "run_experiment.py"
    result = subprocess.run([sys.executable, str(script), "--no-plots", "--output", str(tmp_path / "out")],
                            capture_output=True, text=True)
    assert result.returncode != 0
    assert "--source" in result.stderr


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
    plot_results(runs, tmp_path, plot_mode="all")
    limits, lines = captured["threshold_1_accuracy.png"]
    assert limits == (0.8, 1.0)
    assert lines[1] == ("Mean edge accuracy (87.50%)", [0.875, 0.875])
    assert lines[2] == ("Mean cloud raw accuracy (97.50%)", [0.975, 0.975])
    assert len(captured["threshold_1_error_rate.png"][1]) == 1


@pytest.mark.parametrize("probabilities", [None, {}, {"a": math.nan}, {"a": 0.5},
                                           {"a": -0.1, "b": 1.1}])
def test_invalid_probabilities_are_rejected(probabilities):
    with pytest.raises(ValueError, match="probabilities"):
        confidence_from_probabilities(probabilities)


def test_desktop_scores_without_device_probabilities_are_rejected(timings):
    edge, cloud = records()
    edge[0] = {**edge[0], "scores": {"cat": 10.0, "dog": 0.0}}
    del edge[0]["probabilities"]
    with pytest.raises(ValueError, match="class probabilities"):
        Simulation(edge, cloud, "50", ThresholdDecision(0.5), timings).run()


@pytest.mark.parametrize("probabilities", [None, {"cat": 0.3}])
def test_source_rejects_missing_or_invalid_probabilities(tmp_path, monkeypatch, timings, probabilities):
    results = tmp_path / "results"
    results.mkdir()
    row = {"image": "image", "scores": {"cat": 0.9}}
    if probabilities is not None:
        row["probabilities"] = probabilities
    (results / "edge_raw.json").write_text(json.dumps([row]), encoding="utf-8")
    monkeypatch.setattr("components.hi_io.load_timings", lambda _: timings)
    with pytest.raises(ValueError, match="probabilities"):
        load_inputs(tmp_path, [], [], None, 42, False)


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
