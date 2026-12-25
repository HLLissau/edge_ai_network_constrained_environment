"""Default, replaceable plots for HI synthesis sweeps."""

from __future__ import annotations

from collections import defaultdict
import json
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .console_progress import PlotProgress
from .hi_constants import (ACCURACY_Y_LIMITS, ADAPTIVE_DECISIONS, DEFAULT_DECISION,
                           ERROR_RATE_Y_LIMITS, EXPECTED_GAIN_DECISION, GAIN_ADAPTIVE_DECISIONS,
                           GREEDY_DECISION)
from .reporting import best_runs_by_threshold, configuration_path, runs_by_adaptive_settings

if TYPE_CHECKING:
    from matplotlib.figure import Figure


def plot_results(runs: list[dict[str, Any]], output_dir: Path, *, plot_mode: str = "auto",
                 config: dict[str, Any] | None = None, records_dir: Path | None = None) -> None:
    if plot_mode not in ("auto", "overview", "all"):
        raise ValueError("plot_mode must be auto, overview or all")
    import matplotlib
    matplotlib.use("Agg")

    by_decision: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for run in runs:
        by_decision[run.get("decision", "HI")].append(run)
    multiple = runs[0].get("decision_count", len(by_decision)) > 1
    phase = config.get("phase") if config is not None else None
    validation = phase == "val"
    if validation and any(len(group) != 1 for group in by_decision.values()):
        raise ValueError("Validation plots require one frozen configuration per algorithm")
    overview = plot_mode == "overview" or (plot_mode == "auto" and len(runs) > 1)
    total = (len(by_decision) if overview else
             sum(1 if group[0]["decision"] == EXPECTED_GAIN_DECISION else 3
                 for group in by_decision.values()) if validation else
             sum(_model_plot_count(group) for group in by_decision.values())) + int(multiple)
    total += int(multiple and phase != "val")
    total += int(config is not None)
    total += int(validation)
    total += sum(decision in GAIN_ADAPTIVE_DECISIONS for decision in by_decision)
    progress = PlotProgress(total, output_dir)
    for number, group in enumerate(by_decision.values(), 1):
        directory = output_dir
        if multiple and not validation:
            directory = output_dir / f"decision_{group[0].get('model_index', number)}"
            directory.mkdir()
        prefix = f"decision_{group[0].get('model_index', number)}_" if multiple and validation else ""
        if group[0].get("decision") == EXPECTED_GAIN_DECISION:
            _plot_quality_selection(group, directory, progress, filename_prefix=prefix)
        elif overview:
            _plot_model_overview(group, directory, progress, filename_prefix=prefix)
        elif validation:
            _plot_decision_results(group, directory, progress, filename_prefix=prefix)
        else:
            _plot_model_results(group, directory, progress)
        if group[0].get("decision") in GAIN_ADAPTIVE_DECISIONS:
            best = max(group, key=lambda run: run["summary"]["accuracy_all"])
            _plot_quality_selection([best], directory, progress, filename_prefix=prefix)
    if multiple:
        _plot_algorithm_comparison(by_decision, output_dir, progress, phase=phase)
        if phase != "val":
            _plot_accuracy_distribution(by_decision, output_dir, progress)
    if config is not None:
        _plot_thresholds_over_time(by_decision, output_dir, config, progress,
                                   records_dir=records_dir)
        if validation:
            _plot_validation_budgets(by_decision, output_dir, config, progress)


def _model_plot_groups(runs: list[dict[str, Any]]) -> tuple[bool, list[list[dict[str, Any]]]]:
    by_settings = runs_by_adaptive_settings(runs)
    adaptive = runs[0]["summary"].get("threshold_max") is not None
    parameter_sweep = adaptive and (
        runs[0].get("upper_count", len(by_settings)) > 1 or runs[0].get("curvature_count", 1) > 1)
    return parameter_sweep, list(by_settings.values()) if parameter_sweep else [runs]


def _model_plot_count(runs: list[dict[str, Any]]) -> int:
    if runs[0].get("decision") == EXPECTED_GAIN_DECISION:
        return 1
    parameter_sweep, groups = _model_plot_groups(runs)
    total = int(parameter_sweep)
    for group in groups:
        thresholds = len({run["threshold"] for run in group})
        total += 3 * thresholds + int(thresholds > 1)
    return total


def _save_plot(figure: Figure, path: Path, progress: PlotProgress | None) -> None:
    import matplotlib.pyplot as plt

    try:
        figure.tight_layout()
        figure.savefig(path, dpi=150)
    finally:
        plt.close(figure)
    if progress is not None:
        progress.finish_plot()


