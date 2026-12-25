# Legacy Embedded ImageWoof CNN JPEG Experiment

This is the former Experiment 2, retained with its local results and as a
dependency of Experiment 3's desktop inference mode.

Runs a TensorFlow Lite edge model on a laptop. The default model is
`ImageWoofTraining/gen/imagewoof_model.tflite`.
Labels and dimensions come from `ImageWoofTraining/gen/export_config.json`.

## Run

From the repository root, using the shared Python 3.12 environment:

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -r experiments/legacy_Jpeg_Compression_VS_Accuracy_Edge_Model/requirements.txt
python experiments/legacy_Jpeg_Compression_VS_Accuracy_Edge_Model/run_experiment.py
```

Validated with TensorFlow 2.20 and 2.21.

The default evaluates **all 3,929 holdout images** from `data/imagewoof2-320/val`.
It uses the original remote compression experiment's quality sweep:
95, 90, 80, 70, 60, 50, 40, 30, 20, 15, 10, 9, 8, 7, 6, 5, 4, 3, 2.
This makes 78,580 inference calls, including the original-image baseline.
Paths are relative to the script location.

Quick check with one image from each class:

```powershell
python experiments/legacy_Jpeg_Compression_VS_Accuracy_Edge_Model/run_experiment.py --limit-per-class 1 --qualities 95 50 10 --run my-smoke
```

Use `--settings` for the dataset, ordered classes and edge model; see the
[settings instructions](../../README.md#experiment-settings-and-output-profiles).
Use `--input` to choose another labelled dataset, `--qualities` to change the
sweep, `--threads` to set CPU interpreter threads, and `--output` for a separate
run. Input class folders must match the configured folder or class name.
`--model` and `--config` must describe the same model and label order.
New runs use distinct directories by default. Explicit `--output` paths can
overwrite existing results. See the [output profile instructions](../../README.md#experiment-settings-and-output-profiles).

## Method

Each quality re-encodes the source image independently with Pillow's JPEG
encoder (`optimize=True`, default chroma subsampling), then decodes it for
inference. Original images are decoded without re-encoding; the dataset itself
already uses JPEG.

Preprocessing matches the training holdout: RGB conversion, aspect-preserving
bilinear resize, center crop to the dimensions in the model export config, and
float normalization to [0,1].
The interpreter's actual tensor metadata controls layout, quantization and
output dequantization. The current default model uses int8 NCHW input
`[1,3,224,224]`; its output count must match the configured classes.
Predictions use the largest dequantized score. Scores are not probabilities.

`--rgb565` additionally reduces RGB precision to RGB565 and expands it using
the firmware's bit-replication rule before normalization. This simulates color
precision loss, not the camera's framing/resizing, firmware runtime, LoRa, or
hardware timing. Desktop TFLite and TFLite Micro kernels can differ slightly.
Export calibration stretches images; this experiment uses the center-cropped
training holdout preprocessing.

## Outputs

Under `experiments/<profile>/<run>` by default:

- `results/original.json` and `results/quality_<Q>.json`: per-image labels,
  predictions, ranked model scores, and encoded byte sizes.
- `metrics.csv`: overall accuracy, mean/worst/best class accuracy, image count,
  and mean encoded bytes at each quality.
- `metadata.json`: model SHA-256, dataset, preprocessing, tensor quantization,
  class order, JPEG settings and quality levels.
- `accuracy_line.png` and `accuracy_with_spread.png`: numeric Q spacing,
  with original-image accuracy shown as a horizontal reference.

Compressed JPEGs are kept only with `--keep-compressed`; otherwise each is
encoded and decoded in memory.
Unreadable images and unknown classes fail the run.

Regenerate or display plots:

```powershell
python experiments/legacy_Jpeg_Compression_VS_Accuracy_Edge_Model/plot_comparison.py --output experiments/legacy_Jpeg_Compression_VS_Accuracy_Edge_Model/experiments/imagewoof/my-smoke
python experiments/legacy_Jpeg_Compression_VS_Accuracy_Edge_Model/plot_comparison.py --output experiments/legacy_Jpeg_Compression_VS_Accuracy_Edge_Model/experiments/imagewoof/my-smoke --show
```

Standalone inference without JPEG re-encoding:

```powershell
python experiments/legacy_Jpeg_Compression_VS_Accuracy_Edge_Model/batch_classify.py --output predictions.json
```

## Tests

Unit and integration tests use the actual exported TFLite model, synthetic
labelled images, and temporary output directories. No hardware is needed.

```powershell
python -m pip install pytest pytest-cov
python -m pytest experiments/legacy_Jpeg_Compression_VS_Accuracy_Edge_Model/tests -o addopts="" --cov=batch_classify --cov=run_experiment --cov=plot_comparison --cov-report=term-missing --cov-fail-under=80
```