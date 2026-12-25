"""Run one HI synthesis simulation or a reproducible parameter sweep."""

from __future__ import annotations

import argparse
import importlib
import json
from dataclasses import asdict, replace
from datetime import datetime
from pathlib import Path
from types import ModuleType
from typing import Any

from components.configuration import build_config, parse_arguments, validate_arguments
from components.decisions import load_policy
from components.evaluation import (frozen_settings, select_training_winners, split_manifest,
                                   stratified_split, validation_replay)
from components.expected_gain import GainCalibration
from components.hi_constants import BUILTIN_PLOTTER, GAIN_DECISIONS, HERE
from components.hi_io import ExperimentData, load_inputs, prepare_output, save_summary
from components.hi_sweep import run_sweep
from components.reporting import write_evaluation_report, write_reports


def _run_phase(args: argparse.Namespace, thresholds: list[float], qualities: list[str],
               decisions: list[str], data: ExperimentData, output: Path, config: dict[str, Any],
               plotter: ModuleType | None, *,
               selected_runs: list[dict[str, Any]] | None = None,
               plot_output: Path | None = None) -> list[dict[str, Any]]:
    prepare_output(output, config)
    runs = run_sweep(args, thresholds, qualities, decisions, data, output, selected_runs=selected_runs)
    save_summary(output, runs)
    if plotter is not None:
        print("Generating plots...", flush=True)
        plot_directory = output if plot_output is None else plot_output
        if args.plotter == BUILTIN_PLOTTER:
            plotter.plot_results(runs, plot_directory, plot_mode=args.plot_mode, config=config,
                                 records_dir=output)
        else:
            plotter.plot_results(runs, plot_directory)
    print("Writing result reports...", flush=True)
    write_reports(runs, config, output, plot_output=plot_output)
    return runs


def main(argv: list[str] | None = None) -> None:
    args = parse_arguments(argv)
    thresholds, qualities = validate_arguments(args)
    if args.source is None:
        raise ValueError("Specify --source for an Experiment 3 device run")
    decisions = args.decisions or [args.decision]
    for decision in decisions:
        load_policy(decision, args.curvature[0], threshold_max=args.threshold_max[0])
    plotter = None if args.no_plots else importlib.import_module(args.plotter)
    with_baselines = plotter is not None and args.plotter == BUILTIN_PLOTTER
    input_qualities = list(qualities)
    if args.train_fraction is not None and with_baselines and "raw" not in input_qualities:
        input_qualities.append("raw")
    data = load_inputs(args.source, args.timing_runs, input_qualities, args.count, args.seed,
                       with_baselines)
    output = args.output or HERE / "experiments" / datetime.now().strftime("hi-%Y%m%d-%H%M%S")
    config = build_config(args, thresholds, qualities, data)
    if args.train_fraction is None:
        _run_phase(args, thresholds, qualities, decisions, data, output, config, plotter)
    else:
        train, val = stratified_split(data, args.train_fraction, args.split_seed)
        config.update({"train_count": len(train.edge), "val_count": len(val.edge),
                       "split_strategy": "class_stratified"})
        prepare_output(output, config, create_results=False)
        manifest = split_manifest(train, val, args.train_fraction, args.split_seed)
        (output / "split.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        if any(decision in GAIN_DECISIONS for decision in decisions):
            calibration = GainCalibration.fit(train.edge, train.clouds, qualities, args.gain_bins)
            train = replace(train, gain_calibration=calibration)
            val = replace(val, gain_calibration=calibration)
            calibration_record = {
                **asdict(calibration), "training_images": [row["image"] for row in train.edge],
                "requested_bins": args.gain_bins,
            }
            (output / "expected_gain_calibration.json").write_text(
                json.dumps(calibration_record, indent=2), encoding="utf-8")
            print(f"Expected-gain calibration: {len(train.edge)} training images, "
                  f"{len(calibration.sample_counts)} nonempty confidence bins, "
                  f"{len(qualities)} candidate qualities; frozen for validation.", flush=True)
        print(f"Training: {len(train.edge)} images; validation: {len(val.edge)} images. "
              "Tuning uses training only.", flush=True)
        train_config = {**build_config(args, thresholds, qualities, train), "phase": "train"}
        train_runs = _run_phase(args, thresholds, qualities, decisions, train,
                                output / "train", train_config, plotter)
        winners = select_training_winners(train_runs)
        selected = frozen_settings(winners)
        (output / "selected_configurations.json").write_text(
            json.dumps(selected, indent=2), encoding="utf-8")
        replay, replay_manifest = validation_replay(val, args.validation_runs, args.seed)
        (output / "validation_replay.json").write_text(
            json.dumps(replay_manifest, indent=2), encoding="utf-8")
        print(f"Validation: evaluating {len(winners)} frozen training winner(s). "
              f"{args.validation_runs} continuous passes x {len(val.edge)} images = "
              f"{len(replay.edge)} classifications per winner.", flush=True)
        val_config = {**build_config(args, thresholds, qualities, replay), "phase": "val",
                      "unique_image_count": len(val.edge), "selected_configurations": selected}
        val_runs = _run_phase(args, thresholds, qualities, decisions, replay,
                              output / "val", val_config, plotter, selected_runs=winners,
                              plot_output=output)
        comparison = [{"summary": {"phase": phase, **run["summary"]}}
                      for phase, group in [("train", winners), ("val", val_runs)] for run in group]
        save_summary(output, comparison)
        write_evaluation_report(winners, val_runs, config, output)
    print(f"Results: {output.resolve()}")


if __name__ == "__main__":
    main()