def _plot_model_overview(runs: list[dict[str, Any]], output_dir: Path,
                         progress: PlotProgress | None = None, *,
                         filename_prefix: str = "") -> None:
    by_threshold: dict[float | None, list[dict[str, Any]]] = defaultdict(list)
    for run in runs:
        by_threshold[run["threshold"]].append(run)
    _plot_best_quality(by_threshold, output_dir, progress, filename_prefix=filename_prefix)


def _plot_model_results(runs: list[dict[str, Any]], output_dir: Path,
                        progress: PlotProgress | None = None) -> None:
    parameter_sweep, groups = _model_plot_groups(runs)
    if not parameter_sweep:
        _plot_decision_results(runs, output_dir, progress)
        return
    for number, group in enumerate(groups, 1):
        directory = output_dir
        if group[0].get("curvature_count", 1) > 1:
            directory = directory / f"curvature_{group[0]['curvature_index']}"
        if group[0].get("upper_count", len(groups)) > 1:
            directory = directory / f"upper_{group[0].get('upper_index', number)}"
        directory.mkdir(parents=True, exist_ok=True)
        _plot_decision_results(group, directory, progress)
    _plot_model_overview(runs, output_dir, progress)


def _plot_decision_results(runs: list[dict[str, Any]], output_dir: Path,
                           progress: PlotProgress | None = None, *,
                           filename_prefix: str = "") -> None:
    import matplotlib.pyplot as plt

    by_threshold: dict[float | None, list[dict[str, Any]]] = defaultdict(list)
    for run in runs:
        by_threshold[run["threshold"]].append(run)
    for number, (threshold, group) in enumerate(by_threshold.items(), 1):
        threshold_label = ("lower bound" if group[0]["summary"].get("threshold_max") is not None
                           else "threshold")
        description = "greedy budget-only offloading" if threshold is None else f"{threshold_label} {threshold:g}"
        prefix = filename_prefix + ("greedy" if threshold is None else f"threshold_{number}")
        path = output_dir / f"{prefix}_budget.png"
        if progress is not None:
            progress.start_plot(path)
        fig, ax = plt.subplots()
        for run in group:
            times, budgets = zip(*run["trace"])
            ax.step(times, budgets, where="post", label=str(run["summary"]["quality"]))
        ax.set(xlabel="Simulated time (s)", ylabel="Edge airtime budget (s)",
               title=f"Edge budget, {description}")
        ax.legend(title="Quality")
        _save_plot(fig, path, progress)

        for metric, ylabel, filename in (
            ("accuracy_all", "Accuracy (all classifications)", "accuracy"),
            ("missed_offload_rate", "Missed offload error rate", "error_rate"),
        ):
            path = output_dir / f"{prefix}_{filename}.png"
            if progress is not None:
                progress.start_plot(path)
            fig, ax = plt.subplots()
            labels = [str(run["summary"]["quality"]) for run in group]
            if metric == "missed_offload_rate":
                values = [
                    run["summary"]["missed_offloads"] / run["summary"]["HI_decisions"]
                    if run["summary"]["HI_decisions"] else None
                    for run in group
                ]
            else:
                values = [run["summary"][metric] for run in group]
            ax.plot(labels, values, marker="o",
                    label="HI accuracy" if metric == "accuracy_all" else ylabel)
            if len(labels) > 12:
                ax.tick_params(axis="x", labelrotation=90)
            if metric == "accuracy_all":
                baselines = group[0]["baseline_accuracies"]
                ax.axhline(baselines["edge_raw"], color="tab:orange", linestyle="--",
                           label=f"Mean edge accuracy ({baselines['edge_raw']:.2%})")
                ax.axhline(baselines["cloud_raw"], color="tab:green", linestyle="--",
                           label=f"Mean cloud raw accuracy ({baselines['cloud_raw']:.2%})")
                ax.legend()
            ax.set(xlabel="JPEG quality (raw is uncompressed)", ylabel=ylabel,
                   title=f"{ylabel}, {description}",
                   ylim=ACCURACY_Y_LIMITS if metric == "accuracy_all" else ERROR_RATE_Y_LIMITS)
            _save_plot(fig, path, progress)

    if len(by_threshold) > 1:
        _plot_best_quality(by_threshold, output_dir, progress, filename_prefix=filename_prefix)


