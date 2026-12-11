import json
import math
import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from decisions import DecisionState, ThresholdDecision
from hi_constants import DEFAULT_EDGE_RUN, DEFAULT_THRESHOLD
from hi_io import baseline_accuracies
from plot_results import plot_results
from simulation import Budget, Simulation, confidence_from_logits
from timing import Timings, airtime_s, image_packets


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

    monkeypatch.setattr("simulation.random.Random", Losses)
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

    monkeypatch.setattr("simulation.random.Random", Losses)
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
    summary = json.loads((output / "threshold_1_quality_50" / "summary.json").read_text())
    assert summary["HI_decisions"] == 0
    assert (output / "plugin_plot.txt").read_text() == "plotted"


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
    from plot_results import plot_results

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
