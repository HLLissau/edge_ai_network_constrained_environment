import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from components.plot_results import plot_results


SCRIPT = Path(__file__).resolve().parents[1] / "run_experiment.py"


@pytest.mark.parametrize("plot_type", ["threshold", "greedy", "selection"])
def test_dense_quality_labels_do_not_overlap(tmp_path, monkeypatch, plot_type):
    from matplotlib.figure import Figure
    from components.hi_constants import EXPECTED_GAIN_DECISION, GREEDY_DECISION
    from components.plot_results import _plot_best_quality, _plot_decision_results, _plot_quality_selection

    qualities = ["raw", "100", "95", "90", "80", "70", "60", "50", "40", "30",
                 *map(str, range(25, 1, -1))]
    runs = [{**example_runs()[0], "summary": {
        **example_runs()[0]["summary"], "quality": quality,
    }} for quality in qualities]
    captured = []
    savefig = Figure.savefig

    def capture(figure, path, **kwargs):
        ax = figure.axes[0]
        if ax.get_xlabel().startswith("JPEG quality"):
            figure.canvas.draw()
            labels = ax.get_xticklabels()
            assert [label.get_text() for label in labels] == qualities
            bounds = [label.get_window_extent(figure.canvas.get_renderer()) for label in labels]
            assert all(left.x1 < right.x0 for left, right in zip(bounds, bounds[1:]))
            captured.append(path)
        savefig(figure, path, **kwargs)

    monkeypatch.setattr(Figure, "savefig", capture)
    if plot_type == "threshold":
        _plot_decision_results(runs, tmp_path)
    elif plot_type == "greedy":
        for run in runs:
            run["decision"] = GREEDY_DECISION
            run["threshold"] = None
        _plot_best_quality({None: runs}, tmp_path)
    else:
        runs[0]["decision"] = EXPECTED_GAIN_DECISION
        runs[0]["quality_usage"] = {
            "offloaded_by_quality": {quality: 1 for quality in qualities}, "edge_only": 0,
        }
        _plot_quality_selection(runs[:1], tmp_path)
    assert len(captured) == (2 if plot_type == "threshold" else 1)


def example_runs():
    return [{
        "decision": decision, "threshold": lower, "trace": [(0, 972)],
        "upper_count": 2, "upper_index": index,
        "baseline_accuracies": {"edge_raw": 0.88, "cloud_raw": 0.97},
        "summary": {"quality": "50", "accuracy_all": accuracy,
                    "HI_decisions": 1, "missed_offloads": 0, "threshold_max": upper},
    } for decision, index, upper, lower, accuracy in [
        ("fixed", 0, None, 0.6, 0.92), ("fixed", 0, None, 0.9, 0.93),
        ("linear", 1, 0.8, 0.6, 0.94),
        ("linear", 2, 0.97, 0.6, 0.95), ("linear", 2, 0.97, 0.9, 0.96),
    ]]


@pytest.mark.parametrize("mode", ["auto", "overview"])
def test_multi_configuration_overview_skips_detailed_plots_and_budget_traces(tmp_path, capsys, mode):
    class UnusedTrace:
        def __iter__(self):
            raise AssertionError("Overview plots must not access the large budget traces")

    runs = example_runs()
    for run in runs:
        run["trace"] = UnusedTrace()
    plot_results(runs, tmp_path, plot_mode=mode)
    assert {path.relative_to(tmp_path).as_posix() for path in tmp_path.rglob("*.png")} == {
        "decision_1/best_quality_by_threshold.png",
        "decision_2/best_quality_by_threshold.png",
        "decision_comparison.png",
        "accuracy_by_algorithm_threshold_boxplot.png",
    }
    text = capsys.readouterr().out
    assert "4/4 (100.0%)" in text
    assert "_budget.png" not in text
    assert not list(tmp_path.rglob("upper_*"))


@pytest.mark.parametrize("mode,expected", [
    ("auto", {"threshold_1_budget.png", "threshold_1_accuracy.png", "threshold_1_error_rate.png"}),
    ("overview", {"best_quality_by_threshold.png"}),
])
def test_single_configuration_can_keep_details_or_force_overview(tmp_path, capsys, mode, expected):
    plot_results(example_runs()[:1], tmp_path, plot_mode=mode)
    assert {path.name for path in tmp_path.glob("*.png")} == expected
    count = len(expected)
    assert f"{count}/{count} (100.0%)" in capsys.readouterr().out


def test_all_mode_keeps_detailed_upper_bound_plots(tmp_path, capsys):
    plot_results(example_runs(), tmp_path, plot_mode="all")
    assert len(list(tmp_path.rglob("*.png"))) == 20
    assert (tmp_path / "decision_1" / "threshold_1_budget.png").exists()
    assert (tmp_path / "decision_2" / "upper_2" / "threshold_2_accuracy.png").exists()
    assert "20/20 (100.0%)" in capsys.readouterr().out


