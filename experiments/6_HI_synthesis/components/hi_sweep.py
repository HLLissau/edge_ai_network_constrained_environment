"""Run independent simulation configurations in a bounded process pool."""

from __future__ import annotations

import argparse
import multiprocessing
from concurrent.futures import FIRST_COMPLETED, Future, ProcessPoolExecutor, wait
from dataclasses import dataclass
from itertools import islice
from pathlib import Path
from typing import Any

from .console_progress import SweepProgress
from .decisions import GreedyBudgetDecision, load_policy
from .hi_constants import ADAPTIVE_DECISIONS, GREEDY_DECISION
from .hi_io import ExperimentData, save_run
from .simulation import Simulation


@dataclass(frozen=True)
class Configuration:
    model_index: int
    threshold_index: int
    quality_index: int
    decision: str
    threshold: float | None
    quality: str
    upper_index: int
    threshold_max: float | None
    directory: Path


_worker_args: argparse.Namespace | None = None
_worker_data: ExperimentData | None = None


def _initialize_worker(args: argparse.Namespace, data: ExperimentData) -> None:
    global _worker_args, _worker_data
    _worker_args = args
    _worker_data = data


def _run_worker(configuration: Configuration) -> dict[str, Any]:
    if _worker_args is None or _worker_data is None:
        raise RuntimeError("Simulation worker was not initialized")
    return _run_configuration(configuration, _worker_args, _worker_data)


def _run_configuration(configuration: Configuration, args: argparse.Namespace,
                       data: ExperimentData) -> dict[str, Any]:
    if configuration.decision == GREEDY_DECISION:
        policy = GreedyBudgetDecision()
    else:
        if configuration.threshold is None:
            raise ValueError("Confidence-based policies require a threshold")
        if configuration.threshold_max is None:
            policy = load_policy(configuration.decision, args.curvature)(configuration.threshold)
        else:
            policy = load_policy(configuration.decision, args.curvature,
                                 threshold_max=configuration.threshold_max)(configuration.threshold)
    sim = Simulation(data.edge, data.clouds[configuration.quality], configuration.quality,
                     policy, data.timings, args.seed, args.interval, args.error_rate,
                     args.max_retries, image_queue_bytes=args.image_queue_bytes,
                     result_queue_bytes=args.result_queue_bytes,
                     spreading_factor=args.spreading_factor, bandwidth_hz=args.bandwidth_hz,
                     coding_rate=args.coding_rate, preamble_symbols=args.preamble_symbols,
                     duty_cycle_percent=args.duty_cycle_percent, duty_window_s=args.duty_window_s,
                     initial_budget_s=args.initial_budget_s)
    records, summary, trace = sim.run()
    adaptive = configuration.threshold_max is not None
    summary["threshold"] = configuration.threshold
    summary["decision"] = configuration.decision
    summary["threshold_min"] = configuration.threshold if adaptive else None
    summary["threshold_max"] = configuration.threshold_max
    save_run(configuration.directory, records, summary, trace)
    run = {"decision": configuration.decision, "threshold": configuration.threshold,
           "summary": summary, "trace": trace,
           "model_index": configuration.model_index,
           "decision_count": len(args.decisions or [args.decision]),
           "upper_index": configuration.upper_index, "upper_count": len(args.threshold_max)}
    if data.baselines is not None:
        run["baseline_accuracies"] = data.baselines
    return run


def run_sweep(args: argparse.Namespace, thresholds: list[float], qualities: list[str],
              decisions: list[str], data: ExperimentData, output: Path, *,
              selected_runs: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    configurations = []
    skipped = 0
    for model_index, decision in enumerate(decisions, 1):
        directory = output / "results"
        if len(decisions) > 1:
            directory = directory / f"decision_{model_index}"
        adaptive = decision in ADAPTIVE_DECISIONS
        greedy = decision == GREEDY_DECISION
        uppers = list(enumerate(args.threshold_max, 1)) if adaptive else [(0, None)]
        model_count = len(configurations)
        for upper_index, upper in uppers:
            model_thresholds = [(0, None)] if greedy else list(enumerate(thresholds, 1))
            for threshold_index, threshold in model_thresholds:
                if upper is not None and threshold is not None and threshold >= upper:
                    skipped += len(qualities)
                    continue
                parent = directory
                if adaptive and len(args.threshold_max) > 1:
                    parent = parent / f"upper_{upper_index}"
                for quality_index, quality in enumerate(qualities, 1):
                    name = f"quality_{quality}" if greedy else f"threshold_{threshold_index}_quality_{quality}"
                    configurations.append(Configuration(
                        model_index, threshold_index, quality_index, decision, threshold, quality,
                        upper_index, upper, parent / name))
        if len(configurations) == model_count:
            print(f"Skipping {decision}: no lower/upper pairs satisfy min < max.", flush=True)

    if skipped:
        print(f"Skipping {skipped} adaptive configurations where min >= max.", flush=True)
    if selected_runs is not None:
        selected = {(run["decision"], run["threshold"], run["summary"]["threshold_max"],
                     run["summary"]["quality"]) for run in selected_runs}
        configurations = [configuration for configuration in configurations
                          if (configuration.decision, configuration.threshold,
                              configuration.threshold_max, configuration.quality) in selected]
        if len(configurations) != len(selected_runs) or len(selected) != len(selected_runs):
            raise ValueError("Frozen training winners do not match unique scheduled configurations")
    if not configurations:
        raise ValueError("No configurations scheduled")
    for configuration in configurations:
        configuration.directory.parent.mkdir(parents=True, exist_ok=True)

    workers = min(args.workers, len(configurations))
    print(f"Running {len(configurations)} configurations with {workers} worker(s).", flush=True)
    progress = SweepProgress(decisions, thresholds, qualities,
                             upper_bounds=args.threshold_max, total=len(configurations))
    if workers == 1:
        runs = []
        for configuration in configurations:
            progress.start_run(configuration.model_index, configuration.threshold_index,
                               configuration.quality_index, configuration.upper_index)
            run = _run_configuration(configuration, args, data)
            progress.finish_run(run["summary"], configuration.model_index,
                                configuration.threshold_index, configuration.quality_index,
                                configuration.upper_index)
            runs.append(run)
        return runs

    runs_by_index: dict[int, dict[str, Any]] = {}
    pending: dict[Future[dict[str, Any]], int] = {}
    remaining = iter(enumerate(configurations))
    # Spawn also on non-Windows hosts so plugins and worker state use one execution model.
    with ProcessPoolExecutor(max_workers=workers, mp_context=multiprocessing.get_context("spawn"),
                             initializer=_initialize_worker, initargs=(args, data)) as executor:
        def submit(index: int, configuration: Configuration) -> None:
            pending[executor.submit(_run_worker, configuration)] = index
            progress.start_run(configuration.model_index, configuration.threshold_index,
                               configuration.quality_index, configuration.upper_index)

        for index, configuration in islice(remaining, workers):
            submit(index, configuration)
        while pending:
            completed, _ = wait(pending, return_when=FIRST_COMPLETED)
            for future in sorted(completed, key=lambda future: pending[future]):
                index = pending.pop(future)
                run = future.result()
                runs_by_index[index] = run
                configuration = configurations[index]
                progress.finish_run(run["summary"], configuration.model_index,
                                    configuration.threshold_index, configuration.quality_index,
                                    configuration.upper_index)
            for index, configuration in islice(remaining, len(completed)):
                submit(index, configuration)
    return [runs_by_index[index] for index in range(len(configurations))]
