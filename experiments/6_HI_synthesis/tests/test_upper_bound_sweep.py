import csv
import json
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from components.plot_results import plot_results


SCRIPT = Path(__file__).resolve().parents[1] / "run_experiment.py"
FIXED = "components.decisions:ThresholdDecision"
LINEAR = "components.decisions:LinearBudgetDecision"
EXPONENTIAL = "components.decisions:ExponentialBudgetDecision"
GREEDY = "components.decisions:GreedyBudgetDecision"


def assert_report_links(output):
    for report in output.rglob("result.md"):
        for target in re.findall(r"\[[^\]]+\]\(([^)]+)\)", report.read_text()):
            assert (report.parent / unquote(target)).exists(), (report, target)


def test_greedy_mixed_sweep_runs_once_per_quality_and_gets_budget_only_reports(tmp_path):
    output = tmp_path / "mixed"
    result = subprocess.run([
        sys.executable, str(SCRIPT), "--sweep", "--count", "2", "--workers", "2",
        "--decisions", FIXED, GREEDY, LINEAR, "--thresholds", "0.6", "0.9",
        "--threshold-max", "0.8", "0.97", "--qualities", "50", "15", "--output", str(output),
    ], check=True, capture_output=True, text=True, timeout=60)
    with (output / "summary.csv").open(newline="") as file:
        rows = list(csv.DictReader(file))
    greedy = [row for row in rows if row["decision"] == GREEDY]
    assert len(rows) == 12
    assert [row["quality"] for row in greedy] == ["50", "15"]
    assert all(row["threshold"] == row["threshold_min"] == row["threshold_max"] == "" for row in greedy)
    directory = output / "results" / "decision_2"
    assert {path.name for path in directory.iterdir()} == {"quality_50", "quality_15"}
    assert "Threshold: N/A (greedy)" in result.stdout
    assert "12/12 (100.0%)" in result.stdout
    assert "6/6 (100.0%)" in result.stdout
    assert len(list(output.rglob("*.png"))) == 6
    assert (output / "accuracy_by_algorithm_threshold_boxplot.png").exists()
    assert (output / "decision_2" / "accuracy_by_quality.png").exists()
    assert (output / "thresholds_over_time_best_runs.png").exists()
    assert "N/A (budget only)" in (output / "decision_2" / "result.md").read_text()
    assert_report_links(output)


def test_single_greedy_run_supports_all_plots_without_a_threshold(tmp_path):
    output = tmp_path / "greedy"
    result = subprocess.run([
        sys.executable, str(SCRIPT), "--decision", GREEDY, "--count", "1",
        "--plot-mode", "all", "--output", str(output),
    ], check=True, capture_output=True, text=True, timeout=60)
    assert {path.name for path in output.glob("*.png")} == {
        "greedy_budget.png", "greedy_accuracy.png", "greedy_error_rate.png",
        "thresholds_over_time_best_runs.png",
    }
    assert "4/4 (100.0%)" in result.stdout
    assert_report_links(output)


def test_json_sweep_schedules_exact_valid_pairs_and_keeps_fixed_runs_unique(tmp_path):
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps({
        "sweep": True, "decisions": [FIXED, LINEAR, EXPONENTIAL],
        "thresholds": [0.9, 0.6, 1.0], "threshold_max": [0.97, 0.5, 0.8],
        "qualities": [50, 15], "count": 2, "workers": 2, "no_plots": True,
    }))
    output = tmp_path / "results"
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--config", str(settings), "--output", str(output)],
        check=True, capture_output=True, text=True, timeout=60)
    with (output / "summary.csv").open(newline="") as file:
        rows = list(csv.DictReader(file))
    actual = [
        (row["decision"], float(row["threshold"]),
         float(row["threshold_max"]) if row["threshold_max"] else None, row["quality"])
        for row in rows
    ]
    expected = [
        (decision, lower, upper, quality)
        for decision in [FIXED, LINEAR, EXPONENTIAL]
        for upper in ([None] if decision == FIXED else [0.97, 0.5, 0.8])
        for lower in [0.9, 0.6, 1.0]
        if upper is None or lower < upper
        for quality in ["50", "15"]
    ]
    assert actual == expected
    assert len(actual) == len(set(actual)) == 18
    assert "18/18 (100.0%)" in result.stdout
    assert "Skipping 24 adaptive configurations where min >= max" in result.stdout
    assert "Upper 3/3: 0.8" in result.stdout
    config = json.loads((output / "config.json").read_text())
    assert config["adaptive_threshold_max"] == [0.97, 0.5, 0.8]
    for index, decision in enumerate([FIXED, LINEAR, EXPONENTIAL], 1):
        model = output / "results" / f"decision_{index}"
        if decision == FIXED:
            assert not list(model.glob("upper_*"))
            assert len(list(model.glob("threshold_*"))) == 6
        else:
            assert {path.name for path in model.glob("upper_*")} == {"upper_1", "upper_3"}
            assert len(list(model.rglob("summary.json"))) == 6
            report = (output / f"decision_{index}" / "result.md").read_text()
            assert report.count(f"| `{decision}` |") == 3
            assert "[0.6, 0.8]" in report
            assert "[0.9, 0.97]" in report
    assert_report_links(output)


