"""JPEG AI reference software (CPU only, Simple profile) driven through Docker.

The reference encoder/decoder CLI runs unchanged inside the diveraak/jpeg_ai image; docker/run_jobs.sh runs
many (image, target bpp) jobs in parallel. JPEG AI cannot run on the ESP32-S3, so this is a laptop emulation of
what a hypothetical device-side encoder would send.
"""

from __future__ import annotations

import re
import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
DEFAULT_REPO = HERE / "third_party/jpeg-ai-reference-software"
DEFAULT_IMAGE = "diveraak/jpeg_ai:latest"
FRAME_PIXELS = 224 * 224
PROFILE = "simple"
TOTAL_PATTERN = re.compile(r"(?:(-?\d+) days?, )?(\d+):(\d+):(\d+(?:\.\d+)?)")


class JpegAiError(RuntimeError):
    pass


def target_bpp_x100(size_bytes: float, pixels: int = FRAME_PIXELS) -> int:
    """Bitrate-matcher target (bits per pixel x 100, the reference CLI's integer unit) for a byte budget."""
    return max(1, round(size_bytes * 8 / pixels * 100))


def parse_total(text: str) -> float:
    """Seconds from a reference-software TOTAL line, which prints a Python timedelta ('H:MM:SS.ffffff' or
    '-1 day, 23:59:59.997648' when the wall clock stepped backwards during the measurement)."""
    match = TOTAL_PATTERN.fullmatch(text.strip())
    if match is None:
        raise JpegAiError(f"Unparseable timing {text!r}")
    days, hours, minutes, seconds = match.groups()
    return int(days or 0) * 86400 + int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def valid_seconds(seconds: float) -> float:
    """The reference timer uses datetime.now(), so a clock adjustment can yield a negative duration: report it as missing."""
    return seconds if seconds > 0 else float("nan")


@dataclass(frozen=True)
class Job:
    name: str  # unique, relative, '/'-separated output name
    source: str  # key of the input image passed to run()
    target_bpp_x100: int


@dataclass(frozen=True)
class CodecResult:
    name: str
    bits_bytes: int
    reconstruction: np.ndarray
    encode_s: float
    decode_s: float


class JpegAiCodec:
    def __init__(self, work_dir: Path, repo_dir: Path = DEFAULT_REPO, image: str = DEFAULT_IMAGE,
                 parallel: int = 4, docker: str = "docker"):
        self.work_dir = Path(work_dir).resolve()
        self.repo_dir = Path(repo_dir).resolve()
        self.image = image
        self.parallel = parallel
        self.docker = docker

    def prepare(self) -> None:
        """Check the checkout and build the entropy-coding libraries inside the container (once)."""
        if not (self.repo_dir / "models").is_dir() or not any((self.repo_dir / "models").iterdir()):
            raise JpegAiError(f"No model files under {self.repo_dir}; run setup_jpeg_ai.ps1 first")
        libraries = [self.repo_dir / "src/codec/entropy_coding/lib_wrappers" / name for name in ("direct", "mans")]
        if all(any(folder.glob("*.so")) for folder in libraries):
            return
        print("Building the JPEG AI entropy-coding libraries in the container (one-off)...", flush=True)
        command = [
            self.docker, "run", "--rm", "-v", f"{self.repo_dir}:/repo", "-v", f"{HERE / 'docker'}:/scripts:ro",
            self.image, "bash", "/scripts/prepare.sh",
        ]
        completed = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
        if completed.returncode != 0 or not all(any(folder.glob("*.so")) for folder in libraries):
            raise JpegAiError(f"Preparing the JPEG AI container failed:\n{completed.stdout[-2000:]}")

    def run(self, sources: dict[str, np.ndarray], jobs: Sequence[Job]) -> dict[str, CodecResult]:
        """Encode and decode every job; finished jobs from earlier runs are reused."""
        self.ensure(sources, jobs)
        return {job.name: self.load(job) for job in jobs}

    def ensure(self, sources: dict[str, np.ndarray], jobs: Sequence[Job]) -> None:
        """Encode and decode pending jobs without loading reconstructions into memory."""
        for job in jobs:
            if job.source not in sources:
                raise KeyError(f"No input image for {job.source}")
        (self.work_dir / "in").mkdir(parents=True, exist_ok=True)
        for key in {job.source for job in jobs}:
            path = self.work_dir / "in" / f"{key}.png"
            if not path.exists():
                Image.fromarray(sources[key]).save(path)
        pending = [job for job in jobs if not self._json_path(job).is_file()]
        if pending:
            self.prepare()
            self._run_container(pending)
        failed = [
            job.name for job in jobs
            if not all((self.work_dir / "out" / f"{job.name}{suffix}").is_file() for suffix in (".json", ".bits", ".rec.png"))
        ]
        if failed:
            raise JpegAiError(f"{len(failed)} JPEG AI jobs failed, e.g. {failed[:3]}; see the container output above")

    def load(self, job: Job) -> CodecResult:
        import json

        meta = json.loads(self._json_path(job).read_text(encoding="utf-8"))
        with Image.open(self.work_dir / "out" / f"{job.name}.rec.png") as image:
            reconstruction = np.asarray(image.convert("RGB"), dtype=np.uint8)
        if reconstruction.shape != (224, 224, 3):
            raise JpegAiError(f"{job.name}: reconstruction has shape {reconstruction.shape}, expected (224, 224, 3)")
        return CodecResult(
            job.name, (self.work_dir / "out" / f"{job.name}.bits").stat().st_size, reconstruction,
            valid_seconds(parse_total(meta["encode_total"])), valid_seconds(parse_total(meta["decode_total"])),
        )

    def _json_path(self, job: Job) -> Path:
        return self.work_dir / "out" / f"{job.name}.json"

    def _run_container(self, pending: Sequence[Job]) -> None:
        manifest = self.work_dir / "manifest.txt"
        manifest.write_text(
            "".join(f"{job.name} {job.source} {job.target_bpp_x100}\n" for job in pending), encoding="utf-8", newline="\n"
        )
        command = [
            self.docker, "run", "--rm",
            "-v", f"{self.repo_dir}:/repo", "-v", f"{self.work_dir}:/work", "-v", f"{HERE / 'docker'}:/scripts:ro",
            self.image, "bash", "/scripts/run_jobs.sh", "/work/manifest.txt", str(self.parallel),
        ]
        print(f"Running {len(pending)} JPEG AI jobs ({self.parallel} in parallel)...", flush=True)
        done = threading.Event()

        def report() -> None:
            while not done.wait(60):
                finished = sum(1 for job in pending if self._json_path(job).is_file())
                print(f"  JPEG AI jobs finished: {finished}/{len(pending)}", flush=True)

        reporter = threading.Thread(target=report, daemon=True)
        reporter.start()
        try:
            completed = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
        finally:
            done.set()
        failures = [line for line in completed.stdout.splitlines() if line.startswith("FAILED")]
        if failures or completed.returncode != 0:
            tail = "\n".join((failures or completed.stdout.splitlines())[-10:])
            raise JpegAiError(f"JPEG AI container exited with {completed.returncode}:\n{tail}")