def test_validation_budget_plot_uses_each_frozen_trace_and_marks_pass_boundaries(monkeypatch, tmp_path):
    from matplotlib.figure import Figure
    from components.hi_constants import ADAPTIVE_DECISIONS, DEFAULT_DECISION
    from components.plot_results import _plot_validation_budgets

    captured = {}
    savefig = Figure.savefig

    def capture(figure, path, **kwargs):
        ax = figure.axes[0]
        captured["curves"] = [(line.get_label(), list(line.get_xdata()), list(line.get_ydata()))
                              for line in ax.lines[:2]]
        captured["boundaries"] = [list(line.get_xdata()) for line in ax.lines[2:]]
        captured["xlabel"] = ax.get_xlabel()
        captured["ylabel"] = ax.get_ylabel()
        savefig(figure, path, **kwargs)

    monkeypatch.setattr(Figure, "savefig", capture)
    groups = {
        DEFAULT_DECISION: [{"trace": [(0, 0), (60, 5.4), (120, 4)]}],
        ADAPTIVE_DECISIONS[1]: [{"trace": [(0, 0), (60, 5.4), (120, 3)]}],
    }
    _plot_validation_budgets(groups, tmp_path, {
        "unique_image_count": 12, "classification_interval_s": 5, "validation_runs": 3,
    })
    assert captured["curves"] == [
        ("threshold", [0, 1, 2], [0, 5.4, 4]),
        ("exponential", [0, 1, 2], [0, 5.4, 3]),
    ]
    assert captured["boundaries"] == [[1, 1], [2, 2]]
    assert captured["xlabel"] == "Simulated time (minutes)"
    assert captured["ylabel"] == "Edge airtime budget (s)"
    assert (tmp_path / "budget_over_time.png").stat().st_size > 0


def test_comparison_selects_best_quality_and_upper_per_threshold_with_short_names(monkeypatch, tmp_path):
    from matplotlib.figure import Figure
    from components.hi_constants import ADAPTIVE_DECISIONS, DEFAULT_DECISION, GREEDY_DECISION
    from components.plot_results import _plot_algorithm_comparison

    def run(lower, upper, quality, accuracy):
        return {"threshold": lower, "summary": {
            "threshold_max": upper, "quality": quality, "accuracy_all": accuracy,
        }}

    groups = {
        DEFAULT_DECISION: [
            run(0.9, None, "raw", 0.94), run(0.6, None, "50", 0.9),
            run(0.6, None, "60", 0.91),
        ],
        ADAPTIVE_DECISIONS[0]: [
            run(0.6, 0.8, "50", 0.96), run(0.6, 0.97, "50", 0.95),
            run(0.9, 0.97, "60", 0.98), run(0.9, 1, "60", 0.97),
        ],
        ADAPTIVE_DECISIONS[1]: [run(0.6, 0.97, "50", 0.97), run(0.9, 1, "raw", 0.93)],
        GREEDY_DECISION: [run(None, None, "50", 0.92), run(None, None, "60", 0.96)],
    }
    captured = {}
    savefig = Figure.savefig

    def capture(figure, path, **kwargs):
        ax = figure.axes[0]
        captured["lines"] = [(line.get_label(), list(line.get_xdata()), list(line.get_ydata()))
                             for line in ax.lines]
        captured["limits"] = ax.get_ylim()
        savefig(figure, path, **kwargs)

    monkeypatch.setattr(Figure, "savefig", capture)
    _plot_algorithm_comparison(groups, tmp_path)
    assert captured["lines"] == [
        ("threshold", [0.6, 0.9], [0.91, 0.94]),
        ("linear", [0.6, 0.9], [0.96, 0.98]),
        ("exponential", [0.6, 0.9], [0.97, 0.93]),
        ("greedy", [0, 1], [0.96, 0.96]),
    ]
    assert captured["limits"] == pytest.approx((0.903, 0.987))
    assert (tmp_path / "decision_comparison.png").stat().st_size > 0


def test_boxplot_keeps_all_quality_upper_samples_and_a_single_separate_greedy_group(monkeypatch, tmp_path):
    from matplotlib.axes import Axes
    from matplotlib.figure import Figure
    from components.hi_constants import ADAPTIVE_DECISIONS, DEFAULT_DECISION, GREEDY_DECISION
    from components.plot_results import _plot_accuracy_distribution

    def run(lower, upper, quality, accuracy):
        return {"threshold": lower, "summary": {
            "threshold_max": upper, "quality": quality, "accuracy_all": accuracy,
        }}

    groups = {
        DEFAULT_DECISION: [
            run(0.9, None, "50", 0.93), run(0.6, None, "50", 0.91),
            run(0.6, None, "60", 0.89),
        ],
        ADAPTIVE_DECISIONS[0]: [
            run(0.6, 0.8, "50", 0.92), run(0.6, 0.97, "50", 0.8),
            run(0.6, 0.8, "60", 0.95), run(0.6, 0.97, "60", 0.9),
            run(0.9, 0.97, "50", 0.96), run(0.9, 1, "60", 0.5),
        ],
        GREEDY_DECISION: [run(None, None, "50", 0.88), run(None, None, "60", 0.9)],
    }
    samples = []
    positions = []
    captured = {}
    boxplot = Axes.boxplot
    savefig = Figure.savefig

    def capture_boxes(ax, data, **kwargs):
        samples.append(data)
        positions.append(kwargs["positions"])
        return boxplot(ax, data, **kwargs)

    def capture_figure(figure, path, **kwargs):
        ax = figure.axes[0]
        captured["labels"] = [tick.get_text() for tick in ax.get_xticklabels()]
        captured["legend"] = ax.get_legend_handles_labels()[1]
        captured["limits"] = ax.get_ylim()
        savefig(figure, path, **kwargs)

    monkeypatch.setattr(Axes, "boxplot", capture_boxes)
    monkeypatch.setattr(Figure, "savefig", capture_figure)
    _plot_accuracy_distribution(groups, tmp_path)
    assert samples == [
        [[0.91, 0.89], [0.93]],
        [[0.92, 0.8, 0.95, 0.9], [0.96, 0.5]],
        [[0.88, 0.9]],
    ]
    assert positions[0] == pytest.approx([-0.2, 0.8])
    assert positions[1] == pytest.approx([0.2, 1.2])
    assert positions[2] == [2]
    assert captured["labels"] == ["0.6", "0.9", "greedy\n(no threshold)"]
    assert captured["legend"] == ["threshold", "linear", "greedy"]
    assert captured["limits"][0] < 0.5 < 0.96 < captured["limits"][1]
    assert (tmp_path / "accuracy_by_algorithm_threshold_boxplot.png").stat().st_size > 0


