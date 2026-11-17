"""Validated settings shared by the independent experiment runners."""

from __future__ import annotations

import argparse
import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path

from imagewoof_resnet50.imagewoof_classes import IMAGEWOOF_CLASSES

DEFAULT_SETTINGS = Path(__file__).resolve().parent / "settings" / "imagewoof.json"
ROOT = Path(__file__).resolve().parent.parent
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*\Z")
_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
             *(f"LPT{i}" for i in range(1, 10))}
IMAGENET_KERAS_ARCHITECTURES = {"ResNet50", "ConvNeXtTiny", "ConvNeXtBase"}


def safe_name(value: str) -> str:
    if not _NAME.fullmatch(value) or value.upper() in _RESERVED:
        raise ValueError(f"Invalid profile or run name: {value!r}")
    return value


def load_settings(path: Path) -> dict:
    settings = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(settings, dict) or type(settings.get("schema_version")) is not int:
        raise ValueError(f"{path}: unsupported settings schema version")
    version = settings["schema_version"]
    expected = {"schema_version", "profile"} if version == 1 else {
        "schema_version", "profile", "dataset", "classes", "edge", "cloud",
    }
    if version not in (1, 2):
        raise ValueError(f"{path}: unsupported settings schema version")
    if set(settings) != expected:
        raise ValueError(f"{path}: expected only {', '.join(sorted(expected))}")
    if not isinstance(settings["profile"], str):
        raise ValueError(f"{path}: profile must be a string")
    safe_name(settings["profile"])
    if version == 1:
        return settings
    if not isinstance(settings["dataset"], str) or not settings["dataset"].strip():
        raise ValueError(f"{path}: dataset must be a non-empty path")
    edge = settings["edge"]
    if not isinstance(edge, dict) or set(edge) != {"model", "config"} or any(
        not isinstance(edge[key], str) or not edge[key].strip() for key in ("model", "config")
    ):
        raise ValueError(f"{path}: edge must contain non-empty model and config paths")
    cloud = settings["cloud"]
    if not isinstance(cloud, dict) or not isinstance(cloud.get("type"), str) or cloud["type"] not in {
        "imagenet_resnet50", "imagenet_keras", "keras",
    }:
        raise ValueError(f"{path}: cloud type must be imagenet_resnet50, imagenet_keras or keras")
    cloud_fields = (
        {"type"} if cloud["type"] == "imagenet_resnet50" else
        {"type", "architecture"} if cloud["type"] == "imagenet_keras" else
        {"type", "model", "preprocessing", "output"}
    )
    if set(cloud) != cloud_fields:
        raise ValueError(f"{path}: invalid cloud settings")
    if cloud["type"] == "imagenet_keras":
        if not isinstance(cloud["architecture"], str) or cloud["architecture"] not in IMAGENET_KERAS_ARCHITECTURES:
            raise ValueError(
                f"{path}: ImageNet Keras architecture must be one of "
                f"{', '.join(sorted(IMAGENET_KERAS_ARCHITECTURES))}"
            )
    if cloud["type"] == "keras":
        if not isinstance(cloud["model"], str) or not cloud["model"].lower().endswith(".keras"):
            raise ValueError(f"{path}: custom cloud model must be a .keras file")
        if not isinstance(cloud["preprocessing"], str) or cloud["preprocessing"] not in {"resnet50", "unit_range", "none"}:
            raise ValueError(f"{path}: invalid cloud preprocessing")
        if not isinstance(cloud["output"], str) or cloud["output"] not in {"probabilities", "logits"}:
            raise ValueError(f"{path}: cloud output must be probabilities or logits")
    classes = settings["classes"]
    if not isinstance(classes, list) or not classes:
        raise ValueError(f"{path}: classes must be a non-empty ordered list")
    names, folders, indices = set(), set(), set()
    for item in classes:
        fields = {"name", "folder"} if cloud["type"] == "keras" else {
            "name", "folder", "imagenet_index",
        }
        if not isinstance(item, dict) or set(item) != fields:
            raise ValueError(f"{path}: invalid class fields")
        name, folder = item["name"], item["folder"]
        if not isinstance(name, str) or not name.strip() or name != name.strip():
            raise ValueError(f"{path}: class name must be non-empty without surrounding whitespace")
        if not isinstance(folder, str) or not folder.strip() or folder in {".", ".."} or any(
            c in folder for c in "/\\"
        ):
            raise ValueError(f"{path}: class folder must be a single folder name")
        if name in names or folder in folders:
            raise ValueError(f"{path}: class names and folders must be unique")
        names.add(name)
        folders.add(folder)
        if cloud["type"] != "keras":
            index = item["imagenet_index"]
            if type(index) is not int or not 0 <= index < 1000 or index in indices:
                raise ValueError(f"{path}: ImageNet indices must be unique integers from 0 to 999")
            indices.add(index)
    if any(item["folder"] in names and item["folder"] != item["name"] for item in classes):
        raise ValueError(f"{path}: class folder conflicts with another class name")
    return settings


def effective_settings(path: Path) -> dict:
    settings = load_settings(path)
    if settings["schema_version"] == 1:
        defaults = load_settings(DEFAULT_SETTINGS)
        defaults["profile"] = settings["profile"]
        return defaults
    return settings


def setting_path(value: str) -> Path:
    return (ROOT / value).resolve()


def class_names(settings: dict) -> list[str]:
    return [item["name"] for item in settings["classes"]]


def discover_samples(directory: Path, settings: dict) -> list[tuple[Path, str]]:
    labels = {item["folder"]: item["name"] for item in settings["classes"]}
    labels.update({name: name for name in class_names(settings)})
    samples = []
    for path in sorted(directory.rglob("*")):
        if path.is_file() and path.suffix.lower() in {".jpg", ".jpeg", ".png"}:
            if path.parent.name not in labels:
                raise ValueError(f"Unknown class folder for {path}")
            samples.append((path, labels[path.parent.name]))
    if not samples:
        raise ValueError(f"No labelled images found in {directory}")
    return samples


def add_output_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--settings", type=Path, default=DEFAULT_SETTINGS,
                        help="Experiment settings file")
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--run", help="Name for a new run under the selected profile")
    output.add_argument("--output", type=Path, help="Explicit output directory, including for resuming a run")


def prepare_output(args: argparse.Namespace, base: Path) -> Path:
    settings = effective_settings(args.settings)
    if args.output is not None:
        output = args.output
        output.mkdir(parents=True, exist_ok=True)
    else:
        name = safe_name(args.run) if args.run is not None else (
            datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:8]
        )
        output = base / settings["profile"] / name
        output.mkdir(parents=True, exist_ok=False)
    snapshot = output / "settings.json"
    if snapshot.exists():
        previous = load_settings(snapshot)
        if previous != settings:
            legacy = {
                "schema_version": 2, "profile": previous.get("profile"),
                "dataset": "data/imagewoof2-320/val",
                "classes": [
                    {"folder": folder, "name": name, "imagenet_index": index}
                    for index, folder, name in IMAGEWOOF_CLASSES
                ],
                "edge": {
                    "model": "ImageWoofTraining/gen/imagewoof_model.tflite",
                    "config": "ImageWoofTraining/gen/export_config.json",
                },
                "cloud": {"type": "imagenet_resnet50"},
            }
            if previous.get("schema_version") != 1 or settings != legacy:
                raise ValueError(f"{snapshot}: existing output belongs to different settings")
            snapshot.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")
    else:
        snapshot.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")
    return output
