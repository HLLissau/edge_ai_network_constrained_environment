"""Device-identical JPEG encoding: the firmware's jpge encoder compiled for the host."""

from __future__ import annotations

import ctypes
import hashlib
import sys
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
JPGE_DIR = ROOT / "firmware/edge/managed_components/espressif__esp32-camera/conversions"
SOURCES = [JPGE_DIR / "jpge.cpp", HERE / "jpge_host/jpge_host.cpp"]
INCLUDE_DIRS = [JPGE_DIR / "private_include", HERE / "jpge_host/esp_stub"]
BUILD_DIR = HERE / "build"


def source_digest() -> str:
    digest = hashlib.sha256()
    for path in SOURCES:
        digest.update(path.read_bytes())
    return digest.hexdigest()[:16]


def build_library() -> Path:
    """Compile once per source revision; reuses the cached library afterwards."""
    from setuptools._distutils.ccompiler import new_compiler
    from setuptools._distutils.sysconfig import customize_compiler

    missing = [str(path) for path in SOURCES if not path.is_file()]
    if missing:
        raise FileNotFoundError(f"jpge sources not found: {missing}")
    output_dir = BUILD_DIR / source_digest()
    compiler = new_compiler()
    customize_compiler(compiler)
    library = Path(compiler.library_filename("jpge_host", lib_type="shared", output_dir=str(output_dir)))
    if library.is_file():
        return library
    output_dir.mkdir(parents=True, exist_ok=True)
    flags = ["/O2", "/EHsc"] if sys.platform == "win32" else ["-O2", "-fPIC", "-fvisibility=hidden"]
    objects = compiler.compile(
        [str(path) for path in SOURCES],
        output_dir=str(output_dir / "obj"),
        include_dirs=[str(path) for path in INCLUDE_DIRS],
        extra_postargs=flags,
    )
    link_flags = [] if sys.platform == "win32" else ["-lstdc++"]
    compiler.link_shared_object(objects, str(library), extra_postargs=link_flags)
    return library


@lru_cache(maxsize=1)
def load_library() -> ctypes.CDLL:
    library = ctypes.CDLL(str(build_library()))
    function = library.jpge_encode_rgb565_be
    function.argtypes = [
        ctypes.c_char_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_void_p, ctypes.c_int,
    ]
    function.restype = ctypes.c_int
    return library


def encode_rgb565_be(frame: bytes, width: int, height: int, quality: int) -> bytes:
    """Encode a big-endian RGB565 frame exactly as the edge firmware does (H2V2 subsampling)."""
    if len(frame) != width * height * 2:
        raise ValueError(f"Expected {width * height * 2} RGB565 bytes, got {len(frame)}")
    if not 2 <= quality <= 100:
        raise ValueError("The edge firmware accepts JPEG qualities 2-100")
    capacity = len(frame) * 2  # CAMERA_MAX_JPEG_SIZE on the device
    output = ctypes.create_string_buffer(capacity)
    size = load_library().jpge_encode_rgb565_be(frame, width, height, quality, output, capacity)
    if size <= 0:
        raise RuntimeError(f"jpge failed to encode the frame at quality {quality}")
    return output.raw[:size]
