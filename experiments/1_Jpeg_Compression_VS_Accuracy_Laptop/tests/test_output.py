import csv
import json
import sys
from pathlib import Path
from unittest.mock import patch

import matplotlib
matplotlib.use("Agg")

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import plot_comparison
import run_experiment


def test_runner_uses_named_profile_output(tmp_path):
    dataset = tmp_path / "input"
    dataset.mkdir()
    (dataset / "image.jpg").touch()
    base = tmp_path / "runs"
    settings = tmp_path / "profile.json"
    settings.write_text('{"schema_version": 1, "profile": "example"}', encoding="utf-8")
    args = ["run_experiment", "--settings", str(settings), "--run", "first"]
    with patch.object(sys, "argv", args), \
         patch.object(run_experiment, "DATA_PATH", dataset), \
         patch.object(run_experiment, "OUTPUT_BASE", base), \
         patch.object(run_experiment, "QUALITIES", [10]), \
         patch.object(run_experiment.subprocess, "run") as run, \
         patch.object(run_experiment.subprocess, "check_output", return_value="0.5"):
        run_experiment.main()
    output = base / "example" / "first"
    assert json.loads((output / "settings.json").read_text())["profile"] == "example"
    with (output / "metrics.csv").open(newline="") as handle:
        assert [row["Quality"] for row in csv.DictReader(handle)] == ["original", "quality_10"]
    assert all(str(output) in " ".join(call.args[0]) for call in run.call_args_list)


def test_plot_reads_and_writes_selected_run(tmp_path):
    results = tmp_path / "results"
    results.mkdir()
    (tmp_path / "metrics.csv").write_text("Quality,Accuracy\noriginal,1\nquality_10,0.5\n")
    for name in ("original", "quality_10"):
        (results / f"{name}.json").write_text(
            '[{"true_label": "dog", "prediction": "dog"}]', encoding="utf-8"
        )
    plot_comparison.main(tmp_path)
    assert (tmp_path / "accuracy_line.png").is_file()
    assert (tmp_path / "accuracy_with_spread.png").is_file()