def _plot_best_quality(by_threshold: dict[float | None, list[dict[str, Any]]], output_dir: Path,
                       progress: PlotProgress | None = None, *,
                       filename_prefix: str = "") -> None:
    import matplotlib.pyplot as plt

    all_runs = [run for group in by_threshold.values() for run in group]
    greedy = all_runs[0].get("decision") == GREEDY_DECISION
    path = output_dir / (filename_prefix + ("accuracy_by_quality.png" if greedy
                                          else "best_quality_by_threshold.png"))
    if progress is not None:
        progress.start_plot(path)
    fig, ax = plt.subplots()
    if greedy:
        ax.plot([str(run["summary"]["quality"]) for run in all_runs],
                [run["summary"]["accuracy_all"] for run in all_runs], marker="o")
        if len(all_runs) > 12:
            ax.tick_params(axis="x", labelrotation=90)
        ax.set(xlabel="JPEG quality (raw is uncompressed)", ylabel="Accuracy (all classifications)",
               title="Greedy offloading: accuracy by quality", ylim=ACCURACY_Y_LIMITS)
        _save_plot(fig, path, progress)
        return
    by_settings = runs_by_adaptive_settings(all_runs)
    for (upper, curvature), group in by_settings.items():
        upper_thresholds: dict[float | None, list[dict[str, Any]]] = defaultdict(list)
        for run in group:
            upper_thresholds[run["threshold"]].append(run)
        best_runs = best_runs_by_threshold(upper_thresholds)
        thresholds = [run["threshold"] for run in best_runs]
        accuracies = [run["summary"]["accuracy_all"] for run in best_runs]
        label = f"Upper {upper:g}" if upper is not None else None
        if curvature is not None:
            label = f"{label}, k={curvature:g}"
        ax.plot(thresholds, accuracies, marker="o", label=label)
        for threshold, accuracy, run in zip(thresholds, accuracies, best_runs):
            quality = run["summary"]["quality"]
            label = quality if quality in ("raw", "adaptive") else f"Q{quality}"
            ax.annotate(label, (threshold, accuracy), xytext=(0, 8),
                        textcoords="offset points", ha="center")
    upper, curvature = next(iter(by_settings))
    if len(by_settings) > 1:
        xlabel = "Adaptive lower bound"
        ax.legend(title="Adaptive settings")
    else:
        xlabel = (f"Adaptive lower bound (upper bound = {upper:g})"
                  if upper is not None else "HI threshold")
        if curvature is not None:
            xlabel += f", k={curvature:g}"
    ax.set(xlabel=xlabel, ylabel="Best accuracy (all classifications)",
           title="Best quality at each threshold", ylim=ACCURACY_Y_LIMITS)
    _save_plot(fig, path, progress)


def _decision_label(decision: str) -> str:
    short_names = {
        DEFAULT_DECISION: "threshold",
        ADAPTIVE_DECISIONS[0]: "linear",
        ADAPTIVE_DECISIONS[1]: "exponential",
        GREEDY_DECISION: "greedy",
        EXPECTED_GAIN_DECISION: "expected gain",
        GAIN_ADAPTIVE_DECISIONS[0]: "linearWithGain",
        GAIN_ADAPTIVE_DECISIONS[1]: "exponentialWithGain",
    }
    return short_names.get(decision, decision.rsplit(":", 1)[-1])


def _plot_quality_selection(runs: list[dict[str, Any]], output_dir: Path,
                            progress: PlotProgress | None = None, *,
                            filename_prefix: str = "") -> None:
    import matplotlib.pyplot as plt

    run, = runs
    usage = run["quality_usage"]
    counts = usage["offloaded_by_quality"]
    path = output_dir / f"{filename_prefix}quality_selection.png"
    if progress is not None:
        progress.start_plot(path)
    fig, ax = plt.subplots()
    bars = ax.bar(list(counts), list(counts.values()))
    if len(counts) > 12:
        ax.tick_params(axis="x", labelrotation=90)
    ax.bar_label(bars)
    ax.set(title=f"{_decision_label(run['decision'])}: offloaded images by selected quality",
           xlabel="JPEG quality (raw is uncompressed)", ylabel="Successfully offloaded images")
    fig.supxlabel(f"Overall accuracy: {run['summary']['accuracy_all']:.3%}; "
                  f"edge-only outcomes: {usage['edge_only']}.", fontsize=9)
    _save_plot(fig, path, progress)


def _accuracy_limits(accuracies: list[float]) -> tuple[float, float]:
    minimum, maximum = min(accuracies), max(accuracies)
    padding = max((maximum - minimum) * 0.1, 0.001)
    return max(0.0, minimum - padding), min(1.0, maximum + padding)


