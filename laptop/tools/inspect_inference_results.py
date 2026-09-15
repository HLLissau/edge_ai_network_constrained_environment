#!/usr/bin/env python3
"""Print recent upload/result pairs and whether each inference matches the expected label."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.storage import inspect_inference_matches


def main() -> int:
    rows = inspect_inference_matches(limit=20)
    if not rows:
        print("No upload/result pairs found.")
        return 0

    print(json.dumps(rows, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
