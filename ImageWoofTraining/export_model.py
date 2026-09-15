from __future__ import annotations

from pathlib import Path

import numpy as np
import tensorflow as tf

from utils import ensure_dir, save_rgb565_binary, write_label_header, write_model_c_file, write_model_h_file, write_manifest_csv


def _load_image_for_representative_dataset(path: str, image_width: int, image_height: int) -> np.ndarray:
    image = tf.io.read_file(path)
    image = tf.image.decode_jpeg(image, channels=3)
    image = tf.image.resize(image, [image_height, image_width], method="bilinear")
    image = tf.cast(image, tf.float32) / 255.0
    return image.numpy()


def export_quantized_model(
    model: tf.keras.Model,
    representative_paths: list[str],
    input_width: int,
    input_height: int,
    class_names: list[str],
    output_dir: str | Path,
    firmware_dir: str | Path,
    image_name: str = "imagewoof_model",
) -> bytes:
    output_dir = ensure_dir(output_dir)
    firmware_dir = ensure_dir(firmware_dir)

    converter = tf.lite.TFLiteConverter.from_keras_model(model)
    converter.optimizations = [tf.lite.Optimize.DEFAULT]

    def representative_dataset():
        for path in representative_paths[: min(256, len(representative_paths))]:
            sample = _load_image_for_representative_dataset(path, input_width, input_height)
            yield [np.expand_dims(sample.astype(np.float32), axis=0)]

    converter.representative_dataset = representative_dataset
    converter.target_spec.supported_ops = [tf.lite.OpsSet.TFLITE_BUILTINS_INT8]
    converter.inference_input_type = tf.int8
    converter.inference_output_type = tf.int8

    tflite_model = converter.convert()
    tflite_path = output_dir / f"{image_name}.tflite"
    tflite_path.write_bytes(tflite_model)

    write_model_c_file(firmware_dir / "models.c", tflite_model)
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
    return tflite_model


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
        image_bytes = tf.io.read_file(path)
        image_rgb = tf.image.decode_jpeg(image_bytes, channels=3)

        model_image = tf.image.resize(image_rgb, [model_height, model_width], method="bilinear")
        model_image = tf.cast(tf.clip_by_value(model_image, 0.0, 255.0), tf.uint8).numpy()
        model_rgb565_path = rgb565_model_dir / f"sample_{index:05d}.bin"
        save_rgb565_binary(model_rgb565_path, model_image)

        upload_image = tf.image.resize(image_rgb, [upload_height, upload_width], method="bilinear")
        upload_image = tf.cast(tf.clip_by_value(upload_image, 0.0, 255.0), tf.uint8).numpy()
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