def _plot_algorithm_comparison(by_decision: dict[str, list[dict[str, Any]]],
                               output_dir: Path, progress: PlotProgress | None = None, *,
                               phase: str | None = None) -> None:
    import matplotlib.pyplot as plt

    path = output_dir / "decision_comparison.png"
    if progress is not None:
        progress.start_plot(path)
    fig, ax = plt.subplots()
    accuracies = []
    for decision, runs in by_decision.items():
        label = _decision_label(decision)
        if all(run["threshold"] is None for run in runs):
            accuracy = max(run["summary"]["accuracy_all"] for run in runs)
            ax.axhline(accuracy, linestyle="--", label=label)
            accuracies.append(accuracy)
            continue
        by_threshold: dict[float | None, list[dict[str, Any]]] = defaultdict(list)
        for run in runs:
            by_threshold[run["threshold"]].append(run)
        best_runs = best_runs_by_threshold(by_threshold)
        values = [run["summary"]["accuracy_all"] for run in best_runs]
        ax.plot([run["threshold"] for run in best_runs], values, marker="o", label=label)
        accuracies.extend(values)
    ax.set(xlabel="Threshold (lower bound for adaptive policies)",
           ylabel="Validation accuracy (all classifications)" if phase == "val"
                   else "Best accuracy (all classifications)",
           title="Held-out validation: training-selected settings" if phase == "val"
                 else "Decision algorithm comparison")
    ax.set_ylim(*_accuracy_limits(accuracies))
    ax.legend()
    _save_plot(fig, path, progress)


def _plot_accuracy_distribution(by_decision: dict[str, list[dict[str, Any]]], output_dir: Path,
                                 progress: PlotProgress | None = None) -> None:
    import matplotlib.pyplot as plt

    path = output_dir / "accuracy_by_algorithm_threshold_boxplot.png"
    if progress is not None:
        progress.start_plot(path)
    threshold_free = [decision for decision, runs in by_decision.items()
                      if all(run["threshold"] is None for run in runs)]
    thresholds = sorted({run["threshold"] for runs in by_decision.values()
                         for run in runs if run["threshold"] is not None})
    labels = [f"{threshold:g}" for threshold in thresholds]
    labels.extend(f"{_decision_label(decision)}\n(no threshold)" for decision in threshold_free)
    confidence_decisions = [decision for decision in by_decision if decision not in threshold_free]
    width = 0.8 / max(len(confidence_decisions), 1)
    fig, ax = plt.subplots(figsize=(max(10, len(labels) * 0.8), 6.5))
    accuracies = []
    for number, (decision, runs) in enumerate(by_decision.items()):
        if decision in threshold_free:
            samples = [[run["summary"]["accuracy_all"] for run in runs]]
            positions = [float(len(thresholds) + threshold_free.index(decision))]
        else:
            grouped: dict[float, list[float]] = defaultdict(list)
            for run in runs:
                grouped[run["threshold"]].append(run["summary"]["accuracy_all"])
            selected = [threshold for threshold in thresholds if threshold in grouped]
            samples = [grouped[threshold] for threshold in selected]
            offset = (confidence_decisions.index(decision) - (len(confidence_decisions) - 1) / 2) * width
            positions = [thresholds.index(threshold) + offset for threshold in selected]
        artists = ax.boxplot(samples, positions=positions, widths=width * 0.8,
                             patch_artist=True, manage_ticks=False, whis=1.5, showfliers=True,
                             boxprops={"facecolor": f"C{number % 10}", "alpha": 0.6},
                             medianprops={"color": "black"})
        artists["boxes"][0].set_label(_decision_label(decision))
        accuracies.extend(value for group in samples for value in group)
    ax.set_xticks(range(len(labels)), labels, rotation=45, ha="right")
    ax.set(xlabel="Threshold (lower bound for adaptive policies)",
           ylabel="Accuracy (all classifications)",
           title="Accuracy across settings by algorithm and threshold",
           xlim=(-0.5, len(labels) - 0.5))
    ax.set_ylim(*_accuracy_limits(accuracies))
    ax.set_axisbelow(True)
    ax.grid(axis="y", alpha=0.25)
    ax.legend(title="Algorithm", loc="upper left", bbox_to_anchor=(1.01, 1))
    fig.supxlabel(
        "Each sample is one tested quality/upper-bound/curvature configuration; sample counts may differ.\n"
        "Boxes: median and IQR. Whiskers: 1.5 IQR; outliers shown.\n"
        "Spread reflects sensitivity to settings, not repeated-seed uncertainty or held-out generalisation.",
        fontsize=9)
    _save_plot(fig, path, progress)