def test_models_without_valid_pairs_do_not_shift_output_indices_or_break_comparison(tmp_path):
    output = tmp_path / "output"
    result = subprocess.run([
        sys.executable, str(SCRIPT), "--sweep", "--count", "1", "--workers", "1",
        "--decisions", LINEAR, FIXED, EXPONENTIAL, "--thresholds", "0.9",
        "--threshold-max", "0.7", "0.8", "--qualities", "50", "--output", str(output),
    ], check=True, capture_output=True, text=True, timeout=60)
    assert "1/1 (100.0%)" in result.stdout
    assert f"Skipping {LINEAR}: no lower/upper pairs" in result.stdout
    assert f"Skipping {EXPONENTIAL}: no lower/upper pairs" in result.stdout
    assert (output / "decision_2" / "threshold_1_accuracy.png").exists()
    assert (output / "decision_2" / "result.md").exists()
    assert (output / "decision_comparison.png").exists()
    assert not (output / "decision_1").exists()
    assert not (output / "decision_3").exists()
    assert "No valid adaptive bound pairs for:" in (output / "result.md").read_text()
    assert_report_links(output)


@pytest.mark.parametrize("options,message", [
    (["--sweep", "--thresholds", "0.9", "1", "--threshold-max", "0.7", "0.8"],
     "No valid adaptive configurations"),
    (["--threshold-max", "0.95", "0.97"], "require --sweep"),
    (["--sweep", "--thresholds", "0.6", "--threshold-max", "0.97", "nan"], "finite numbers"),
    (["--sweep", "--thresholds", "0.6", "--threshold-max", "0.97", "0.97"], "Duplicate"),
])
def test_invalid_or_empty_upper_sweeps_fail_before_creating_output(tmp_path, options, message):
    output = tmp_path / "invalid"
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--decision", LINEAR, "--output", str(output), *options],
        capture_output=True, text=True, timeout=30)
    assert result.returncode != 0
    assert message in result.stderr
    assert not output.exists()


def test_multi_upper_plots_keep_distinct_curves_and_nested_paths(monkeypatch, tmp_path, capsys):
    from matplotlib.figure import Figure

    captured = {}
    savefig = Figure.savefig

    def capture(figure, path, **kwargs):
        if path.name in ("best_quality_by_threshold.png", "decision_comparison.png"):
            captured[path.relative_to(tmp_path).as_posix()] = [
                (line.get_label(), list(line.get_xdata()), list(line.get_ydata()))
                for line in figure.axes[0].lines
            ]
        savefig(figure, path, **kwargs)

    monkeypatch.setattr(Figure, "savefig", capture)
    runs = [{
        "decision": LINEAR, "threshold": lower, "trace": [(0, 972)],
        "upper_count": 3, "upper_index": index,
        "baseline_accuracies": {"edge_raw": 0.88, "cloud_raw": 0.97},
        "summary": {"quality": "50", "accuracy_all": accuracy,
                    "HI_decisions": 1, "missed_offloads": 0, "threshold_max": upper},
    } for index, upper, lower, accuracy in [
        (1, 0.97, 0.6, 0.94), (1, 0.97, 0.9, 0.96), (3, 0.8, 0.6, 0.93),
    ]]
    plot_results(runs, tmp_path, plot_mode="all")
    assert captured["best_quality_by_threshold.png"] == [
        ("Upper 0.97", [0.6, 0.9], [0.94, 0.96]),
        ("Upper 0.8", [0.6], [0.93]),
    ]
    assert (tmp_path / "upper_1" / "threshold_1_accuracy.png").exists()
    assert (tmp_path / "upper_3" / "threshold_1_accuracy.png").exists()
    assert not (tmp_path / "upper_2").exists()
    count = len(list(tmp_path.rglob("*.png")))
    assert f"{count}/{count} (100.0%)" in capsys.readouterr().out
    fixed = {
        "decision": FIXED, "threshold": 0.6, "trace": [(0, 972)],
        "baseline_accuracies": {"edge_raw": 0.88, "cloud_raw": 0.97},
        "summary": {"quality": "50", "accuracy_all": 0.92,
                    "HI_decisions": 1, "missed_offloads": 0, "threshold_max": None},
    }
    comparison = tmp_path / "comparison"
    comparison.mkdir()
    plot_results([fixed, *runs], comparison, plot_mode="all")
    assert captured["comparison/decision_comparison.png"] == [
        ("threshold", [0.6], [0.92]), ("linear", [0.6, 0.9], [0.94, 0.96]),
    ]
    count = len(list(comparison.rglob("*.png")))
    assert f"{count}/{count} (100.0%)" in capsys.readouterr().out
