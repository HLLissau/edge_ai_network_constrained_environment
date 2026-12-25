"""Run one HI synthesis simulation or a reproducible parameter sweep."""

from __future__ import annotations

import argparse
import math
import os
from dataclasses import asdict
from pathlib import Path
from typing import Any

from .decisions import canonical_decision
from .hi_constants import (BUDGET_ADAPTIVE_DECISIONS, BANDWIDTH_HZ, BUILTIN_PLOTTER, CODING_RATE,
                          DEFAULT_ADAPTIVE_THRESHOLD_MAX, DEFAULT_CURVATURE,
                          DEFAULT_DECISION, DEFAULT_EDGE_RUN, DEFAULT_ERROR_RATE, DEFAULT_GAIN_BINS,
                          DEFAULT_DUTY_CYCLE_PERCENT, DEFAULT_DUTY_WINDOW_S,
                          DEFAULT_IMAGE_QUEUE_BYTES, DEFAULT_INTERVAL_S, DEFAULT_MAX_RETRIES, DEFAULT_PLOTTER,
                          DEFAULT_RESULT_QUEUE_BYTES,
                          DEFAULT_QUALITIES, DEFAULT_QUALITY, DEFAULT_SEED, DEFAULT_THRESHOLD,
                          DEFAULT_THRESHOLD_MIN, DEFAULT_VALIDATION_RUNS, DEFAULT_WORKERS,
                          DEFAULT_SPREADING_FACTOR,
                          DEFAULT_TIMING_RUNS, HEADER_BYTES, MAX_JPEG_QUALITY, MIN_JPEG_QUALITY,
                          PERIOD_S, PREAMBLE_SYMBOLS, RESULT_BATCH_COUNT_BYTES, RESULT_RECORD_BYTES,
                          EXPONENTIAL_DECISIONS, GAIN_DECISIONS)
from .hi_io import ExperimentData, load_config_arguments
from .radio import RadioSettings


def radio_settings(args: argparse.Namespace) -> RadioSettings:
    return RadioSettings(
        spreading_factor=args.spreading_factor, bandwidth_hz=args.bandwidth_hz,
        coding_rate=args.coding_rate, preamble_symbols=args.preamble_symbols,
        duty_cycle_percent=args.duty_cycle_percent, duty_window_s=args.duty_window_s,
        initial_budget_s=args.initial_budget_s)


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
    result.add_argument("--config", type=Path, help="JSON input settings; CLI options override file values")
    result.add_argument("--source", type=Path, default=DEFAULT_EDGE_RUN,
                        help="Experiment 3 run containing results/")
    result.add_argument("--timing-runs", nargs="+", type=Path, default=DEFAULT_TIMING_RUNS,
                        help="Experiment 1 timing calibration directories (default: SF7 runs)")
    result.add_argument("--output", type=Path, help="New output directory")
    result.add_argument("--count", type=int, help="Number of images (default: all)")
    result.add_argument("--workers", type=int, default=DEFAULT_WORKERS,
                        help=f"Maximum worker processes; 1 runs sequentially (default: {DEFAULT_WORKERS})")
    result.add_argument("--seed", type=int, default=DEFAULT_SEED)
    result.add_argument("--train-fraction", type=float,
                        help="Enable stratified train/validation evaluation, e.g. 0.8; "
                             "omitting this retains single-phase replay")
    result.add_argument("--split-seed", type=int,
                        help=f"Independent, fixed stratified split seed (default: {DEFAULT_SEED})")
    result.add_argument("--validation-runs", type=int,
                        help="Continuous passes over held-out images, reshuffled between passes "
                             f"(default: {DEFAULT_VALIDATION_RUNS})")
    result.add_argument("--interval", type=float, default=DEFAULT_INTERVAL_S)
    result.add_argument("--error-rate", type=float, default=DEFAULT_ERROR_RATE)
    result.add_argument("--max-retries", type=int, default=DEFAULT_MAX_RETRIES)
    result.add_argument("--spreading-factor", type=int, default=DEFAULT_SPREADING_FACTOR,
                        help="LoRa spreading factor, 7 through 12 (default: 7)")
    result.add_argument("--bandwidth-hz", type=int, default=BANDWIDTH_HZ,
                        help="LoRa bandwidth: 125000, 250000 or 500000 Hz (default: 500000)")
    result.add_argument("--coding-rate", type=int, default=CODING_RATE,
                        help="LoRa coding-rate denominator, 5 through 8 (default: 5 means 4/5)")
    result.add_argument("--preamble-symbols", type=int, default=PREAMBLE_SYMBOLS,
                        help="LoRa preamble length, 6 through 65535 symbols (default: 8)")
    result.add_argument("--duty-cycle-percent", type=float, default=DEFAULT_DUTY_CYCLE_PERCENT,
                        help="TX duty-cycle percentage, greater than 0 and at most 100 (default: 9)")
    result.add_argument("--duty-window-s", type=float, default=DEFAULT_DUTY_WINDOW_S,
                        help="Duty-cycle window in seconds, at least 60 (default: 10800)")
    result.add_argument("--initial-budget-s", type=float,
                        help="Initial airtime seconds for both radios (default: full duty-cycle capacity)")
    result.add_argument("--image-queue-bytes", type=int, default=DEFAULT_IMAGE_QUEUE_BYTES,
                        help="Image memory capacity, including the active transmission (default: 1 MiB)")
    result.add_argument("--result-queue-bytes", type=int, default=DEFAULT_RESULT_QUEUE_BYTES,
                        help="Result queue and batch-buffer capacity (default: 100 KiB)")
    result.add_argument("--threshold", "--threshold-min", type=float,
                        help=f"Fixed cutoff or adaptive lower bound "
                             f"(default: {DEFAULT_THRESHOLD_MIN}, 25%% offload threshold)")
    result.add_argument("--threshold-max", type=float, nargs="+",
                        default=[DEFAULT_ADAPTIVE_THRESHOLD_MAX],
                        help="Adaptive upper bound(s); only lower < upper pairs run (default: 1.0)")
    result.add_argument("--curvature", type=float, nargs="+", default=[DEFAULT_CURVATURE],
                        help="Positive exponential adaptation parameter(s) k (default: 3)")
    result.add_argument("--gain-bins", type=int, default=DEFAULT_GAIN_BINS,
                        help="Training confidence quantile bins for ExpectedGainDecision (default: 10)")
    result.add_argument("--quality", type=_quality, default=DEFAULT_QUALITY)
    result.add_argument("--sweep", action="store_true")
    result.add_argument("--thresholds", nargs="+", type=float,
                        help="Fixed thresholds or adaptive lower bounds in sweep mode")
    result.add_argument("--qualities", nargs="+", type=_quality,
                        help="Qualities in sweep mode (default: raw, 90 down to 15)")
    decision_group = result.add_mutually_exclusive_group()
    decision_group.add_argument("--decision",
                        help="Importable module:class; ThresholdDecision, LinearBudgetDecision, "
                             "ExponentialBudgetDecision, GreedyBudgetDecision, or "
                             "components.expected_gain:{ExpectedGainDecision, "
                             "LinearWithGainDecision, ExponentialWithGainDecision}")
    decision_group.add_argument("--decisions", nargs="+",
                               help="Compare multiple module:class policies on the same settings")
    result.add_argument("--plotter", default=DEFAULT_PLOTTER,
                        help="Importable module exposing plot_results(runs, output_dir)")
    result.add_argument("--plot-mode", choices=["auto", "overview", "all"], default="auto",
                        help="Built-in plots: auto uses overview for multiple configurations, "
                             "all for a single configuration (default: auto)")
    result.add_argument("--no-plots", action="store_true")
    return result


