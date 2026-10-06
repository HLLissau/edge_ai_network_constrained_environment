# Embedded ImageWoof CNN JPEG Experiment

Runs the deployed quantized TensorFlow Lite model on a laptop, without an ESP32,
training, or downloading model weights. The default model is
`ImageWoofTraining/gen/imagewoof_model.tflite`, verified byte-for-byte against
`firmware/edge/components/inference/models.c` when this experiment was set up.
Labels and dimensions come from `ImageWoofTraining/gen/export_config.json`.

## Run

From the repository root, using the shared Python 3.12 environment:

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -r laptop/tools/compression_experiment_2/requirements.txt
python laptop/tools/compression_experiment_2/run_experiment.py
```

Validated with TensorFlow 2.20 and 2.21. The existing repository `.venv` supports
both training and this experiment.

The default evaluates **all 3,929 holdout images** from `data/imagewoof2-320/val`,
not the training split. It uses experiment 1's quality sweep:
95, 90, 80, 70, 60, 50, 40, 30, 20, 15, 10, 9, 8, 7, 6, 5, 4, 3, 2.
This makes 78,580 inference calls, including the original-image baseline.
Paths are relative to the script location, not the current working directory.

Quick check with one image from each class:

```powershell
python laptop/tools/compression_experiment_2/run_experiment.py --limit-per-class 1 --qualities 95 50 10 --output laptop/tools/compression_experiment_2/experiments/smoke
```

Use `--input` to choose another labelled dataset, `--qualities` to change the
sweep, `--threads` to set CPU interpreter threads, and `--output` for a separate
run. Input class folders must use ImageWoof synset IDs or exact breed names.
`--model` and `--config` must describe the same model and label order.
Repeated runs overwrite matching result files; use a new output directory to
preserve an earlier run. The CSV and metadata describe only the latest run.

## Method

Each quality re-encodes the source image independently with Pillow's JPEG
encoder (`optimize=True`, default chroma subsampling), then decodes it for
inference. No quality is derived from another compressed version. Original
images are decoded without re-encoding; the dataset itself already uses JPEG.

Preprocessing matches the training holdout: RGB conversion, aspect-preserving
bilinear resize, center crop to 320x240, and float normalization to [0,1].
The interpreter's actual tensor metadata controls layout, quantization and
output dequantization. This model uses int8 NCHW input `[1,3,240,320]` and
ten output scores. Predictions use the largest dequantized score. Scores are
not reported as probabilities.

`--rgb565` additionally reduces RGB precision to RGB565 and expands it using
the firmware's bit-replication rule before normalization. This simulates color
precision loss, not the camera's framing/resizing, firmware runtime, LoRa, or
hardware timing. Desktop TFLite and TFLite Micro kernels can differ slightly.
The export calibration code stretches images rather than center-cropping;
this experiment deliberately uses the training holdout preprocessing.

## Outputs

Under `experiments/jpeg_degradation` by default:

- `results/original.json` and `results/quality_<Q>.json`: per-image labels,
  predictions, ranked model scores, and encoded byte sizes.
- `metrics.csv`: overall accuracy, mean/worst/best class accuracy, image count,
  and mean encoded bytes at each quality.
- `metadata.json`: model SHA-256, dataset, preprocessing, tensor quantization,
  class order, JPEG settings and quality levels.
- `accuracy_line.png` and `accuracy_with_spread.png`: numeric Q spacing;
  original accuracy is a horizontal reference because originals have no Q.

Compressed JPEGs are kept only with `--keep-compressed`; otherwise each is
encoded and decoded in memory to avoid filling disk with 19 dataset copies.
Unreadable images and unknown classes fail the run rather than silently
changing the accuracy denominator.

Regenerate or display plots:

```powershell
python laptop/tools/compression_experiment_2/plot_comparison.py
python laptop/tools/compression_experiment_2/plot_comparison.py --show
```

Standalone inference without JPEG re-encoding:

```powershell
python laptop/tools/compression_experiment_2/batch_classify.py --output predictions.json
```

## Tests

Unit and integration tests use the actual exported TFLite model, synthetic
labelled images, and temporary output directories. No hardware is needed.

```powershell
python -m pip install pytest pytest-cov
python -m pytest laptop/tools/compression_experiment_2/tests -o addopts="" --cov=batch_classify --cov=run_experiment --cov=plot_comparison --cov-report=term-missing --cov-fail-under=80
```