def test_grouped_plot_selection_and_cli_override_control_actual_saved_files(tmp_path, hi_source):
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps({
        "Simulation_settings": {"count": 1, "workers": 1},
        "Decision_settings": {"sweep": True, "thresholds": [0.6, 0.9], "qualities": [50]},
        "Output_settings": {"plot_mode": "overview"},
    }))
    for name, options, count in [("overview", [], 2), ("all", ["--plot-mode", "all"], 8)]:
        output = tmp_path / name
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--source", str(hi_source), "--config", str(settings), "--output", str(output), *options],
            check=True, capture_output=True, text=True, timeout=60)
        assert len(list(output.glob("*.png"))) == count
        config = json.loads((output / "config.json").read_text())
        assert config["plot_mode"] == name
        assert f"{count}/{count} (100.0%)" in result.stdout
        assert (output / "result.md").exists()
        assert (output / "thresholds_over_time_best_runs.png").exists()
    assert "_budget.png" not in (tmp_path / "overview" / "result.md").read_text()


def test_explicit_plot_selection_does_not_silently_change_custom_plotters(tmp_path):
    output = tmp_path / "invalid"
    result = subprocess.run([
        sys.executable, str(SCRIPT), "--plotter", "custom_plotter", "--plot-mode", "overview",
        "--output", str(output),
    ], capture_output=True, text=True, timeout=30)
    assert result.returncode != 0
    assert "--plot-mode applies only to the built-in plotter" in result.stderr
    assert not output.exists()


def test_threshold_timeline_uses_recorded_cutoffs_from_best_runs_and_first_tie(monkeypatch, tmp_path):
    from matplotlib.figure import Figure
    from components.plot_results import _plot_thresholds_over_time
    from components.reporting import configuration_path

    fixed = "components.decisions:ThresholdDecision"
    linear = "components.decisions:LinearBudgetDecision"
    config = {"thresholds": [0.6, 0.9], "decisions": [fixed, linear]}
    runs = [
        {"decision": fixed, "threshold": 0.6,
         "summary": {"quality": "50", "threshold_max": None, "accuracy_all": 0.9}},
        {"decision": fixed, "threshold": 0.9,
         "summary": {"quality": "60", "threshold_max": None, "accuracy_all": 0.95}},
        {"decision": fixed, "threshold": 0.6,
         "summary": {"quality": "60", "threshold_max": None, "accuracy_all": 0.95}},
        {"decision": linear, "threshold": 0.6,
         "summary": {"quality": "50", "threshold_max": 0.97, "accuracy_all": 0.94}},
    ]
    for run, thresholds in [(runs[1], [0.9, 0.9]), (runs[3], [0.61, 0.62])]:
        directory = configuration_path(run, config, tmp_path)
        directory.mkdir(parents=True)
        (directory / "results.json").write_text(json.dumps([
            {"decision_time_s": time, "decision_threshold": threshold}
            for time, threshold in zip([60, 120], thresholds)
        ]))
    captured = []
    savefig = Figure.savefig

    def capture(figure, path, **kwargs):
        captured.extend((list(line.get_xdata()), list(line.get_ydata()), line.get_label())
                        for line in figure.axes[0].lines)
        savefig(figure, path, **kwargs)

    monkeypatch.setattr(Figure, "savefig", capture)
    _plot_thresholds_over_time({fixed: runs[:3], linear: runs[3:]}, tmp_path, config)
    assert [line[:2] for line in captured] == [
        ([1, 2], [0.9, 0.9]), ([1, 2], [0.61, 0.62]),
    ]
    assert "T=0.9, Q60" in captured[0][2]
    assert "[0.6, 0.97], Q50" in captured[1][2]
    assert (tmp_path / "thresholds_over_time_best_runs.png").stat().st_size > 0