def parse_arguments(argv: list[str] | None) -> argparse.Namespace:
    argument_parser = parser()
    cli_args = argument_parser.parse_args(argv)
    if cli_args.config is None:
        args = cli_args
    else:
        config_args = argument_parser.parse_args(load_config_arguments(cli_args.config))
        if cli_args.decision is not None:
            config_args.decisions = None
        if cli_args.decisions is not None:
            config_args.decision = None
        args = argument_parser.parse_args(argv, namespace=config_args)
    if args.decision is None:
        args.decision = DEFAULT_DECISION
    args.decision = canonical_decision(args.decision)
    if args.decisions is not None:
        args.decisions = [canonical_decision(decision) for decision in args.decisions]
    if args.plotter == "plot_results":
        args.plotter = BUILTIN_PLOTTER
    if args.train_fraction is not None:
        if args.validation_runs is None:
            args.validation_runs = DEFAULT_VALIDATION_RUNS
        if args.split_seed is None:
            args.split_seed = DEFAULT_SEED
        if args.initial_budget_s is None:
            args.initial_budget_s = 0.0
    return args


def validate_arguments(args: argparse.Namespace) -> tuple[list[float], list[str]]:
    if args.workers < 1 or (os.name == "nt" and args.workers > 61):
        raise ValueError("--workers must be positive (maximum 61 on Windows)")
    if args.count is not None and args.count <= 0:
        raise ValueError("--count must be positive")
    if args.train_fraction is not None and not 0 < args.train_fraction < 1:
        raise ValueError("--train-fraction must be finite and strictly between 0 and 1")
    if args.train_fraction is None and args.split_seed is not None:
        raise ValueError("--split-seed requires --train-fraction")
    if args.validation_runs is not None:
        if args.validation_runs < 1:
            raise ValueError("--validation-runs must be a positive integer")
        if args.train_fraction is None:
            raise ValueError("--validation-runs requires --train-fraction")
    if not math.isfinite(args.interval) or args.interval <= 0:
        raise ValueError("--interval must be a positive finite number")
    if not 0 <= args.error_rate <= 1 or args.max_retries < 0:
        raise ValueError("--error-rate must be between 0 and 1 and --max-retries must be nonnegative")
    if not args.no_plots and args.plotter != BUILTIN_PLOTTER and args.plot_mode != "auto":
        raise ValueError("--plot-mode applies only to the built-in plotter")
    radio_settings(args)
    min_result_bytes = HEADER_BYTES + RESULT_BATCH_COUNT_BYTES + RESULT_RECORD_BYTES
    if args.image_queue_bytes < 0 or args.result_queue_bytes < min_result_bytes:
        raise ValueError(f"--image-queue-bytes must be nonnegative and "
                         f"--result-queue-bytes must be at least {min_result_bytes}")
    if not args.sweep and (args.qualities is not None or args.thresholds is not None):
        raise ValueError("--qualities and --thresholds require --sweep")
    if not args.sweep and len(args.threshold_max) > 1:
        raise ValueError("Multiple --threshold-max values require --sweep")
    if not args.sweep and len(args.curvature) > 1:
        raise ValueError("Multiple --curvature values require --sweep")
    decisions = args.decisions or [args.decision]
    if args.gain_bins < 1:
        raise ValueError("--gain-bins must be a positive integer")
    if any(decision in GAIN_DECISIONS for decision in decisions) and args.train_fraction is None:
        raise ValueError("Each expected-gain policy requires --train-fraction for training-only calibration")
    if len(set(decisions)) != len(decisions):
        raise ValueError("Duplicate decision algorithms are not supported")
    threshold = args.threshold
    if threshold is None:
        threshold = DEFAULT_THRESHOLD
    thresholds = (args.thresholds or [threshold]) if args.sweep else [threshold]
    qualities = (args.qualities or DEFAULT_QUALITIES) if args.sweep else [args.quality]
    if any(not 0 <= t <= 1 for t in thresholds):
        raise ValueError("Thresholds must be between 0 and 1")
    if any(not 0 < upper <= 1 for upper in args.threshold_max):
        raise ValueError("--threshold-max values must be finite numbers greater than 0 and at most 1")
    if (all(decision in BUDGET_ADAPTIVE_DECISIONS for decision in decisions)
            and not any(lower < upper for lower in thresholds for upper in args.threshold_max)):
        raise ValueError("No valid adaptive configurations: at least one lower bound must be "
                         "strictly less than --threshold-max (min < max)")
    if any(not math.isfinite(value) or value <= 0 for value in args.curvature):
        raise ValueError("--curvature values must be positive and finite")
    if (len(set(thresholds)) != len(thresholds) or len(set(qualities)) != len(qualities)
            or len(set(args.threshold_max)) != len(args.threshold_max)
            or len(set(args.curvature)) != len(args.curvature)):
        raise ValueError("Duplicate thresholds, upper bounds, curvatures or qualities are not supported")
    return thresholds, qualities


