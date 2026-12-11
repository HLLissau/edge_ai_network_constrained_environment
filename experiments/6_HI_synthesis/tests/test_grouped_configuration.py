import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from components.hi_constants import DEFAULT_EDGE_RUN, DEFAULT_TIMING_RUNS
from components.hi_io import load_config_arguments


SCRIPT = Path(__file__).resolve().parents[1] / "run_experiment.py"


def test_grouped_and_flat_configs_produce_identical_outputs_with_cli_overrides(tmp_path):
    grouped = {
        "Simulation_settings": {"count": 3, "seed": 7, "interval": 0.1, "workers": 2},
        "Decision_settings": {
            "sweep": True,
            "decisions": ["decisions:ThresholdDecision", "decisions:LinearBudgetDecision",
                          "decisions:ExponentialBudgetDecision"],
            "thresholds": [0.6, 0.9], "threshold_max": [0.8, 0.97],
            "qualities": [50], "curvature": 2.5,
        },
        "Board_configurations": {"image_queue_bytes": 16384, "result_queue_bytes": 2048},
        "Radio_settings": {"error_rate": 0.01, "max_retries": 1},
        "Input_sources": {"source": str(DEFAULT_EDGE_RUN),
                          "timing_runs": [str(path) for path in DEFAULT_TIMING_RUNS]},
        "Output_settings": {"no_plots": True, "output": "from-file"},
    }
    flat = {key: value for group in grouped.values() for key, value in group.items()}
    for name, settings in [("flat", flat), ("grouped", grouped)]:
        path = tmp_path / f"{name}.json"
        path.write_text(json.dumps(settings))
        subprocess.run([
            sys.executable, str(SCRIPT), "--config", str(path),
            "--count", "1", "--threshold-max", "0.85", "0.99",
            "--output", str(tmp_path / name),
        ], check=True, capture_output=True, text=True, timeout=60)
    assert not (tmp_path / "from-file").exists()
    config = json.loads((tmp_path / "grouped" / "config.json").read_text())
    assert config["count"] == 1
    assert config["adaptive_threshold_max"] == [0.85, 0.99]
    assert config["curvature"] == 2.5
    assert config["image_queue_bytes"] == 16384
    assert config["error_rate"] == 0.01
    expected = {path.relative_to(tmp_path / "flat") for path in (tmp_path / "flat").rglob("*")
                if path.is_file()}
    actual = {path.relative_to(tmp_path / "grouped") for path in (tmp_path / "grouped").rglob("*")
              if path.is_file()}
    assert actual == expected
    for relative in expected:
        assert (tmp_path / "flat" / relative).read_bytes() == (
            tmp_path / "grouped" / relative).read_bytes(), relative


def test_grouped_paths_remain_relative_to_settings_file(tmp_path):
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps({
        "Input_sources": {"source": "..\\predictions", "timing_runs": ["timing one", "timing two"]},
        "Output_settings": {"output": "results"},
    }))
    arguments = load_config_arguments(settings)
    assert arguments[arguments.index("--source") + 1] == str((tmp_path / ".." / "predictions").resolve())
    timing_index = arguments.index("--timing-runs") + 1
    assert arguments[timing_index:timing_index + 2] == [
        str(tmp_path / "timing one"), str(tmp_path / "timing two")]
    assert arguments[arguments.index("--output") + 1] == str(tmp_path / "results")


@pytest.mark.parametrize("settings,message", [
    ({"Simulation_settings": []}, "must be a JSON object"),
    ({"simulation_settings": {"seed": 42}}, "Unknown configuration section"),
    ({"Radio_settings": {"bandwidth": 500000}}, "Unknown option(s) in Radio_settings"),
    ({"Board_configurations": {"seed": 42}}, "Unknown option(s) in Board_configurations"),
    ({"seed": 7, "Simulation_settings": {"seed": 42}}, "Duplicate configuration option"),
    ({"threshold": 0.7, "Decision_settings": {"threshold_min": 0.6}}, "Specify only one"),
    ({"Output_settings": {"no_plots": 1}}, "must be a JSON boolean"),
    ({"Decision_settings": {"curvature": []}}, "nonempty list"),
])
def test_grouped_config_rejects_malformed_misplaced_and_duplicate_settings(tmp_path, settings, message):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps(settings))
    with pytest.raises(ValueError) as error:
        load_config_arguments(path)
    assert message in str(error.value)
