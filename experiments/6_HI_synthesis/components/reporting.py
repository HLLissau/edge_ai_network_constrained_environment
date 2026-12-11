"""Select representative results and write template-based Markdown reports."""

from __future__ import annotations

import os
from collections import defaultdict
from pathlib import Path
from string import Template
from typing import Any
from urllib.parse import quote

from .hi_constants import ADAPTIVE_DECISIONS, CAPACITY_S, PERIOD_S, REFILL_S


def best_runs_by_threshold(by_threshold: dict[float, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    return [
        max(by_threshold[threshold], key=lambda run: run["summary"]["accuracy_all"])
        for threshold in sorted(by_threshold)
    ]


def runs_by_upper_bound(runs: list[dict[str, Any]]) -> dict[float | None, list[dict[str, Any]]]:
    groups: dict[float | None, list[dict[str, Any]]] = defaultdict(list)
    for run in runs:
        groups[run["summary"].get("threshold_max")].append(run)
    return groups


def _link(path: Path, directory: Path, label: str) -> str:
    relative = Path(os.path.relpath(path, directory)).as_posix()
    return f"[{label}]({quote(relative, safe='/')})"


def _threshold(summary: dict[str, Any]) -> str:
    if summary["threshold_max"] is not None:
        return f"[{summary['threshold_min']:g}, {summary['threshold_max']:g}]"
    return f"{summary['threshold']:g}"


def _seconds(value: float | None) -> str:
    return "N/A" if value is None else f"{value:.2f}"


def _configuration_path(run: dict[str, Any], config: dict[str, Any], output: Path) -> Path:
    directory = output / "results"
    if "decisions" in config:
        directory = directory / f"decision_{config['decisions'].index(run['decision']) + 1}"
    uppers = config.get("adaptive_threshold_max")
    if isinstance(uppers, list) and run["summary"]["threshold_max"] is not None:
        directory = directory / f"upper_{uppers.index(run['summary']['threshold_max']) + 1}"
    number = config["thresholds"].index(run["threshold"]) + 1
    return directory / f"threshold_{number}_quality_{run['summary']['quality']}"


def _settings(config: dict[str, Any], runs: list[dict[str, Any]]) -> str:
    lines = [
        f"- Configurations in this report: **{len(runs)}**.",
        f"- Images per configuration: **{config['count']}**; seed: **{config['seed']}**.",
        f"- Classification interval: {config['classification_interval_s']:g} s.",
        f"- Independent packet/ACK loss: {config['error_rate']:.2%}; "
        f"additional retries: {config['max_retries']}.",
        f"- Image/result queue limits: {config['image_queue_bytes']:,} / "
        f"{config['result_queue_bytes']:,} bytes.",
        f"- Airtime budgets: {CAPACITY_S:g} s initially and maximum; "
        f"refill {REFILL_S:g} s every {PERIOD_S:g} s.",
        f"- Threshold parameters: {', '.join(f'{value:g}' for value in config['thresholds'])}.",
        f"- Qualities: {', '.join(map(str, config['qualities']))}.",
        f"- Prediction source: `{config['source']}`.",
    ]
    upper_bounds = sorted({run["summary"]["threshold_max"] for run in runs
                           if run["summary"]["threshold_max"] is not None})
    if upper_bounds:
        lines.append(f"- Adaptive upper bound: {', '.join(f'{value:g}' for value in upper_bounds)}.")
    if "curvature" in config and any(run["decision"] == ADAPTIVE_DECISIONS[1] for run in runs):
        lines.append(f"- Exponential curvature: {config['curvature']:g}.")
    if "baseline_accuracies" in config:
        baselines = config["baseline_accuracies"]
        lines.append(f"- Full-source edge/raw-cloud references: "
                     f"{baselines['edge_raw']:.3%} / {baselines['cloud_raw']:.3%}.")
    return "\n".join(lines)


def _highlights(runs: list[dict[str, Any]], config: dict[str, Any],
                output: Path, directory: Path) -> str:
    best = max(runs, key=lambda run: run["summary"]["accuracy_all"])
    summary = best["summary"]
    ties = sum(run["summary"]["accuracy_all"] == summary["accuracy_all"] for run in runs)
    details = _link(_configuration_path(best, config, output) / "summary.json", directory, "details")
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
        details = _link(_configuration_path(run, config, output) / "summary.json", directory, "Summary")
        lines.append(
            f"| `{run['decision']}` | {_threshold(summary)} | {summary['quality']} | "
            f"{summary['accuracy_all']:.3%} | {summary['correct']:,} | {summary['offloaded']:,} | "
            f"{summary['edge_airtime_s']:.2f} | {_seconds(summary['mean_delivered_latency_s'])} | "
            f"{details} |")
    return "\n".join(lines)


def write_reports(runs: list[dict[str, Any]], config: dict[str, Any], output: Path) -> None:
    template = Template(Path(__file__).with_name("result_template.md").read_text(encoding="utf-8"))
    by_decision: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for run in runs:
        by_decision[run["decision"]].append(run)

    def save(directory: Path, title: str, group: list[dict[str, Any]],
             representatives: list[dict[str, Any]], artifacts: list[tuple[str, Path]],
             scope: str, *, recursive_plots: bool = False) -> None:
        directory.mkdir(exist_ok=True)
        paths = directory.rglob("*.png") if recursive_plots else directory.glob("*.png")
        plots = [_link(path, directory, path.relative_to(directory).as_posix()) for path in sorted(paths)]
        if plots:
            plot_text = "\n".join(f"- {link}" for link in plots)
        else:
            plot_text = ("Plotting disabled." if config["plotter"] is None
                         else "No PNG plots were produced by the selected plotter.")
        artifacts = [("Configuration", output / "config.json"),
                     ("Aggregate summary", output / "summary.csv"), *artifacts]
        text = template.substitute(
            title=title, scope=scope, settings=_settings(config, group),
            highlights=_highlights(group, config, output, directory),
            table=_table(representatives, config, output, directory), plots=plot_text,
            artifacts="\n".join(f"- {_link(path, directory, label)}" for label, path in artifacts),
        )
        (directory / "result.md").write_text(text, encoding="utf-8")

    model_reports = []
    model_winners = []
    multiple = "decisions" in config
    for decision, group in by_decision.items():
        number = config["decisions"].index(decision) + 1 if multiple else 1
        directory = output / f"decision_{number}" if multiple else output
        representatives = []
        for upper_group in runs_by_upper_bound(group).values():
            by_threshold: dict[float, list[dict[str, Any]]] = defaultdict(list)
            for run in upper_group:
                by_threshold[run["threshold"]].append(run)
            representatives.extend(best_runs_by_threshold(by_threshold))
        records = output / "results" / f"decision_{number}" if multiple else output / "results"
        save(directory, f"HI synthesis results: {decision}", group,
             representatives, [("All configuration records", records)],
             "One best-quality configuration per tested threshold/upper-bound pair is listed below. "
             "Adaptive pairs with min >= max are skipped.", recursive_plots=True)
        model_reports.append((decision, directory / "result.md"))
        model_winners.append(max(group, key=lambda run: run["summary"]["accuracy_all"]))
    if multiple:
        skipped = [decision for decision in config["decisions"] if decision not in by_decision]
        scope = ("Each row selects one algorithm's highest-accuracy configuration across its "
                 "tested bounds and qualities. Equal scores are ties, not evidence of superiority.")
        if skipped:
            scope += "\n\nNo valid adaptive bound pairs for: " + ", ".join(f"`{d}`" for d in skipped) + "."
        save(output, "HI synthesis: decision algorithm comparison", runs,
             model_winners, model_reports, scope)
