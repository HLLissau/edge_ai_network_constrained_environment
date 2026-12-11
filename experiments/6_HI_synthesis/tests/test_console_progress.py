import io
import os
import sys
from itertools import product
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from components import console_progress
from components.console_progress import PlotProgress, SweepProgress


@pytest.mark.parametrize("interactive", [False, True])
def test_sweep_progress_counts_all_dimensions_and_estimates_remaining_time(monkeypatch, interactive):
    class Output(io.StringIO):
        def isatty(self):
            return interactive

    output = Output()
    now = [0.0]
    monkeypatch.setattr(sys, "stdout", output)
    monkeypatch.setattr(console_progress.time, "perf_counter", lambda: now[0])
    monkeypatch.setattr(console_progress.shutil, "get_terminal_size",
                        lambda: os.terminal_size((160, 25)))
    progress = SweepProgress(["fixed", "linear"], [0.95, 1.0], ["raw", "50"])
    summary = {"accuracy_all": 0.95, "offloaded": 3, "missed_offloads": 1}
    for completed, (model, threshold, quality) in enumerate(product([1, 2], repeat=3)):
        progress.start_run(model, threshold, quality)
        if completed == 0:
            assert "0/8 (0.0%)" in output.getvalue()
            assert "ETA --:--:--" in output.getvalue()
            assert "Saved" not in output.getvalue()
        now[0] += 10
        progress.finish_run(summary, model, threshold, quality)
        if completed == 0:
            assert "1/8 (12.5%)" in output.getvalue()
            assert "ETA 00:01:10" in output.getvalue()

    text = output.getvalue()
    assert "8/8 (100.0%)" in text
    assert "Model 2/2: linear" in text
    assert "Threshold 2/2: 1" in text
    assert "Quality 2/2: 50" in text
    assert "Elapsed 00:01:20 | ETA 00:00:00" in text
    assert "Saved | Accuracy 95.00% | Offloaded 3 | Missed 1" in text
    assert ("\x1b[" in text) == interactive


def test_terminal_progress_wraps_without_leaving_old_lines(monkeypatch):
    class Terminal(io.StringIO):
        def isatty(self):
            return True

    output = Terminal()
    monkeypatch.setattr(sys, "stdout", output)
    monkeypatch.setattr(console_progress.shutil, "get_terminal_size",
                        lambda: os.terminal_size((60, 25)))
    progress = SweepProgress(["decisions:ExponentialBudgetDecision"], [1.0], ["raw"])
    progress.start_run(1, 1, 1)
    progress.finish_run({"accuracy_all": 0.95, "offloaded": 3, "missed_offloads": 1}, 1, 1, 1)
    longer_lines = progress.rendered_lines
    progress.start_run(1, 1, 1)
    assert progress.rendered_lines == longer_lines
    assert all(len(line.removeprefix("\r\x1b[2K")) <= 59
               for line in output.getvalue().split("\n") if line.startswith("\r\x1b[2K"))


def test_progress_tracks_out_of_order_completions_and_active_configurations(monkeypatch):
    output = io.StringIO()
    monkeypatch.setattr(sys, "stdout", output)
    progress = SweepProgress(["fixed", "linear"], [0.95], ["raw", "50"])
    progress.start_run(1, 1, 1)
    previous_length = len(output.getvalue())
    progress.start_run(2, 1, 2)
    overview = output.getvalue()[previous_length:]
    assert "Active 2" in overview
    assert "Model 2/2: linear" in overview
    assert "Model 1/2: fixed" not in overview
    progress.finish_run({"accuracy_all": 0.9, "offloaded": 1, "missed_offloads": 0}, 2, 1, 2)
    assert progress.active == {(1, 1, 1, 0, 0)}
    last_update = output.getvalue().splitlines()[-1]
    assert "1/4 (25.0%)" in last_update
    assert "Active 1" in last_update
    assert "Model 2/2: linear" in last_update
    assert "Quality 2/2: 50 | Saved" in last_update
    assert "Model 1/2: fixed" not in last_update


def test_terminal_shows_only_overview_regardless_of_active_workers(monkeypatch):
    class Terminal(io.StringIO):
        def isatty(self):
            return True

    output = Terminal()
    monkeypatch.setattr(sys, "stdout", output)
    monkeypatch.setattr(console_progress.shutil, "get_terminal_size",
                        lambda: os.terminal_size((240, 25)))
    progress = SweepProgress(["fixed", "linear", "exponential"], [0.9], ["50"])
    for model in [1, 2, 3]:
        previous_length = len(output.getvalue())
        progress.start_run(model, 1, 1)
        overview = output.getvalue()[previous_length:]
        assert overview.count("Model ") == 1
        assert f"Active {model}" in overview
        assert progress.rendered_lines == 3


def test_progress_distinguishes_simultaneous_upper_bounds_and_uses_filtered_total(monkeypatch):
    output = io.StringIO()
    monkeypatch.setattr(sys, "stdout", output)
    progress = SweepProgress(["linear"], [0.6], ["50"], upper_bounds=[0.8, 0.97], total=2)
    progress.start_run(1, 1, 1, 1)
    progress.start_run(1, 1, 1, 2)
    assert len(progress.active) == 2
    assert "Upper 1/2: 0.8" in output.getvalue()
    assert "Upper 2/2: 0.97" in output.getvalue()
    summary = {"accuracy_all": 0.9, "offloaded": 1, "missed_offloads": 0}
    progress.finish_run(summary, 1, 1, 1, 2)
    assert progress.active == {(1, 1, 1, 1, 0)}
    progress.finish_run(summary, 1, 1, 1, 1)
    assert "2/2 (100.0%)" in output.getvalue()


@pytest.mark.parametrize("interactive", [False, True])
def test_plot_progress_counts_saved_plots_and_reports_eta_and_current_path(monkeypatch, tmp_path, interactive):
    class Output(io.StringIO):
        def isatty(self):
            return interactive

    output = Output()
    now = [0.0]
    monkeypatch.setattr(sys, "stdout", output)
    monkeypatch.setattr(console_progress.time, "perf_counter", lambda: now[0])
    monkeypatch.setattr(console_progress.shutil, "get_terminal_size",
                        lambda: os.terminal_size((160, 25)))
    progress = PlotProgress(2, tmp_path)
    assert "0/2 (0.0%)" in output.getvalue()
    assert "ETA --:--:--" in output.getvalue()
    path = tmp_path / "decision_2" / "upper_1" / "threshold_1_accuracy.png"
    progress.start_plot(path)
    assert progress.completed == 0
    assert "Rendering decision_2/upper_1/threshold_1_accuracy.png" in output.getvalue()
    now[0] = 10
    progress.finish_plot()
    assert "1/2 (50.0%)" in output.getvalue()
    assert "ETA 00:00:10" in output.getvalue()
    progress.start_plot(tmp_path / "decision_comparison.png")
    now[0] = 20
    progress.finish_plot()
    text = output.getvalue()
    assert "2/2 (100.0%)" in text
    assert "Elapsed 00:00:20 | ETA 00:00:00" in text
    assert "Saved decision_comparison.png" in text
    assert ("\x1b[" in text) == interactive
