import json
import re
import sys
from pathlib import Path
from urllib.parse import unquote

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from components.reporting import write_reports


def saved_sweep(output, multiple=True, plotted=True):
    decisions = ["components.decisions:ThresholdDecision"]
    if multiple:
        decisions.append("components.decisions:LinearBudgetDecision")
    config = {
        "thresholds": [0.9, 0.7], "qualities": ["raw", "50"], "count": 100,
        "seed": 42, "classification_interval_s": 5, "error_rate": 0.02,
        "max_retries": 3, "image_queue_bytes": 1048576, "result_queue_bytes": 102400,
        "source": "prediction source", "plotter": "components.plot_results" if plotted else None,
        "baseline_accuracies": {"edge_raw": 0.88, "cloud_raw": 0.97},
        "spreading_factor": 7, "bandwidth_hz": 500000, "coding_rate": 5, "preamble_symbols": 8,
        "duty_cycle_percent": 9, "duty_window_s": 10800, "initial_budget_s": 972,
        "budget_capacity_s": 972, "budget_refill_s": 5.4, "budget_refill_period_s": 60,
    }
    if multiple:
        config["decisions"] = decisions
    else:
        config["decision"] = decisions[0]
    output.mkdir()
    (output / "config.json").write_text(json.dumps(config))
    (output / "summary.csv").touch()
    runs = []
    for model, decision in enumerate(decisions, 1):
        scores = [0.8, 0.9, 0.9, 0.9] if model == 1 else [0.95, 0.9, 0.95, 0.95]
        for number, (threshold, quality) in enumerate(
                (t, q) for t in config["thresholds"] for q in config["qualities"]):
            summary = {
                "quality": quality, "accuracy_all": scores[number],
                "classifications": 100, "correct": round(scores[number] * 100),
                "threshold": threshold, "threshold_min": threshold if model > 1 else None,
                "threshold_max": 0.97 if model > 1 else None,
                "delivered": 99, "undelivered": 1, "offloaded": 25, "HI_decisions": 30,
                "missed_offloads": 5, "budget_fallbacks": 2, "memory_fallbacks": 1,
                "failed_image_transfers": 2, "dropped_results": 1, "edge_airtime_s": 123.45,
                "mean_delivered_latency_s": 6.78, "max_delivered_latency_s": 12.34,
                "peak_image_queue_bytes": 3456, "peak_result_queue_bytes": 123,
            }
            records = output / "results"
            if multiple:
                records = records / f"decision_{model}"
            records = records / f"threshold_{config['thresholds'].index(threshold) + 1}_quality_{quality}"
            records.mkdir(parents=True)
            (records / "summary.json").write_text(json.dumps(summary))
            runs.append({"decision": decision, "threshold": threshold, "summary": summary})
        if plotted:
            plot_directory = output / f"decision_{model}" if multiple else output
            plot_directory.mkdir(exist_ok=True)
            (plot_directory / "accuracy plot.png").touch()
    if plotted and multiple:
        (output / "decision_comparison.png").touch()
    return runs, config


def assert_links_exist(report):
    for target in re.findall(r"\[[^\]]+\]\(([^)]+)\)", report.read_text()):
        assert (report.parent / unquote(target)).exists(), (report, target)


def test_reports_select_winners_ties_and_resolve_links_in_unsorted_sweeps(tmp_path):
    output = tmp_path / "output with spaces"
    runs, config = saved_sweep(output)
    write_reports(runs, config, output)

    comparison = (output / "result.md").read_text()
    fixed = (output / "decision_1" / "result.md").read_text()
    adaptive = (output / "decision_2" / "result.md").read_text()
    assert "| `components.decisions:ThresholdDecision` | 0.9 | 50 | 90.000%" in comparison
    assert "| `components.decisions:LinearBudgetDecision` | [0.9, 0.97] | raw | 95.000%" in comparison
    assert "Adaptive upper bound: 0.97." in comparison
    assert "Adaptive upper bound:" not in fixed
    assert "Configurations at this accuracy: **3**" in comparison
    assert "Representative TX airtime: 123.45 s" in comparison
    assert "mean/max delivered latency: 6.78 / 12.34 s" in comparison
    assert "budget 2, image memory 1, failed image transfers 2; dropped results: 1" in fixed
    assert "| `components.decisions:ThresholdDecision` | 0.7 | raw | 90.000%" in fixed
    assert "| `components.decisions:ThresholdDecision` | 0.9 | 50 | 90.000%" in fixed
    assert "threshold_2_quality_raw/summary.json" in fixed
    assert "threshold_1_quality_50/summary.json" in fixed
    assert "[0.7, 0.97] | raw | 95.000%" in adaptive
    assert "accuracy%20plot.png" in fixed
    assert "decision_comparison.png" in comparison
    assert "decision_comparison.png" not in adaptive
    assert "Full-source edge/raw-cloud references: 88.000% / 97.000%" in fixed
    for report in output.rglob("result.md"):
        assert_links_exist(report)


@pytest.mark.parametrize("plotter", [None, "custom_plotter"])
def test_single_model_all_undelivered_and_missing_plots_have_no_broken_links(tmp_path, plotter):
    output = tmp_path / "single"
    runs, config = saved_sweep(output, multiple=False, plotted=False)
    config["plotter"] = plotter
    for run in runs:
        run["summary"].update(
            accuracy_all=0.0, correct=0, delivered=0, undelivered=100,
            mean_delivered_latency_s=None, max_delivered_latency_s=None)

    write_reports(runs, config, output)

    report = output / "result.md"
    content = report.read_text()
    assert "Highest accuracy: **0.000%** (0/100 correct)" in content
    assert "mean/max delivered latency: N/A / N/A s" in content
    assert "Undelivered results per configuration across this report: 100-100" in content
    expected = "Plotting disabled." if plotter is None else "No PNG plots were produced"
    assert expected in content
    assert ".png)" not in content
    assert not (output / "decision_1").exists()
    assert_links_exist(report)
