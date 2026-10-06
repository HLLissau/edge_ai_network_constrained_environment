"""Quantizes the PyTorch checkpoint from main.py to an int8 .tflite and writes ESP32 firmware files.

This step requires litert-torch, which only supports Linux. Run it inside the
export Docker container (see README) after training with main.py on the
GPU/CPU host of your choice.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import numpy as np
import torch
from PIL import Image
from torchao.quantization.pt2e.quantize_pt2e import convert_pt2e, prepare_pt2e

import litert_torch
from litert_torch.quantize.pt2e_quantizer import PT2EQuantizer, get_symmetric_quantization_config
from litert_torch.quantize.quant_config import QuantConfig

from model_arch import ImageWoofCNN
from utils import ensure_dir, write_label_header, write_model_c_file, write_model_h_file

GEN_DIR = Path(os.environ.get("IMAGEWOOF_OUTPUT_DIR", "gen"))
IMAGE_NAME = "imagewoof_model"


def resolve_config_path(raw_path: str) -> Path:
    """Resolve paths written by the Windows training process inside Linux Docker."""
    normalized_path = Path(raw_path.replace("\\", "/"))
    return normalized_path if normalized_path.is_absolute() else Path.cwd() / normalized_path


def load_representative_image(path: str, width: int, height: int) -> np.ndarray:
    image = Image.open(path).convert("RGB")
    scale = max(width / image.width, height / image.height)
    resized_size = (round(image.width * scale), round(image.height * scale))
    image = image.resize(resized_size, Image.BILINEAR)
    left = round((image.width - width) / 2)
    top = round((image.height - height) / 2)
    image = image.crop((left, top, left + width, top + height))
    array = np.asarray(image, dtype=np.float32) / 255.0
    return array.transpose(2, 0, 1)  # HWC -> CHW


def main() -> None:
    config = json.loads((GEN_DIR / "export_config.json").read_text(encoding="utf-8"))
    class_names: list[str] = config["class_names"]
    input_width: int = config["input_width"]
    input_height: int = config["input_height"]
    firmware_dir = ensure_dir(resolve_config_path(config["firmware_dir"]))

    model = ImageWoofCNN(config["num_classes"])
    model.load_state_dict(torch.load(GEN_DIR / "model_checkpoint.pt", map_location="cpu"))
    model.eval()

    sample_args = (torch.randn(1, 3, input_height, input_width),)

    quantizer = PT2EQuantizer().set_global(get_symmetric_quantization_config(is_per_channel=True, is_dynamic=False))
    exported_model = torch.export.export(model, sample_args).module()
    prepared_model = prepare_pt2e(exported_model, quantizer)

    representative_paths = config["representative_paths"]
    with torch.no_grad():
        for path in representative_paths:
            sample = load_representative_image(str(resolve_config_path(path)), input_width, input_height)
            prepared_model(torch.from_numpy(sample).unsqueeze(0))

    quantized_model = convert_pt2e(prepared_model, fold_quantize=False)

    edge_model = litert_torch.convert(quantized_model, sample_args, quant_config=QuantConfig(pt2e_quantizer=quantizer))
    tflite_path = GEN_DIR / f"{IMAGE_NAME}.tflite"
    edge_model.export(str(tflite_path))
    tflite_bytes = tflite_path.read_bytes()

    write_model_c_file(firmware_dir / "models.c", tflite_bytes)
    write_model_h_file(
        firmware_dir / "include" / "models.h",
        {
            "MODEL_NAME": "models",
            "IMAGE_NORMALIZATION": "0_1",
            "IMAGE_WIDTH": input_width,
            "IMAGE_HEIGHT": input_height,
            "IMAGE_CHANNELS": 3,
            "NUM_CLASSES": len(class_names),
        },
        [],
    )
    write_label_header(firmware_dir / "include" / "imagewoof_labels.h", class_names)

    print(f"DONE. Wrote {tflite_path} and firmware files under {firmware_dir}.")


if __name__ == "__main__":
    main()
