"""Select representative results and write template-based Markdown reports."""

from __future__ import annotations

import os
from collections import defaultdict
from pathlib import Path
from string import Template
from typing import Any
from urllib.parse import quote

from .hi_constants import (EXPECTED_GAIN_DECISION, EXPONENTIAL_DECISIONS, GAIN_ADAPTIVE_DECISIONS,
                          GAIN_DECISIONS, GREEDY_DECISION)


def best_runs_by_threshold(by_threshold: dict[float | None, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    return [
        max(by_threshold[threshold], key=lambda run: run["summary"]["accuracy_all"])
        for threshold in sorted(by_threshold, key=lambda value: -1.0 if value is None else value)
    ]


def runs_by_adaptive_settings(
    runs: list[dict[str, Any]],
) -> dict[tuple[float | None, float | None], list[dict[str, Any]]]:
    groups: dict[tuple[float | None, float | None], list[dict[str, Any]]] = defaultdict(list)
    for run in runs:
        groups[(run["summary"].get("threshold_max"), run["summary"].get("curvature"))].append(run)
    return groups


def _link(path: Path, directory: Path, label: str) -> str:
    relative = Path(os.path.relpath(path, directory)).as_posix()
    return f"[{label}]({quote(relative, safe='/')})"


def _threshold(summary: dict[str, Any]) -> str:
    if summary["threshold"] is None:
        return ("N/A (expected gain)" if summary.get("decision") == EXPECTED_GAIN_DECISION
                else "N/A (budget only)")
    if summary["threshold_max"] is not None:
        curvature = summary.get("curvature")
        suffix = f", k={curvature:g}" if curvature is not None else ""
        return f"[{summary['threshold_min']:g}, {summary['threshold_max']:g}]{suffix}"
    return f"{summary['threshold']:g}"


def _seconds(value: float | None) -> str:
    return "N/A" if value is None else f"{value:.2f}"


def configuration_path(run: dict[str, Any], config: dict[str, Any], output: Path) -> Path:
    directory = output / "results"
    if "decisions" in config:
        directory = directory / f"decision_{config['decisions'].index(run['decision']) + 1}"
    if run["decision"] in (GREEDY_DECISION, EXPECTED_GAIN_DECISION):
        return directory / f"quality_{run['summary']['quality']}"
    curvatures = config.get("curvature")
    if isinstance(curvatures, list) and run["decision"] in EXPONENTIAL_DECISIONS:
        directory = directory / f"curvature_{curvatures.index(run['summary']['curvature']) + 1}"
    uppers = config.get("adaptive_threshold_max")
    if isinstance(uppers, list) and run["summary"]["threshold_max"] is not None:
        directory = directory / f"upper_{uppers.index(run['summary']['threshold_max']) + 1}"
    number = config["thresholds"].index(run["threshold"]) + 1
    return directory / f"threshold_{number}_quality_{run['summary']['quality']}"


def _settings(config: dict[str, Any], runs: list[dict[str, Any]]) -> str:
    lines = [
        f"- Configurations in this report: **{len(runs)}**.",
        f"- Classifications per configuration: **{config['count']}**; seed: **{config['seed']}**.",
        f"- Classification interval: {config['classification_interval_s']:g} s.",
        f"- Independent packet/ACK loss: {config['error_rate']:.2%}; "
        f"additional retries: {config['max_retries']}.",
        f"- Image/result queue limits: {config['image_queue_bytes']:,} / "
        f"{config['result_queue_bytes']:,} bytes.",
        f"- Radio: SF{config['spreading_factor']}, bandwidth {config['bandwidth_hz']:,} Hz, "
        f"coding rate 4/{config['coding_rate']}, preamble {config['preamble_symbols']} symbols.",
        f"- Duty cycle: {config['duty_cycle_percent']:g}% over {config['duty_window_s']:g} s.",
        f"- Airtime budgets: {config['initial_budget_s']:g} s initially; "
        f"maximum {config['budget_capacity_s']:g} s; refill {config['budget_refill_s']:g} s "
        f"every {config['budget_refill_period_s']:g} s.",
        f"- Threshold parameters: {', '.join(f'{value:g}' for value in config['thresholds'])}.",
        f"- Qualities: {', '.join(map(str, config['qualities']))}.",
        f"- Prediction source: `{config['source']}`.",
    ]
    upper_bounds = sorted({run["summary"]["threshold_max"] for run in runs
                           if run["summary"]["threshold_max"] is not None})
    if upper_bounds:
        lines.append(f"- Adaptive upper bound: {', '.join(f'{value:g}' for value in upper_bounds)}.")
    if any(run["decision"] == GREEDY_DECISION for run in runs):
        lines.append("- Greedy offloading ignores confidence and threshold bounds; one run per quality.")
    if any(run["decision"] in GAIN_DECISIONS for run in runs):
        lines.append(f"- Expected gain uses up to {config['expected_gain']['bins']} training-only "
                     "confidence quantile bins; each image selects its own affordable quality "
                     "by positive expected correctness gain per nominal airtime second. "
                     "Quality `adaptive` denotes this selection, not a JPEG quality number.")
    if any(run["decision"] in GAIN_ADAPTIVE_DECISIONS for run in runs):
        lines.append("- Budget-gated gain policies first apply the linear/exponential confidence "
                     "cutoff separately to each candidate quality, then rank eligible positive gains. "
                     "Recorded thresholds refer to the selected quality, or the maximum candidate "
                     "cutoff for edge-only decisions; all candidate cutoffs are saved in each record.")
    if "curvature" in config and any(run["decision"] in EXPONENTIAL_DECISIONS for run in runs):
        curvatures = config["curvature"]
        values = curvatures if isinstance(curvatures, list) else [curvatures]
        lines.append(f"- Exponential curvature: {', '.join(f'{value:g}' for value in values)}.")
    if "baseline_accuracies" in config:
        baselines = config["baseline_accuracies"]
        reference_scope = "Phase-specific" if "phase" in config else "Full-source"
        lines.append(f"- {reference_scope} edge/raw-cloud references: "
                     f"{baselines['edge_raw']:.3%} / {baselines['cloud_raw']:.3%}.")
    if "phase" in config:
        lines.append(f"- Evaluation phase: **{config['phase']}**.")
        if config["phase"] == "val":
            lines.append("- Only frozen training winners are evaluated; the listed grid is "
                         "retained for configuration indexing, not swept on validation.")
            lines.append(f"- Validation replay: **{config['validation_runs']} continuous passes** "
                         f"over **{config['unique_image_count']} unique held-out images**; "
                         "reshuffled between passes, without resetting budgets or queues.")
            lines.append("- Repeated images extend simulated time, not the independent sample size.")
    return "\n".join(lines)


def _highlights(runs: list[dict[str, Any]], config: dict[str, Any],
                output: Path, directory: Path) -> str:
    best = max(runs, key=lambda run: run["summary"]["accuracy_all"])
    summary = best["summary"]
    ties = sum(run["summary"]["accuracy_all"] == summary["accuracy_all"] for run in runs)
    details = _link(configuration_path(best, config, output) / "summary.json", directory, "details")
    undelivered = [run["summary"]["undelivered"] for run in runs]
    return "\n".join([
        f"- Highest accuracy: **{summary['accuracy_all']:.3%}** "
        f"({summary['correct']:,}/{summary['classifications']:,} correct).",
        f"- Representative: `{best['decision']}`, threshold/interval "
        f"**{_threshold(summary)}**, quality **{summary['quality']}** ({details}).",
        f"- Configurations at this accuracy: **{ties}**; ties use configured order.",
        f"- Representative delivery: {summary['delivered']:,}/{summary['classifications']:,}; "
        f"undelivered: {summary['undelivered']:,}.",
        f"- Representative offloads: {summary['offloaded']:,} delivered / "
        f"{summary['HI_decisions']:,} requested; missed: {summary['missed_offloads']:,}.",
        f"- Representative fallbacks: budget {summary['budget_fallbacks']:,}, "
        f"image memory {summary['memory_fallbacks']:,}, "
        f"failed image transfers {summary['failed_image_transfers']:,}; "
        f"dropped results: {summary['dropped_results']:,}.",
        f"- Representative TX airtime: {summary['edge_airtime_s']:.2f} s; "
        f"mean/max delivered latency: {_seconds(summary['mean_delivered_latency_s'])} / "
        f"{_seconds(summary['max_delivered_latency_s'])} s.",
        f"- Representative peak image/result queues: {summary['peak_image_queue_bytes']:,} / "
        f"{summary['peak_result_queue_bytes']:,} bytes.",
        f"- Undelivered results per configuration across this report: "
        f"{min(undelivered):,}-{max(undelivered):,}.",
    ])


def _table(runs: list[dict[str, Any]], config: dict[str, Any],
           output: Path, directory: Path) -> str:
    lines = [
        "| Model | Threshold / interval | Quality | Accuracy | Correct | Offloads | "
        "TX airtime (s) | Mean latency (s) | Data |",
        "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for run in runs:
        summary = run["summary"]
        details = _link(configuration_path(run, config, output) / "summary.json", directory, "Summary")
        lines.append(
            f"| `{run['decision']}` | {_threshold(summary)} | {summary['quality']} | "
            f"{summary['accuracy_all']:.3%} | {summary['correct']:,} | {summary['offloaded']:,} | "
            f"{summary['edge_airtime_s']:.2f} | {_seconds(summary['mean_delivered_latency_s'])} | "
            f"{details} |")
    return "\n".join(lines)


def write_reports(runs: list[dict[str, Any]], config: dict[str, Any], output: Path, *,
                   plot_output: Path | None = None) -> None:
    template = Template(Path(__file__).with_name("result_template.md").read_text(encoding="utf-8"))
    by_decision: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for run in runs:
        by_decision[run["decision"]].append(run)

    def save(directory: Path, title: str, group: list[dict[str, Any]],
             representatives: list[dict[str, Any]], artifacts: list[tuple[str, Path]],
             scope: str, *, recursive_plots: bool = False) -> None:
        directory.mkdir(exist_ok=True)
        if plot_output is None:
            paths = directory.rglob("*.png") if recursive_plots else directory.glob("*.png")
        else:
            paths = plot_output.glob("*.png")
        plots = [_link(path, directory, path.name if plot_output is not None
                       else path.relative_to(directory).as_posix()) for path in sorted(paths)]
        if plots:
            plot_text = "\n".join(f"- {link}" for link in plots)
        else:
            plot_text = ("Plotting disabled." if config["plotter"] is None
                         else "No PNG plots were produced by the selected plotter.")
        artifacts = [("Configuration", output / "config.json"),
                     ("Aggregate summary", output / "summary.csv"), *artifacts]
        phase = config.get("phase")
        if phase is not None:
            title += f" ({phase})"
        if phase == "val":
            scope = ("These configurations were selected using training accuracy and frozen "
                     "before validation. No settings are selected using these validation scores.")
        selection_note = (
            "Settings were selected only on training data; these validation scores were not "
            "used for selection. Repeated seeds are needed to measure run variability."
            if phase == "val" else
            "Settings were selected on this evaluation set and seed. Small differences "
            "require repeated seeds and held-out evaluation before claiming superiority.")
        text = template.substitute(
            title=title, scope=scope, settings=_settings(config, group),
            highlights=_highlights(group, config, output, directory),
            table=_table(representatives, config, output, directory), plots=plot_text,
            artifacts="\n".join(f"- {_link(path, directory, label)}" for label, path in artifacts),
            selection_note=selection_note,
        )
        (directory / "result.md").write_text(text, encoding="utf-8")

    model_reports = []
    model_winners = []
    multiple = "decisions" in config
    for decision, group in by_decision.items():
        number = config["decisions"].index(decision) + 1 if multiple else 1
        directory = output / f"decision_{number}" if multiple else output
        representatives = []
        for upper_group in runs_by_adaptive_settings(group).values():
            by_threshold: dict[float | None, list[dict[str, Any]]] = defaultdict(list)
            for run in upper_group:
                by_threshold[run["threshold"]].append(run)
            representatives.extend(best_runs_by_threshold(by_threshold))
        records = output / "results" / f"decision_{number}" if multiple else output / "results"
        save(directory, f"HI synthesis results: {decision}", group,
             representatives, [("All configuration records", records)],
             "One best-quality configuration per tested threshold/upper-bound/curvature combination "
             "is listed below. "
             "Adaptive pairs with min >= max are skipped.", recursive_plots=True)
        model_reports.append((decision, directory / "result.md"))
        model_winners.append(max(group, key=lambda run: run["summary"]["accuracy_all"]))
    if multiple:
        skipped = [decision for decision in config["decisions"] if decision not in by_decision]
        scope = ("Each row selects one algorithm's highest-accuracy configuration across its "
                 "tested bounds, curvatures and qualities. Equal scores are ties, not evidence of superiority.")
        if skipped:
            scope += "\n\nNo valid adaptive bound pairs for: " + ", ".join(f"`{d}`" for d in skipped) + "."
        save(output, "HI synthesis: decision algorithm comparison", runs,
             model_winners, model_reports, scope)


def write_evaluation_report(winners: list[dict[str, Any]], validation: list[dict[str, Any]],
                            config: dict[str, Any], output: Path) -> None:
    template = Template(Path(__file__).with_name("result_template.md").read_text(encoding="utf-8"))
    by_decision = {run["decision"]: run for run in validation}
    lines = [
        "| Model | Frozen threshold / interval | Quality | Train accuracy | Validation accuracy | Data |",
        "| --- | --- | --- | ---: | ---: | --- |",
    ]
    for winner in winners:
        val = by_decision[winner["decision"]]
        summary = winner["summary"]
        details = configuration_path(val, config, output / "val") / "summary.json"
        lines.append(
            f"| `{winner['decision']}` | {_threshold(summary)} | {summary['quality']} | "
            f"{summary['accuracy_all']:.3%} | {val['summary']['accuracy_all']:.3%} | "
            f"{_link(details, output, 'Validation summary')} |")
    artifacts = [(name, output / filename) for name, filename in [
        ("Configuration", "config.json"), ("Frozen winner comparison", "summary.csv"),
        ("Exact split membership", "split.json"), ("Frozen settings", "selected_configurations.json"),
        ("Validation replay order", "validation_replay.json"),
        ("Training results", "train/result.md"), ("Validation results", "val/result.md"),
    ]]
    if "expected_gain" in config:
        artifacts.append(("Frozen expected-gain calibration", output / "expected_gain_calibration.json"))
    settings = "\n".join([
        f"- Class-stratified split: **{config['train_fraction']:.0%} train / "
        f"{1 - config['train_fraction']:.0%} validation**; fixed split seed: **{config['split_seed']}**.",
        f"- Images: **{config['train_count']:,} train / {config['val_count']:,} validation**.",
        f"- Validation: **{config['validation_runs']} continuous passes**; "
        f"**{config['val_count'] * config['validation_runs']:,} classifications** per frozen policy.",
        "- Validation images are reshuffled between passes; budgets, queues and time carry over. "
        "Repetition does not add independent images.",
        f"- Both phases start independently with **{config['initial_budget_s']:g} s** airtime budget.",
        f"- Classification interval: {config['classification_interval_s']:g} s; "
        f"simulation seed: {config['seed']}.",
    ])
    text = template.substitute(
        title="HI synthesis: training selection and held-out validation",
        scope="Train means tuning the decision settings, not retraining the inference models. "
              "The full sweep runs only on train; one frozen winner per algorithm runs on validation.",
        settings=settings,
        highlights="- Winners maximise training accuracy; ties use configured sweep order.\n"
                   "- Validation accuracy does not select or replace these settings.\n"
                   "- Phase-specific accuracy references use only images in that phase.",
        table="\n".join(lines),
        plots="\n".join(
            [f"- {_link(path, output, path.name)}" for path in sorted(output.glob("*.png"))]
            + ["- " + _link(output / phase / "result.md", output, f"{phase} report")
               for phase in ["train", "val"]]),
        artifacts="\n".join(f"- {_link(path, output, label)}" for label, path in artifacts),
        selection_note="Validation images are disjoint from tuning images. Repeated seeds and "
                       "additional data are needed to assess stability and generalisation.")
    (output / "result.md").write_text(text, encoding="utf-8")
