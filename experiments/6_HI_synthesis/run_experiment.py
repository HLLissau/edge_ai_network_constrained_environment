"""Run one HI synthesis simulation or a reproducible parameter sweep."""

from __future__ import annotations

import argparse
import csv
import importlib
import json
import math
import random
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from decisions import DecisionPolicy
from hi_constants import DEFAULT_TIMING_BASE as DEFAULT_TIMING_BASE
from hi_constants import EXPERIMENTS as EXPERIMENTS
from hi_constants import (BUILTIN_PLOTTER, DEFAULT_DECISION, DEFAULT_EDGE_RUN, DEFAULT_ERROR_RATE,
                          DEFAULT_INTERVAL_S, DEFAULT_MAX_RETRIES, DEFAULT_PLOTTER,
                          DEFAULT_QUALITIES, DEFAULT_QUALITY, DEFAULT_SEED, DEFAULT_THRESHOLD,
                          DEFAULT_TIMING_RUNS, HERE, MAX_JPEG_QUALITY, MIN_JPEG_QUALITY)
from simulation import Simulation
from timing import Timings, load_timings


@dataclass(frozen=True)
class ExperimentData:
    edge: list[dict[str, Any]]
    clouds: dict[str, dict[str, dict[str, Any]]]
    timings: Timings
    baselines: dict[str, float] | None


def _read_json(path: Path) -> Any:
    with path.open(encoding="utf-8") as file:
        return json.load(file)


def _index(rows: list[dict[str, Any]], name: str) -> dict[str, dict[str, Any]]:
    indexed = {row["image"]: row for row in rows}
    if len(indexed) != len(rows):
        raise ValueError(f"Duplicate image in {name}")
    return indexed


def _baseline_accuracies(source: Path) -> dict[str, float]:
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


def _quality(value: str) -> str:
    if value.lower() == "raw":
        return "raw"
    try:
        result = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("Quality must be 'raw' or an integer") from exc
    if not MIN_JPEG_QUALITY <= result <= MAX_JPEG_QUALITY:
        raise argparse.ArgumentTypeError(
            f"JPEG quality must be between {MIN_JPEG_QUALITY} and {MAX_JPEG_QUALITY}"
        )
    return str(result)


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(description=__doc__)
    result.add_argument("--source", type=Path, default=DEFAULT_EDGE_RUN,
                        help="Experiment 3 run containing results/")
    result.add_argument("--timing-runs", nargs="+", type=Path, default=DEFAULT_TIMING_RUNS,
                        help="Experiment 5 run directories (SF7)")
    result.add_argument("--output", type=Path, help="New output directory")
    result.add_argument("--count", type=int, help="Number of images (default: all)")
    result.add_argument("--seed", type=int, default=DEFAULT_SEED)
    result.add_argument("--interval", type=float, default=DEFAULT_INTERVAL_S)
    result.add_argument("--error-rate", type=float, default=DEFAULT_ERROR_RATE)
    result.add_argument("--max-retries", type=int, default=DEFAULT_MAX_RETRIES)
    result.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD)
    result.add_argument("--quality", type=_quality, default=DEFAULT_QUALITY)
    result.add_argument("--sweep", action="store_true")
    result.add_argument("--thresholds", nargs="+", type=float,
                        help="Thresholds in sweep mode (default: --threshold)")
    result.add_argument("--qualities", nargs="+", type=_quality,
                        help="Qualities in sweep mode (default: raw, 90 down to 15)")
    result.add_argument("--decision", default=DEFAULT_DECISION,
                        help="Importable module:class; class constructor takes threshold")
    result.add_argument("--plotter", default=DEFAULT_PLOTTER,
                        help="Importable module exposing plot_results(runs, output_dir)")
    result.add_argument("--no-plots", action="store_true")
    return result


def _validate_arguments(args: argparse.Namespace) -> tuple[list[float], list[str]]:
    if args.count is not None and args.count <= 0:
        raise ValueError("--count must be positive")
    if not math.isfinite(args.interval) or args.interval <= 0:
        raise ValueError("--interval must be a positive finite number")
    if not 0 <= args.error_rate <= 1 or args.max_retries < 0:
        raise ValueError("--error-rate must be between 0 and 1 and --max-retries must be nonnegative")
    if not args.sweep and (args.qualities is not None or args.thresholds is not None):
        raise ValueError("--qualities and --thresholds require --sweep")
    thresholds = (args.thresholds or [args.threshold]) if args.sweep else [args.threshold]
    qualities = (args.qualities or DEFAULT_QUALITIES) if args.sweep else [args.quality]
    if any(not 0 <= t <= 1 for t in thresholds):
        raise ValueError("Thresholds must be between 0 and 1")
    if len(set(thresholds)) != len(thresholds) or len(set(qualities)) != len(qualities):
        raise ValueError("Duplicate thresholds or qualities are not supported")
    return thresholds, qualities


