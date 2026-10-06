from __future__ import annotations

from pathlib import Path

import numpy as np
import torch
from PIL import Image

from dataset import center_crop_image, resize_image_to_cover
from utils import ensure_dir, save_rgb565_binary, write_json, write_label_header, write_manifest_csv


def save_export_artifacts(
    model: torch.nn.Module,
    num_classes: int,
    representative_paths: list[str],
    class_names: list[str],
    input_width: int,
    input_height: int,
    output_dir: str | Path,
    firmware_dir: str | Path,
) -> None:
    """Save everything export_tflite.py needs to run the int8 quantization step (Linux/Docker only, see README)."""
    output_dir = ensure_dir(output_dir)

    torch.save(model.state_dict(), output_dir / "model_checkpoint.pt")

    representative_sample = representative_paths[: min(256, len(representative_paths))]
    write_json(
        output_dir / "export_config.json",
        {
            "num_classes": num_classes,
            "class_names": class_names,
            "input_width": input_width,
            "input_height": input_height,
            "representative_paths": representative_sample,
            "firmware_dir": str(firmware_dir),
        },
    )


def export_reserved_holdout(
    image_paths: list[str],
    labels: list[int],
    class_names: list[str],
    output_dir: str | Path,
    model_width: int,
    model_height: int,
    upload_width: int = 320,
    upload_height: int = 240,
) -> None:
    output_dir = ensure_dir(output_dir)
    rgb565_model_dir = ensure_dir(output_dir / "rgb565_model")
    rgb565_upload_dir = ensure_dir(output_dir / "rgb565_upload")

    rows = []
    for index, (path, label) in enumerate(zip(image_paths, labels)):
        image_rgb = Image.open(path).convert("RGB")

        model_image = np.asarray(
            center_crop_image(
                resize_image_to_cover(image_rgb, model_height, model_width),
                model_height,
                model_width,
            ),
            dtype=np.uint8,
        )
        model_rgb565_path = rgb565_model_dir / f"sample_{index:05d}.bin"
        save_rgb565_binary(model_rgb565_path, model_image)

        upload_image = np.asarray(image_rgb.resize((upload_width, upload_height), Image.BILINEAR), dtype=np.uint8)
        upload_rgb565_path = rgb565_upload_dir / f"sample_{index:05d}.bin"
        save_rgb565_binary(upload_rgb565_path, upload_image)

        rows.append(
            {
                "sample_id": index,
                "label_index": label,
                "label_name": class_names[label],
                "source_path": path,
                "model_rgb565_path": str(model_rgb565_path),
                "model_width": model_width,
                "model_height": model_height,
                "upload_rgb565_path": str(upload_rgb565_path),
                "upload_width": upload_width,
                "upload_height": upload_height,
                "upload_bytes": upload_width * upload_height * 2,
            }
        )

    write_manifest_csv(output_dir / "manifest.csv", rows)

