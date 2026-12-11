"""Default, replaceable plots for HI synthesis sweeps."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Any

from .hi_constants import ACCURACY_Y_LIMITS, ERROR_RATE_Y_LIMITS
from .reporting import best_runs_by_threshold, runs_by_upper_bound


def plot_results(runs: list[dict[str, Any]], output_dir: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")

    by_decision: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for run in runs:
        by_decision[run.get("decision", "HI")].append(run)
    if runs[0].get("decision_count", len(by_decision)) <= 1:
        _plot_model_results(runs, output_dir)
        return
    for number, group in enumerate(by_decision.values(), 1):
        directory = output_dir / f"decision_{group[0].get('model_index', number)}"
        directory.mkdir()
        _plot_model_results(group, directory)
    _plot_algorithm_comparison(by_decision, output_dir)


def _plot_model_results(runs: list[dict[str, Any]], output_dir: Path) -> None:
    by_upper = runs_by_upper_bound(runs)
    adaptive = runs[0]["summary"].get("threshold_max") is not None
    if not adaptive or runs[0].get("upper_count", len(by_upper)) <= 1:
        _plot_decision_results(runs, output_dir)
        return
    by_threshold: dict[float, list[dict[str, Any]]] = defaultdict(list)
    for number, group in enumerate(by_upper.values(), 1):
        directory = output_dir / f"upper_{group[0].get('upper_index', number)}"
        directory.mkdir()
        _plot_decision_results(group, directory)
        for run in group:
            by_threshold[run["threshold"]].append(run)
    _plot_best_quality(by_threshold, output_dir)


def _plot_decision_results(runs: list[dict[str, Any]], output_dir: Path) -> None:
    import matplotlib.pyplot as plt

    by_threshold: dict[float, list[dict[str, Any]]] = defaultdict(list)
    for run in runs:
        by_threshold[run["threshold"]].append(run)
    for number, (threshold, group) in enumerate(by_threshold.items(), 1):
        threshold_label = ("lower bound" if group[0]["summary"].get("threshold_max") is not None
                           else "threshold")
        fig, ax = plt.subplots()
        for run in group:
            times, budgets = zip(*run["trace"])
            ax.step(times, budgets, where="post", label=str(run["summary"]["quality"]))
        ax.set(xlabel="Simulated time (s)", ylabel="Edge airtime budget (s)",
               title=f"Edge budget, {threshold_label} {threshold:g}")
        ax.legend(title="Quality")
        fig.tight_layout()
        fig.savefig(output_dir / f"threshold_{number}_budget.png", dpi=150)
        plt.close(fig)

        for metric, ylabel, filename in (
            ("accuracy_all", "Accuracy (all classifications)", "accuracy"),
            ("missed_offload_rate", "Missed offload error rate", "error_rate"),
        ):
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
            if metric == "accuracy_all":
                baselines = group[0]["baseline_accuracies"]
                ax.axhline(baselines["edge_raw"], color="tab:orange", linestyle="--",
                           label=f"Mean edge accuracy ({baselines['edge_raw']:.2%})")
                ax.axhline(baselines["cloud_raw"], color="tab:green", linestyle="--",
                           label=f"Mean cloud raw accuracy ({baselines['cloud_raw']:.2%})")
                ax.legend()
            ax.set(xlabel="JPEG quality (raw is uncompressed)", ylabel=ylabel,
                   title=f"{ylabel}, {threshold_label} {threshold:g}",
                   ylim=ACCURACY_Y_LIMITS if metric == "accuracy_all" else ERROR_RATE_Y_LIMITS)
            fig.tight_layout()
            fig.savefig(output_dir / f"threshold_{number}_{filename}.png", dpi=150)
            plt.close(fig)

    if len(by_threshold) > 1:
        _plot_best_quality(by_threshold, output_dir)


def _plot_best_quality(by_threshold: dict[float, list[dict[str, Any]]], output_dir: Path) -> None:
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots()
    all_runs = [run for group in by_threshold.values() for run in group]
    by_upper = runs_by_upper_bound(all_runs)
    for upper, group in by_upper.items():
        upper_thresholds: dict[float, list[dict[str, Any]]] = defaultdict(list)
        for run in group:
            upper_thresholds[run["threshold"]].append(run)
        best_runs = best_runs_by_threshold(upper_thresholds)
        thresholds = [run["threshold"] for run in best_runs]
        accuracies = [run["summary"]["accuracy_all"] for run in best_runs]
        ax.plot(thresholds, accuracies, marker="o", label=f"Upper {upper:g}" if upper is not None else None)
        for threshold, accuracy, run in zip(thresholds, accuracies, best_runs):
            quality = run["summary"]["quality"]
            label = "raw" if quality == "raw" else f"Q{quality}"
            ax.annotate(label, (threshold, accuracy), xytext=(0, 8),
                        textcoords="offset points", ha="center")
    upper = next(iter(by_upper))
    if len(by_upper) > 1:
        xlabel = "Adaptive lower bound"
        ax.legend(title="Upper bound")
    else:
        xlabel = (f"Adaptive lower bound (upper bound = {upper:g})"
                  if upper is not None else "HI threshold")
    ax.set(xlabel=xlabel, ylabel="Best accuracy (all classifications)",
           title="Best quality at each threshold", ylim=ACCURACY_Y_LIMITS)
    fig.tight_layout()
    fig.savefig(output_dir / "best_quality_by_threshold.png", dpi=150)
    plt.close(fig)


def _plot_algorithm_comparison(by_decision: dict[str, list[dict[str, Any]]],
                               output_dir: Path) -> None:
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots()
    plotted_accuracies = []
    series = {}
    for decision, runs in by_decision.items():
        by_upper = runs_by_upper_bound(runs)
        for upper, group in by_upper.items():
            label = f"{decision} (upper {upper:g})" if len(by_upper) > 1 else decision
            series[label] = group
    for number, (decision, runs) in enumerate(series.items()):
        by_threshold: dict[float, list[dict[str, Any]]] = defaultdict(list)
        for run in runs:
            by_threshold[run["threshold"]].append(run)
        best_runs = best_runs_by_threshold(by_threshold)
        thresholds = [run["threshold"] for run in best_runs]
        accuracies = [run["summary"]["accuracy_all"] for run in best_runs]
        plotted_accuracies.extend(accuracies)
        line, = ax.plot(thresholds, accuracies, marker="o", label=decision)
        midpoint = (min(accuracies) + max(accuracies)) / 2
        for threshold, accuracy, run in zip(thresholds, accuracies, best_runs):
            quality = run["summary"]["quality"]
            above = accuracy < midpoint or accuracy == 0
            offset = 8 + 12 * number
            ax.annotate("raw" if quality == "raw" else f"Q{quality}",
                        (threshold, accuracy), xytext=(0, offset if above else -offset),
                        textcoords="offset points", ha="center",
                        va="bottom" if above else "top", color=line.get_color())
    upper_bounds = sorted({run["summary"]["threshold_max"]
                           for runs in by_decision.values() for run in runs
                           if run["summary"].get("threshold_max") is not None})
    xlabel = "Threshold (lower bound for adaptive policies)"
    if upper_bounds:
        xlabel = f"Threshold (adaptive lower bound; upper = {', '.join(f'{u:g}' for u in upper_bounds)})"
    ax.set(xlabel=xlabel,
           ylabel="Best accuracy (all classifications)",
           title="Decision algorithm comparison")
    minimum, maximum = min(plotted_accuracies), max(plotted_accuracies)
    padding = max((maximum - minimum) * 0.1, 0.001)
    ax.set_ylim(max(0.0, minimum - padding), min(1.0, maximum + padding))
    ax.legend()
    fig.tight_layout()
    fig.savefig(output_dir / "decision_comparison.png", dpi=150)
    plt.close(fig)
