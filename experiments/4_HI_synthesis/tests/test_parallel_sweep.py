import json
import os
import subprocess
import sys
from pathlib import Path

import pytest


SCRIPT = Path(__file__).resolve().parents[1] / "run_experiment.py"


def test_parallel_and_sequential_runs_save_identical_results_in_configuration_order(tmp_path, hi_source):
    command = [
        sys.executable, str(SCRIPT), "--source", str(hi_source), "--sweep", "--count", "8", "--no-plots",
        "--decisions", "decisions:ThresholdDecision", "decisions:LinearBudgetDecision",
        "decisions:ExponentialBudgetDecision", "decisions:GreedyBudgetDecision",
        "--thresholds", "0.6", "0.9",
        "--threshold-max", "0.6", "0.8", "0.97",
        "--curvature", "1", "3",
        "--qualities", "raw", "50", "--interval", "0.01", "--error-rate", "0.2",
        "--max-retries", "1",
    ]
    sequential = tmp_path / "sequential"
    parallel = tmp_path / "parallel"
    for workers, output in [(1, sequential), (2, parallel)]:
        result = subprocess.run(command + ["--workers", str(workers), "--output", str(output)],
                                check=True, capture_output=True, text=True, timeout=60)
        assert "24/24 (100.0%)" in result.stdout
        assert f"with {workers} worker(s)" in result.stdout
    expected_files = {path.relative_to(sequential) for path in sequential.rglob("*") if path.is_file()}
    actual_files = {path.relative_to(parallel) for path in parallel.rglob("*") if path.is_file()}
    assert actual_files == expected_files
    assert not list(sequential.rglob("*.png"))
    for relative in expected_files - {Path("config.json")}:
        assert (sequential / relative).read_bytes() == (parallel / relative).read_bytes(), relative
    sequential_config = json.loads((sequential / "config.json").read_text())
    parallel_config = json.loads((parallel / "config.json").read_text())
    assert sequential_config.pop("workers") == 1
    assert parallel_config.pop("workers") == 2
    assert sequential_config == parallel_config


def test_spawned_workers_import_plugins_and_run_concurrently(tmp_path, hi_source):
    markers = tmp_path / "workers"
    markers.mkdir()
    (tmp_path / "parallel_policy.py").write_text(
        "import os\nimport time\nfrom pathlib import Path\n"
        "class ConcurrentPolicy:\n"
        "    def __init__(self, threshold):\n"
        "        self.threshold = threshold\n"
        "    def decide(self, edge_record, confidence, state):\n"
        "        markers = Path(os.environ['WORKER_MARKERS'])\n"
        "        (markers / str(os.getpid())).touch()\n"
        "        deadline = time.monotonic() + 10\n"
        "        while len(list(markers.iterdir())) < 2:\n"
        "            if time.monotonic() > deadline:\n"
        "                raise RuntimeError('Second worker never started')\n"
        "            time.sleep(0.01)\n"
        "        return False\n",
        encoding="utf-8",
    )
    env = {**os.environ, "PYTHONPATH": str(tmp_path), "WORKER_MARKERS": str(markers)}
    output = tmp_path / "output"
    subprocess.run([
        sys.executable, str(SCRIPT), "--source", str(hi_source), "--workers", "2", "--sweep", "--thresholds", "0.8", "0.9",
        "--qualities", "50", "15", "--decision", "parallel_policy:ConcurrentPolicy",
        "--count", "1", "--no-plots", "--output", str(output),
    ], check=True, capture_output=True, text=True, env=env, timeout=60)
    assert len(list(markers.iterdir())) == 2
    assert (output / "summary.csv").is_file()


def test_parallel_worker_failure_is_reported_without_success_summary(tmp_path, hi_source):
    (tmp_path / "broken_policy.py").write_text(
        "class BrokenPolicy:\n"
        "    def __init__(self, threshold):\n"
        "        pass\n"
        "    def decide(self, edge_record, confidence, state):\n"
        "        raise ValueError('Intentional parallel policy failure')\n",
        encoding="utf-8",
    )
    output = tmp_path / "failed"
    result = subprocess.run([
        sys.executable, str(SCRIPT), "--source", str(hi_source), "--workers", "2", "--sweep", "--thresholds", "0.8", "0.9",
        "--qualities", "50", "--decision", "broken_policy:BrokenPolicy", "--count", "1",
        "--no-plots", "--output", str(output),
    ], capture_output=True, text=True, env={**os.environ, "PYTHONPATH": str(tmp_path)}, timeout=60)
    assert result.returncode != 0
    assert "Intentional parallel policy failure" in result.stderr
    assert "Results:" not in result.stdout
    assert "100.0%" not in result.stdout
    assert not (output / "summary.csv").exists()


@pytest.mark.parametrize("workers", ["0", "-1"])
def test_invalid_worker_count_fails_before_creating_output(tmp_path, workers):
    output = tmp_path / "invalid"
    result = subprocess.run([sys.executable, str(SCRIPT), "--workers", workers,
                             "--output", str(output)], capture_output=True, text=True, timeout=30)
    assert result.returncode != 0
    assert "--workers must be positive" in result.stderr
    assert not output.exists()