def build_config(args: argparse.Namespace, thresholds: list[float], qualities: list[str],
                  data: ExperimentData) -> dict[str, Any]:
    radio = radio_settings(args)
    decisions = args.decisions or [args.decision]
    config = {
        "source": str(args.source.resolve()), "timing_runs": [str(p.resolve()) for p in args.timing_runs],
        "count": len(data.edge), "seed": args.seed, "classification_interval_s": args.interval,
        "workers": args.workers,
        "error_rate": args.error_rate, "max_retries": args.max_retries,
        "image_queue_bytes": args.image_queue_bytes, "result_queue_bytes": args.result_queue_bytes,
        "thresholds": thresholds, "qualities": qualities, "decision": decisions[0],
        "plotter": None if args.no_plots else args.plotter, "plot_mode": args.plot_mode,
        "timings": asdict(data.timings),
        **asdict(radio), "initial_budget_s": radio.initial_balance_s,
        "budget_capacity_s": radio.budget_capacity_s, "budget_refill_s": radio.budget_refill_s,
        "budget_refill_period_s": PERIOD_S,
    }
    if data.baselines is not None:
        config["baseline_accuracies"] = data.baselines
    if len(decisions) > 1:
        config.pop("decision")
        config["decisions"] = decisions
    if args.train_fraction is not None:
        config["train_fraction"] = args.train_fraction
        config["split_seed"] = args.split_seed
        config["validation_runs"] = args.validation_runs
    if any(decision in GAIN_DECISIONS for decision in decisions):
        config["expected_gain"] = {"bins": args.gain_bins, "candidate_qualities": qualities}
    if any(decision in BUDGET_ADAPTIVE_DECISIONS for decision in decisions):
        config["adaptive_threshold_max"] = (args.threshold_max[0] if len(args.threshold_max) == 1
                                          else args.threshold_max)
        if any(decision in EXPONENTIAL_DECISIONS for decision in decisions):
            config["curvature"] = args.curvature[0] if len(args.curvature) == 1 else args.curvature
    return config


