"""Run one HI synthesis simulation or a reproducible parameter sweep."""

from __future__ import annotations

import argparse
import importlib
import math
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from decisions import DecisionPolicy
from hi_constants import DEFAULT_TIMING_BASE as DEFAULT_TIMING_BASE
from hi_constants import EXPERIMENTS as EXPERIMENTS
from hi_constants import (BUILTIN_PLOTTER, DEFAULT_DECISION, DEFAULT_EDGE_RUN, DEFAULT_ERROR_RATE,
                          DEFAULT_IMAGE_QUEUE_BYTES, DEFAULT_INTERVAL_S, DEFAULT_MAX_RETRIES, DEFAULT_PLOTTER,
                          DEFAULT_RESULT_QUEUE_BYTES,
                          DEFAULT_QUALITIES, DEFAULT_QUALITY, DEFAULT_SEED, DEFAULT_THRESHOLD,
                          DEFAULT_TIMING_RUNS, HEADER_BYTES, HERE, MAX_JPEG_QUALITY, MIN_JPEG_QUALITY,
                          RESULT_BATCH_COUNT_BYTES, RESULT_RECORD_BYTES)
from hi_io import ExperimentData, load_inputs, prepare_output, save_run, save_summary
from simulation import Simulation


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
    result.add_argument("--image-queue-bytes", type=int, default=DEFAULT_IMAGE_QUEUE_BYTES,
                        help="Image memory capacity, including the active transmission (default: 1 MiB)")
    result.add_argument("--result-queue-bytes", type=int, default=DEFAULT_RESULT_QUEUE_BYTES,
                        help="Result queue and batch-buffer capacity (default: 100 KiB)")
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
    min_result_bytes = HEADER_BYTES + RESULT_BATCH_COUNT_BYTES + RESULT_RECORD_BYTES
    if args.image_queue_bytes < 0 or args.result_queue_bytes < min_result_bytes:
        raise ValueError(f"--image-queue-bytes must be nonnegative and "
                         f"--result-queue-bytes must be at least {min_result_bytes}")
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


def _build_config(args: argparse.Namespace, thresholds: list[float], qualities: list[str],
                  data: ExperimentData) -> dict[str, Any]:
    config = {
        "source": str(args.source.resolve()), "timing_runs": [str(p.resolve()) for p in args.timing_runs],
        "count": len(data.edge), "seed": args.seed, "classification_interval_s": args.interval,
        "error_rate": args.error_rate, "max_retries": args.max_retries,
        "image_queue_bytes": args.image_queue_bytes, "result_queue_bytes": args.result_queue_bytes,
        "thresholds": thresholds, "qualities": qualities, "decision": args.decision,
        "plotter": None if args.no_plots else args.plotter, "timings": asdict(data.timings),
    }
    if data.baselines is not None:
        config["baseline_accuracies"] = data.baselines
    return config


def _run_sweep(args: argparse.Namespace, thresholds: list[float], qualities: list[str],
               data: ExperimentData, policy_class: Callable[[float], DecisionPolicy],
               output: Path) -> list[dict[str, Any]]:
    runs = []
    for threshold_index, threshold in enumerate(thresholds, 1):
        for quality in qualities:
            policy = policy_class(threshold)
            sim = Simulation(data.edge, data.clouds[quality], quality, policy, data.timings, args.seed,
                             args.interval, args.error_rate, args.max_retries,
                             image_queue_bytes=args.image_queue_bytes,
                             result_queue_bytes=args.result_queue_bytes)
            records, summary, trace = sim.run()
            summary["threshold"] = threshold
            directory = output / f"threshold_{threshold_index}_quality_{quality}"
            save_run(directory, records, summary, trace)
            run = {"threshold": threshold, "summary": summary, "trace": trace}
            if data.baselines is not None:
                run["baseline_accuracies"] = data.baselines
            runs.append(run)
            print(f"threshold={threshold:g} quality={quality}: "
                  f"accuracy={summary['accuracy_all']:.4f}, offloaded={summary['offloaded']}, "
                  f"missed={summary['missed_offloads']}", flush=True)
    return runs


def main(argv: list[str] | None = None) -> None:
    args = parser().parse_args(argv)
    thresholds, qualities = _validate_arguments(args)
    policy_class = _load_policy(args.decision)
    plotter = None if args.no_plots else importlib.import_module(args.plotter)
    data = load_inputs(args.source, args.timing_runs, qualities, args.count, args.seed,
                       plotter is not None and args.plotter == BUILTIN_PLOTTER)
    output = args.output or HERE / "experiments" / datetime.now().strftime("hi-%Y%m%d-%H%M%S")
    prepare_output(output, _build_config(args, thresholds, qualities, data))
    runs = _run_sweep(args, thresholds, qualities, data, policy_class, output)
    save_summary(output, runs)
    if plotter is not None:
        plotter.plot_results(runs, output)
    print(f"Results: {output.resolve()}")


if __name__ == "__main__":
    main()
