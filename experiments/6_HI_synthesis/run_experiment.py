"""Run one HI synthesis simulation or a reproducible parameter sweep."""

from __future__ import annotations

import argparse
import importlib
from datetime import datetime

from components.configuration import build_config, parse_arguments, validate_arguments
from components.decisions import load_policy
from components.hi_constants import ADAPTIVE_DECISIONS, BUILTIN_PLOTTER, CAPACITY_S, HERE
from components.hi_io import load_inputs, prepare_output, save_summary
from components.hi_sweep import run_sweep
from components.reporting import write_reports


def main(argv: list[str] | None = None) -> None:
    args = parse_arguments(argv)
    thresholds, qualities = validate_arguments(args)
    decisions = args.decisions or [args.decision]
    for decision in decisions:
        load_policy(decision, args.curvature, threshold_max=args.threshold_max[0])
    plotter = None if args.no_plots else importlib.import_module(args.plotter)
    data = load_inputs(args.source, args.timing_runs, qualities, args.count, args.seed,
                       plotter is not None and args.plotter == BUILTIN_PLOTTER)
    output = args.output or HERE / "experiments" / datetime.now().strftime("hi-%Y%m%d-%H%M%S")
    first_args = argparse.Namespace(**{**vars(args), "decision": decisions[0]})
    config = build_config(first_args, thresholds, qualities, data)
    if len(decisions) > 1:
        config.pop("decision")
        config["decisions"] = decisions
        if any(decision in ADAPTIVE_DECISIONS for decision in decisions):
            config["adaptive_threshold_max"] = (args.threshold_max[0] if len(args.threshold_max) == 1
                                              else args.threshold_max)
            config["budget_capacity_s"] = CAPACITY_S
        if ADAPTIVE_DECISIONS[1] in decisions:
            config["curvature"] = args.curvature
    prepare_output(output, config)
    runs = run_sweep(args, thresholds, qualities, decisions, data, output)
    save_summary(output, runs)
    if plotter is not None:
        print("Generating plots...", flush=True)
        plotter.plot_results(runs, output)
    print("Writing result reports...", flush=True)
    write_reports(runs, config, output)
    print(f"Results: {output.resolve()}")


if __name__ == "__main__":
    main()
