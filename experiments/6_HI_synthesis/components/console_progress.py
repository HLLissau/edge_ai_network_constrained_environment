"""Overview-only console progress for simulation sweeps and plot generation."""

from __future__ import annotations

import math
import shutil
import sys
import textwrap
import time
from pathlib import Path
from typing import Any, TextIO

from .hi_constants import EXPECTED_GAIN_DECISION, GAIN_DECISIONS, GREEDY_DECISION


def _duration(seconds: float) -> str:
    hours, remainder = divmod(math.ceil(seconds), 3600)
    minutes, seconds = divmod(remainder, 60)
    return f"{hours:02}:{minutes:02}:{seconds:02}"


def _progress_summary(completed: int, total: int, started: float) -> str:
    elapsed = time.perf_counter() - started
    eta = _duration(elapsed / completed * (total - completed)) if completed else "--:--:--"
    filled = 24 * completed // total
    return (f"[{'#' * filled}{'-' * (24 - filled)}] "
            f"{completed}/{total} ({completed / total:.1%}) | "
            f"Elapsed {_duration(elapsed)} | ETA {eta}")


def _write_lines(stream: TextIO, interactive: bool, lines: list[str], rendered_lines: int) -> int:
    if interactive:
        width = max(1, shutil.get_terminal_size().columns - 1)
        wrapped = [part for line in lines for part in textwrap.wrap(line, width=width)]
        if rendered_lines:
            stream.write(f"\x1b[{rendered_lines}A")
        wrapped.extend([""] * max(0, rendered_lines - len(wrapped)))
        for line in wrapped:
            stream.write(f"\r\x1b[2K{line}\n")
        rendered_lines = len(wrapped)
    else:
        stream.write(" | ".join(lines) + "\n")
    stream.flush()
    return rendered_lines


class PlotProgress:
    def __init__(self, total: int, output_dir: Path):
        if total <= 0:
            raise ValueError("Plot progress requires a positive total")
        self.total = total
        self.output_dir = output_dir
        self.completed = 0
        self.started = time.perf_counter()
        self.stream = sys.stdout
        self.interactive = self.stream.isatty()
        self.rendered_lines = 0
        self.current = "Preparing plots"
        self._render()

    def start_plot(self, path: Path) -> None:
        self.current = path.relative_to(self.output_dir).as_posix()
        self._render("Rendering")

    def finish_plot(self) -> None:
        self.completed += 1
        self._render("Saved")

    def _render(self, status: str = "") -> None:
        self.rendered_lines = _write_lines(
            self.stream, self.interactive,
            [f"Plots {_progress_summary(self.completed, self.total, self.started)}",
             f"{status} {self.current}".strip()],
            self.rendered_lines)


class SweepProgress:
    def __init__(self, decisions: list[str], thresholds: list[float], qualities: list[str], *,
                 upper_bounds: list[float] | None = None, total: int | None = None,
                 curvatures: list[float] | None = None):
        self.decisions = decisions
        self.thresholds = thresholds
        self.qualities = qualities
        self.upper_bounds = upper_bounds if upper_bounds is not None else []
        self.curvatures = curvatures if curvatures is not None else []
        self.total = total if total is not None else len(decisions) * len(thresholds) * len(qualities)
        self.completed = 0
        self.started = time.perf_counter()
        self.stream = sys.stdout
        self.interactive = self.stream.isatty()
        self.rendered_lines = 0
        self.active: set[tuple[int, int, int, int, int]] = set()

    def start_run(self, model: int, threshold: int, quality: int, upper: int = 0,
                  curvature: int = 0) -> None:
        self.model = model
        self.threshold = threshold
        self.quality = quality
        self.upper = upper
        self.curvature = curvature
        self.active.add((model, threshold, quality, upper, curvature))
        self._render("Running")

    def finish_run(self, summary: dict[str, Any], model: int, threshold: int,
                   quality: int, upper: int = 0, curvature: int = 0) -> None:
        self.active.remove((model, threshold, quality, upper, curvature))
        self.model, self.threshold, self.quality = model, threshold, quality
        self.upper = upper
        self.curvature = curvature
        self.completed += 1
        self._render(f"Saved | Accuracy {summary['accuracy_all']:.2%} | "
                     f"Offloaded {summary['offloaded']} | Missed {summary['missed_offloads']}")

    def _render(self, status: str) -> None:
        decision = self.decisions[self.model - 1]
        threshold_label = ("Threshold: N/A (expected gain)" if decision == EXPECTED_GAIN_DECISION else
                           "Threshold: N/A (greedy)" if decision == GREEDY_DECISION else
                           f"Threshold {self.threshold}/{len(self.thresholds)}: "
                           f"{self.thresholds[self.threshold - 1]:g}")
        quality_label = ("Quality: adaptive" if decision in GAIN_DECISIONS else
                         f"Quality {self.quality}/{len(self.qualities)}: "
                         f"{self.qualities[self.quality - 1]}")
        curvature_label = (f" | Curvature {self.curvature}/{len(self.curvatures)}: "
                           f"{self.curvatures[self.curvature - 1]:g}" if self.curvature else "")
        lines = [
            f"{_progress_summary(self.completed, self.total, self.started)} | Active {len(self.active)}",
            f"Model {self.model}/{len(self.decisions)}: {self.decisions[self.model - 1]}",
            f"{threshold_label} | {quality_label}"
            f"{self._upper_label(self.upper)}{curvature_label} | {status}",
        ]
        self.rendered_lines = _write_lines(self.stream, self.interactive, lines, self.rendered_lines)

    def _upper_label(self, upper: int) -> str:
        if upper == 0:
            return ""
        return f" | Upper {upper}/{len(self.upper_bounds)}: {self.upper_bounds[upper - 1]:g}"
