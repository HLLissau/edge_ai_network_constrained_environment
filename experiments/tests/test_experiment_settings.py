import argparse
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common import experiment_settings


def arguments(*values):
    parser = argparse.ArgumentParser()
    experiment_settings.add_output_arguments(parser)
    return parser.parse_args(values)


def test_profile_run_and_snapshot(tmp_path):
    output = experiment_settings.prepare_output(arguments("--run", "first"), tmp_path)
    assert output == tmp_path / "imagewoof" / "first"
    assert json.loads((output / "settings.json").read_text()) == experiment_settings.effective_settings(
        experiment_settings.DEFAULT_SETTINGS
    )
    with pytest.raises(FileExistsError):
        experiment_settings.prepare_output(arguments("--run", "first"), tmp_path)
    assert experiment_settings.prepare_output(arguments("--output", str(output)), tmp_path) == output


def test_automatic_runs_do_not_overwrite(tmp_path):
    first = experiment_settings.prepare_output(arguments(), tmp_path)
    second = experiment_settings.prepare_output(arguments(), tmp_path)
    assert first != second
    assert first.parent == second.parent == tmp_path / "imagewoof"


@pytest.mark.parametrize("name", ["../other", "", "a/b", "CON", "a.b"])
def test_invalid_profile_or_run_name(tmp_path, name):
    with pytest.raises(ValueError, match="Invalid profile or run name"):
        experiment_settings.prepare_output(arguments("--run", name), tmp_path)
    path = tmp_path / "settings.json"
    profile = experiment_settings.effective_settings(experiment_settings.DEFAULT_SETTINGS)
    profile["profile"] = name
    path.write_text(json.dumps(profile), encoding="utf-8")
    with pytest.raises(ValueError, match="Invalid profile or run name"):
        experiment_settings.effective_settings(path)


def test_rejects_mismatched_resume_and_unknown_settings(tmp_path):
    first = experiment_settings.prepare_output(arguments("--run", "first"), tmp_path)
    settings = tmp_path / "other.json"
    profile = experiment_settings.effective_settings(experiment_settings.DEFAULT_SETTINGS)
    profile["profile"] = "other"
    settings.write_text(json.dumps(profile), encoding="utf-8")
    with pytest.raises(ValueError, match="different settings"):
        experiment_settings.prepare_output(arguments("--settings", str(settings), "--output", str(first)), tmp_path)
    profile["unexpected"] = True
    settings.write_text(json.dumps(profile), encoding="utf-8")
    with pytest.raises(ValueError, match="expected only"):
        experiment_settings.effective_settings(settings)


def test_quality_settings_are_required(tmp_path):
    profile = experiment_settings.effective_settings(experiment_settings.DEFAULT_SETTINGS)
    del profile["experiments"]
    path = tmp_path / "profile.json"
    path.write_text(json.dumps(profile), encoding="utf-8")
    with pytest.raises(ValueError, match="expected only"):
        experiment_settings.effective_settings(path)


@pytest.mark.parametrize("experiments", [
    None, {}, {"jpeg_accuracy": {}}, {"jpeg_accuracy": {"qualities": []}},
    {"jpeg_accuracy": {"qualities": [1]}}, {"jpeg_accuracy": {"qualities": [101]}},
    {"jpeg_accuracy": {"qualities": [True]}}, {"jpeg_accuracy": {"qualities": [10.5]}},
    {"jpeg_accuracy": {"qualities": [10], "extra": 1}}, {"unknown": {}},
])
def test_invalid_experiment_quality_settings_are_rejected(tmp_path, experiments):
    profile = experiment_settings.effective_settings(experiment_settings.DEFAULT_SETTINGS)
    profile["experiments"] = experiments
    path = tmp_path / "profile.json"
    path.write_text(json.dumps(profile), encoding="utf-8")
    with pytest.raises(ValueError):
        experiment_settings.effective_settings(path)
