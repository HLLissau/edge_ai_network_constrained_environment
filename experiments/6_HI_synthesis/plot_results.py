"""Default, replaceable plots for HI synthesis sweeps."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Any

from hi_constants import ACCURACY_Y_LIMITS, ERROR_RATE_Y_LIMITS


def plot_results(runs: list[dict[str, Any]], output_dir: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    by_threshold: dict[float, list[dict[str, Any]]] = defaultdict(list)
    for run in runs:
        by_threshold[run["threshold"]].append(run)
    for number, (threshold, group) in enumerate(by_threshold.items(), 1):
        fig, ax = plt.subplots()
        for run in group:
            times, budgets = zip(*run["trace"])
            ax.step(times, budgets, where="post", label=str(run["summary"]["quality"]))
        ax.set(xlabel="Simulated time (s)", ylabel="Edge airtime budget (s)",
               title=f"Edge budget, threshold {threshold:g}")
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
                   title=f"{ylabel}, threshold {threshold:g}",
                   ylim=ACCURACY_Y_LIMITS if metric == "accuracy_all" else ERROR_RATE_Y_LIMITS)
            fig.tight_layout()
            fig.savefig(output_dir / f"threshold_{number}_{filename}.png", dpi=150)
            plt.close(fig)
