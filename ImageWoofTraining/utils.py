import csv
import json
import os
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import seaborn as sns
from PIL import Image

GENERATED_IMAGES_DIR = "../Documentation/GeneratedImages"


def ensure_dir(path: str | Path) -> Path:
    path = Path(path)
    path.mkdir(parents=True, exist_ok=True)
    return path


def write_json(path: str | Path, data) -> None:
    path = Path(path)
    ensure_dir(path.parent)
    with path.open("w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2)


def write_model_h_file(path: str | Path, defines: dict, declarations: list[str]) -> None:
    path = Path(path)
    ensure_dir(path.parent)
    with path.open("w", encoding="utf-8") as h_file:
        h_file.write("#ifndef MODELS_H\n")
        h_file.write("#define MODELS_H\n\n")
        for key, value in defines.items():
            h_file.write(f"#define {key} {value}\n")
        h_file.write("\n")
        for declaration in declarations:
            h_file.write(f"{declaration}\n")
        h_file.write("\nextern const unsigned char models[];\n")
        h_file.write("\n#endif\n")


def write_model_c_file(path: str | Path, model_bytes: bytes, symbol_name: str = "models") -> None:
    path = Path(path)
    ensure_dir(path.parent)
    with path.open("w", encoding="utf-8") as c_file:
        c_file.write(f"const unsigned char {symbol_name}[] =\n{{\n")
        for start in range(0, len(model_bytes), 12):
            row = ", ".join(f"0x{byte:02x}" for byte in model_bytes[start:start + 12])
            c_file.write(f"{row},\n")
        c_file.write("\n};\n")


def write_label_header(path: str | Path, class_names: list[str]) -> None:
    path = Path(path)
    ensure_dir(path.parent)
    with path.open("w", encoding="utf-8") as header_file:
        header_file.write("#pragma once\n\n")
        header_file.write("static const char *kImageWoofClassNames[] = {\n")
        for class_name in class_names:
            header_file.write(f'    "{class_name}",\n')
        header_file.write("};\n")


def plot_confusion_matrix(cm, class_names, title="Confusion Matrix"):
    ensure_dir(GENERATED_IMAGES_DIR)
    plt.figure(figsize=(10, 8))
    sns.heatmap(cm, annot=True, fmt='d', xticklabels=class_names, yticklabels=class_names)
    plt.xlabel("Predicted")
    plt.ylabel("Actual")
    plt.title(title)
    plt.tight_layout()
    plt.savefig(f"{GENERATED_IMAGES_DIR}/{title.replace(' ', '_')}.png")
    plt.close()


def save_rgb565_binary(path: str | Path, rgb_image: np.ndarray) -> None:
    path = Path(path)
    ensure_dir(path.parent)
    rgb_image = np.asarray(rgb_image, dtype=np.uint8)
    red = (rgb_image[..., 0].astype(np.uint16) >> 3) & 0x1F
    green = (rgb_image[..., 1].astype(np.uint16) >> 2) & 0x3F
    blue = (rgb_image[..., 2].astype(np.uint16) >> 3) & 0x1F
    rgb565 = (red << 11) | (green << 5) | blue
    payload = np.empty((rgb565.size, 2), dtype=np.uint8)
    payload[:, 0] = rgb565.reshape(-1) & 0xFF
    payload[:, 1] = (rgb565.reshape(-1) >> 8) & 0xFF
    path.write_bytes(payload.tobytes())


def write_manifest_csv(path: str | Path, rows: list[dict]) -> None:
    path = Path(path)
    ensure_dir(path.parent)
    if not rows:
        return
    with path.open("w", newline="", encoding="utf-8") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
