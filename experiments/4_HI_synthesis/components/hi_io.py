"""Load experiment inputs and save simulation outputs."""

from __future__ import annotations

import csv
import json
import math
import random
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .decisions import confidence_from_probabilities
from .timing import Timings, load_timings

if TYPE_CHECKING:
    from .expected_gain import GainCalibration


CONFIGURATION_SECTIONS = {
    "Simulation_settings": {"count", "seed", "interval", "workers"},
    "Evaluation_settings": {"train_fraction", "split_seed", "validation_runs"},
    "Decision_settings": {"sweep", "decision", "decisions", "threshold", "threshold_min",
                          "thresholds", "threshold_max", "curvature", "quality", "qualities", "gain_bins"},
    "Board_configurations": {"image_queue_bytes", "result_queue_bytes"},
    "Radio_settings": {"error_rate", "max_retries", "spreading_factor", "bandwidth_hz",
                       "coding_rate", "preamble_symbols", "duty_cycle_percent",
                       "duty_window_s", "initial_budget_s"},
    "Input_sources": {"source", "timing_runs"},
    "Output_settings": {"output", "plotter", "plot_mode", "no_plots"},
}


@dataclass(frozen=True)
class ExperimentData:
    edge: list[dict[str, Any]]
    clouds: dict[str, dict[str, dict[str, Any]]]
    timings: Timings
    baselines: dict[str, float] | None
    validation_pass_size: int | None = None
    gain_calibration: GainCalibration | None = None


def _read_json(path: Path) -> Any:
    with path.open(encoding="utf-8") as file:
        return json.load(file)


def _flatten_settings(settings: dict[str, Any]) -> dict[str, Any]:
    options = {}
    for key, value in settings.items():
        if key in CONFIGURATION_SECTIONS:
            if not isinstance(value, dict):
                raise ValueError(f"Configuration section {key} must be a JSON object")
            unknown = set(value) - CONFIGURATION_SECTIONS[key]
            if unknown:
                raise ValueError(f"Unknown option(s) in {key}: {', '.join(sorted(unknown))}")
            entries = value.items()
        else:
            if isinstance(value, dict):
                raise ValueError(f"Unknown configuration section: {key}")
            entries = [(key, value)]
        for option, setting in entries:
            if option in options:
                raise ValueError(f"Duplicate configuration option: {option}")
            options[option] = setting
    return options


def load_config_arguments(path: Path) -> list[str]:
    settings = _read_json(path)
    if not isinstance(settings, dict):
        raise ValueError("Input configuration must be a JSON object")
    settings = _flatten_settings(settings)
    if "threshold" in settings and "threshold_min" in settings:
        raise ValueError("Specify only one of threshold and threshold_min")
    arguments = []
    for key, value in settings.items():
        if key in ("config", "help") or "-" in key:
            raise ValueError(f"Invalid configuration key: {key}")
        option = "--" + key.replace("_", "-")
        if key in ("sweep", "no_plots"):
            if not isinstance(value, bool):
                raise ValueError(f"{key} must be a JSON boolean")
            if value:
                arguments.append(option)
            continue
        values = value if isinstance(value, list) else [value]
        if not values or any(isinstance(item, bool) or not isinstance(item, (str, int, float))
                             for item in values):
            raise ValueError(f"{key} must contain a string or number, or a nonempty list of them")
        tokens = [str(item) for item in values]
        if key in ("source", "output", "timing_runs"):
            tokens = [str((path.resolve().parent / token).resolve()) for token in tokens]
        arguments.append(option)
        arguments.extend(tokens)
    return arguments


def _index(rows: list[dict[str, Any]], name: str) -> dict[str, dict[str, Any]]:
    indexed = {row["image"]: row for row in rows}
    if len(indexed) != len(rows):
        raise ValueError(f"Duplicate image in {name}")
    return indexed


def baseline_accuracies(source: Path) -> dict[str, float]:
    path = source / "metrics.csv"
    with path.open(newline="", encoding="utf-8") as file:
        rows = list(csv.DictReader(file))
    baselines = {}
    for variant in ("edge_raw", "cloud_raw"):
        matching = [row for row in rows if row["Variant"] == variant]
        if len(matching) != 1:
            raise ValueError(f"Expected exactly one {variant} row in {path}")
        accuracy = float(matching[0]["Accuracy"])
        if not math.isfinite(accuracy) or not 0 <= accuracy <= 1:
            raise ValueError(f"Invalid {variant} accuracy in {path}: {accuracy}")
        baselines[variant] = accuracy
    return baselines


def load_inputs(source: Path, timing_runs: list[Path], qualities: list[str],
                count: int | None, seed: int, with_baselines: bool) -> ExperimentData:
    baselines = baseline_accuracies(source) if with_baselines else None
    timings = load_timings(timing_runs)
    source_results = source / "results"
    edge = _read_json(source_results / "edge_raw.json")
    _index(edge, "edge results")
    if not edge:
        raise ValueError("The edge results contain no images")
    for row in edge:
        confidence_from_probabilities(row.get("probabilities"))
    if count is not None and count > len(edge):
        raise ValueError(f"--count exceeds available images ({len(edge)})")
    random.Random(seed).shuffle(edge)
    if count is not None:
        edge = edge[:count]
    clouds = {}
    for quality in qualities:
        filename = "cloud_raw.json" if quality == "raw" else f"cloud_q{quality}.json"
        clouds[quality] = _index(_read_json(source_results / filename), filename)
        missing = [row["image"] for row in edge if row["image"] not in clouds[quality]]
        if missing:
            raise ValueError(f"{filename} is missing {len(missing)} selected images, e.g. {missing[0]}")
        mismatched = [row["image"] for row in edge
                      if clouds[quality][row["image"]]["true_label"] != row["true_label"]]
        if mismatched:
            raise ValueError(f"{filename} has mismatched labels, e.g. {mismatched[0]}")
        timings.encode(quality)
        timings.cloud(quality)
    return ExperimentData(edge, clouds, timings, baselines)


def prepare_output(output: Path, config: dict[str, Any], *, create_results: bool = True) -> None:
    output.mkdir(parents=True, exist_ok=False)
    if create_results:
        (output / "results").mkdir()
    (output / "config.json").write_text(json.dumps(config, indent=2), encoding="utf-8")


def save_run(directory: Path, records: list[dict[str, Any]], summary: dict[str, Any],
             trace: list[tuple[float, float]]) -> None:
    directory.mkdir()
    (directory / "results.json").write_text(json.dumps(records, indent=2), encoding="utf-8")
    (directory / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    with (directory / "budget.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(["time_s", "edge_budget_s"])
        writer.writerows(trace)


def save_summary(output: Path, runs: list[dict[str, Any]]) -> None:
    with (output / "summary.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=list(runs[0]["summary"]))
        writer.writeheader()
        writer.writerows(run["summary"] for run in runs)
