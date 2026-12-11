"""Console progress for the complete decision/threshold/quality sweep."""

from __future__ import annotations

import math
import shutil
import sys
import textwrap
import time
from typing import Any


def _duration(seconds: float) -> str:
    hours, remainder = divmod(math.ceil(seconds), 3600)
    minutes, seconds = divmod(remainder, 60)
    return f"{hours:02}:{minutes:02}:{seconds:02}"


class SweepProgress:
    def __init__(self, decisions: list[str], thresholds: list[float], qualities: list[str], *,
                 upper_bounds: list[float] | None = None, total: int | None = None):
        self.decisions = decisions
        self.thresholds = thresholds
        self.qualities = qualities
        self.upper_bounds = upper_bounds if upper_bounds is not None else []
        self.total = total if total is not None else len(decisions) * len(thresholds) * len(qualities)
        self.completed = 0
        self.started = time.perf_counter()
        self.stream = sys.stdout
        self.interactive = self.stream.isatty()
        self.rendered_lines = 0
        self.active: set[tuple[int, int, int, int]] = set()

    def start_run(self, model: int, threshold: int, quality: int, upper: int = 0) -> None:
        self.model = model
        self.threshold = threshold
        self.quality = quality
        self.upper = upper
        self.active.add((model, threshold, quality, upper))
        self._render("Running")

    def finish_run(self, summary: dict[str, Any], model: int, threshold: int,
                   quality: int, upper: int = 0) -> None:
        self.active.remove((model, threshold, quality, upper))
        self.model, self.threshold, self.quality = model, threshold, quality
        self.upper = upper
        self.completed += 1
        self._render(f"Saved | Accuracy {summary['accuracy_all']:.2%} | "
                     f"Offloaded {summary['offloaded']} | Missed {summary['missed_offloads']}")

    def _render(self, status: str) -> None:
        elapsed = time.perf_counter() - self.started
        remaining = self.total - self.completed
        eta = _duration(elapsed / self.completed * remaining) if self.completed else "--:--:--"
        filled = 24 * self.completed // self.total
        lines = [
            f"[{'#' * filled}{'-' * (24 - filled)}] "
            f"{self.completed}/{self.total} ({self.completed / self.total:.1%}) | "
            f"Elapsed {_duration(elapsed)} | ETA {eta} | Active {len(self.active)}",
            f"Model {self.model}/{len(self.decisions)}: {self.decisions[self.model - 1]}",
            f"Threshold {self.threshold}/{len(self.thresholds)}: "
            f"{self.thresholds[self.threshold - 1]:g} | "
            f"Quality {self.quality}/{len(self.qualities)}: {self.qualities[self.quality - 1]}"
            f"{self._upper_label(self.upper)} | {status}",
        ]
        current = (self.model, self.threshold, self.quality, self.upper)
        for model, threshold, quality, upper in sorted(self.active - {current}):
            lines.append(f"Running | Model {model}/{len(self.decisions)}: {self.decisions[model - 1]} | "
                         f"Threshold {threshold}/{len(self.thresholds)}: {self.thresholds[threshold - 1]:g} | "
                         f"Quality {quality}/{len(self.qualities)}: {self.qualities[quality - 1]}"
                         f"{self._upper_label(upper)}")
        if self.interactive:
            width = max(1, shutil.get_terminal_size().columns - 1)
            wrapped = [part for line in lines for part in textwrap.wrap(line, width=width)]
            if self.rendered_lines:
                self.stream.write(f"\x1b[{self.rendered_lines}A")
            wrapped.extend([""] * max(0, self.rendered_lines - len(wrapped)))
            for line in wrapped:
                self.stream.write(f"\r\x1b[2K{line}\n")
            self.rendered_lines = len(wrapped)
        else:
            self.stream.write(" | ".join(lines) + "\n")
        self.stream.flush()

    def _upper_label(self, upper: int) -> str:
        if upper == 0:
            return ""
        return f" | Upper {upper}/{len(self.upper_bounds)}: {self.upper_bounds[upper - 1]:g}"