def _plot_validation_budgets(by_decision: dict[str, list[dict[str, Any]]], output_dir: Path,
                             config: dict[str, Any], progress: PlotProgress | None = None) -> None:
    import matplotlib.pyplot as plt

    path = output_dir / "budget_over_time.png"
    if progress is not None:
        progress.start_plot(path)
    fig, ax = plt.subplots(figsize=(13, 6.5))
    for decision, group in by_decision.items():
        run, = group
        times, budgets = zip(*run["trace"])
        ax.step([time / 60 for time in times], budgets, where="post",
                label=_decision_label(decision))
    pass_minutes = config["unique_image_count"] * config["classification_interval_s"] / 60
    for index in range(1, config["validation_runs"]):
        ax.axvline(index * pass_minutes, color="grey", linestyle=":", alpha=0.3)
    ax.set(title="Held-out validation: edge airtime budget over time",
           xlabel="Simulated time (minutes)", ylabel="Edge airtime budget (s)", xlim=(0, None))
    ax.legend(title="Frozen policy")
    ax.grid(alpha=0.25)
    fig.supxlabel("Budgets and queues continue across passes; dotted lines mark pass boundaries.",
                  fontsize=9)
    _save_plot(fig, path, progress)


def _plot_thresholds_over_time(by_decision: dict[str, list[dict[str, Any]]], output_dir: Path,
                               config: dict[str, Any], progress: PlotProgress | None = None, *,
                               records_dir: Path | None = None) -> None:
    import matplotlib.pyplot as plt

    path = output_dir / "thresholds_over_time_best_runs.png"
    if progress is not None:
        progress.start_plot(path)
    values = []
    curves = []
    latest = 0.0
    notes = []
    for decision, runs in by_decision.items():
        best = max(runs, key=lambda run: run["summary"]["accuracy_all"])
        records_path = configuration_path(
            best, config, output_dir if records_dir is None else records_dir) / "results.json"
        records = json.loads(records_path.read_text(encoding="utf-8"))
        times = [record["decision_time_s"] / 60 for record in records]
        thresholds = [record["decision_threshold"] for record in records]
        latest = max(latest, max(times))
        name = decision.rsplit(":", 1)[-1]
        if all(value is None for value in thresholds):
            notes.append(f"{name}: budget-only (no confidence threshold)." if decision == GREEDY_DECISION
                         else f"{name}: training-calibrated quality selection (no single cutoff)."
                         if decision == EXPECTED_GAIN_DECISION
                         else f"{name}: custom policy; confidence threshold unavailable.")
            continue
        if any(value is None or not 0 <= value <= 1 for value in thresholds):
            raise ValueError(f"Invalid confidence threshold in {records_path}")
        summary = best["summary"]
        if decision in GAIN_ADAPTIVE_DECISIONS:
            notes.append(f"{name}: selected-quality cutoff; edge-only decisions show the "
                         "maximum candidate cutoff.")
        upper = summary["threshold_max"]
        bounds = f"T={best['threshold']:g}" if upper is None else f"[{best['threshold']:g}, {upper:g}]"
        if summary.get("curvature") is not None:
            bounds += f", k={summary['curvature']:g}"
        curves.append((times, thresholds, "--" if upper is None else "-",
                       f"{name}: {bounds}, Q{summary['quality']} | accuracy {summary['accuracy_all']:.3%}"))
        values.extend(thresholds)
    fig, ax = plt.subplots(figsize=(13, 6.5))
    for times, thresholds, style, label in curves:
        ax.plot(times, thresholds, linewidth=1.1, linestyle=style, label=label)
    subtitle = ("Training-selected configurations (validation)" if config.get("phase") == "val"
                else "Highest-accuracy configuration per algorithm")
    ax.set(title=f"Decision threshold over simulated time\n{subtitle}",
           xlabel="Simulated time (minutes)", ylabel="Confidence threshold")
    ax.set_xlim(left=0)
    if latest > 0:
        ax.set_xlim(right=latest)
    if values:
        padding = max(0.005, (max(values) - min(values)) * 0.1)
        ax.set_ylim(max(0, min(values) - padding), min(1, max(values) + padding))
        ax.legend(loc="best")
    else:
        ax.set_ylim(0, 1)
    ax.grid(alpha=0.25)
    selection = ("Settings frozen from training; no validation tuning." if config.get("phase") == "val"
                 else "Accuracy ties use sweep order.")
    caption = [f"{selection} Lines connect decision-time samples.",
               "Adaptive thresholds include image airtime and queued reservations; budget eligibility is checked separately."]
    fig.supxlabel("\n".join(caption + notes), fontsize=9)
    _save_plot(fig, path, progress)