def _load_policy(decision: str) -> Callable[[float], DecisionPolicy]:
    module_name, separator, class_name = decision.partition(":")
    if not separator or not module_name or not class_name:
        raise ValueError("--decision must be module:class")
    return getattr(importlib.import_module(module_name), class_name)


def _load_inputs(args: argparse.Namespace, qualities: list[str], has_plotter: bool) -> ExperimentData:
    baselines = (_baseline_accuracies(args.source)
                 if has_plotter and args.plotter == BUILTIN_PLOTTER else None)
    timings = load_timings(args.timing_runs)
    source_results = args.source / "results"
    edge = _read_json(source_results / "edge_raw.json")
    _index(edge, "edge results")
    if not edge:
        raise ValueError("The edge results contain no images")
    if args.count is not None and args.count > len(edge):
        raise ValueError(f"--count exceeds available images ({len(edge)})")
    random.Random(args.seed).shuffle(edge)
    if args.count is not None:
        edge = edge[:args.count]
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


def _prepare_output(args: argparse.Namespace, thresholds: list[float], qualities: list[str],
                    data: ExperimentData) -> Path:
    output = args.output or HERE / "experiments" / datetime.now().strftime("hi-%Y%m%d-%H%M%S")
    output.mkdir(parents=True, exist_ok=False)
    config = {
        "source": str(args.source.resolve()), "timing_runs": [str(p.resolve()) for p in args.timing_runs],
        "count": len(data.edge), "seed": args.seed, "classification_interval_s": args.interval,
        "error_rate": args.error_rate, "max_retries": args.max_retries,
        "thresholds": thresholds, "qualities": qualities, "decision": args.decision,
        "plotter": None if args.no_plots else args.plotter, "timings": asdict(data.timings),
    }
    if data.baselines is not None:
        config["baseline_accuracies"] = data.baselines
    (output / "config.json").write_text(json.dumps(config, indent=2), encoding="utf-8")
    return output


def _save_run(directory: Path, records: list[dict[str, Any]], summary: dict[str, Any],
              trace: list[tuple[float, float]]) -> None:
    directory.mkdir()
    (directory / "results.json").write_text(json.dumps(records, indent=2), encoding="utf-8")
    (directory / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    with (directory / "budget.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(["time_s", "edge_budget_s"])
        writer.writerows(trace)


def _run_sweep(args: argparse.Namespace, thresholds: list[float], qualities: list[str],
               data: ExperimentData, policy_class: Callable[[float], DecisionPolicy],
               output: Path) -> list[dict[str, Any]]:
    runs = []
    for threshold_index, threshold in enumerate(thresholds, 1):
        for quality in qualities:
            policy = policy_class(threshold)
            sim = Simulation(data.edge, data.clouds[quality], quality, policy, data.timings, args.seed,
                             args.interval, args.error_rate, args.max_retries)
            records, summary, trace = sim.run()
            summary["threshold"] = threshold
            directory = output / f"threshold_{threshold_index}_quality_{quality}"
            _save_run(directory, records, summary, trace)
            run = {"threshold": threshold, "summary": summary, "trace": trace}
            if data.baselines is not None:
                run["baseline_accuracies"] = data.baselines
            runs.append(run)
            print(f"threshold={threshold:g} quality={quality}: "
                  f"accuracy={summary['accuracy_all']:.4f}, offloaded={summary['offloaded']}, "
                  f"missed={summary['missed_offloads']}", flush=True)
    return runs


def _save_summary(output: Path, runs: list[dict[str, Any]]) -> None:
    with (output / "summary.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=list(runs[0]["summary"]))
        writer.writeheader()
        writer.writerows(run["summary"] for run in runs)


def main(argv: list[str] | None = None) -> None:
    args = parser().parse_args(argv)
    thresholds, qualities = _validate_arguments(args)
    policy_class = _load_policy(args.decision)
    plotter = None if args.no_plots else importlib.import_module(args.plotter)
    data = _load_inputs(args, qualities, plotter is not None)
    output = _prepare_output(args, thresholds, qualities, data)
    runs = _run_sweep(args, thresholds, qualities, data, policy_class, output)
    _save_summary(output, runs)
    if plotter is not None:
        plotter.plot_results(runs, output)
    print(f"Results: {output.resolve()}")


if __name__ == "__main__":
    main()
