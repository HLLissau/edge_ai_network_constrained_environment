"""Output profiles shared by the independent experiment runners."""

from __future__ import annotations

import argparse
import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_SETTINGS = Path(__file__).resolve().parent / "settings" / "imagewoof.json"
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*\Z")
_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
             *(f"LPT{i}" for i in range(1, 10))}


def safe_name(value: str) -> str:
    if not _NAME.fullmatch(value) or value.upper() in _RESERVED:
        raise ValueError(f"Invalid profile or run name: {value!r}")
    return value


def load_settings(path: Path) -> dict:
    settings = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(settings, dict) or set(settings) != {"schema_version", "profile"}:
        raise ValueError(f"{path}: expected only schema_version and profile")
    if type(settings["schema_version"]) is not int or settings["schema_version"] != 1:
        raise ValueError(f"{path}: unsupported settings schema version")
    if not isinstance(settings["profile"], str):
        raise ValueError(f"{path}: profile must be a string")
    safe_name(settings["profile"])
    return settings


def add_output_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--settings", type=Path, default=DEFAULT_SETTINGS,
                        help="Output profile settings file")
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--run", help="Name for a new run under the selected profile")
    output.add_argument("--output", type=Path, help="Explicit output directory, including for resuming a run")


def prepare_output(args: argparse.Namespace, base: Path) -> Path:
    settings = load_settings(args.settings)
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
        if load_settings(snapshot) != settings:
            raise ValueError(f"{snapshot}: existing output belongs to a different settings profile")
    else:
        snapshot.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")
    return output
