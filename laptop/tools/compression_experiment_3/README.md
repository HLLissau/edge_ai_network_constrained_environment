# Experiment 3: Edge vs. Cloud Accuracy

## Purpose

This experiment checks how much JPEG compression changes cloud-model accuracy,
and compares it with running an int8 model on the edge device. Both paths start
from the same 224×224 device-style frame; only the cloud path sends the frame
as-is or as a JPEG.

The frame is made by resizing and centre-cropping each ImageWoof image, then
packing it as big-endian RGB565. The edge model and the ResNet-50 cloud model
use the same frame so the comparison focuses on the effect of transmission and
compression.

## Setup

From the repository root, activate the shared Python 3.12 environment and
install this experiment's requirements:

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -r laptop/tools/compression_experiment_3/requirements.txt
```

The default dataset is `data/imagewoof2-320/val` (3,929 images). The default
edge model is `ImageWoofTraining/gen/imagewoof_model.tflite`; its config is
`ImageWoofTraining/gen/export_config.json`.

The experiment builds the firmware's `jpge` encoder for the host. On Windows,
that needs MSVC; elsewhere it uses the system C++ compiler. The model should
have been trained and exported with RGB565 input
(`IMAGEWOOF_RGB565=true`). The run records each model's hash and config in
`metadata.json`.

## How to run

Run the default model on the full holdout and all configured JPEG qualities:

```powershell
python laptop/tools/compression_experiment_3/run_experiment.py
```

For a quick check, use one image from each class and two JPEG qualities:

```powershell
python laptop/tools/compression_experiment_3/run_experiment.py `
  --limit-per-class 1 --qualities 90 10 `
  --output laptop/tools/compression_experiment_3/experiments/smoke
```

To compare several edge models in one run, repeat `--edge-model NAME=PATH`.
Configs are picked up from beside each model when named `export_config.json`;
use `--edge-config NAME=PATH` when a config has a different name:

```powershell
python laptop/tools/compression_experiment_3/run_experiment.py `
  --edge-model custom-cnn=ImageWoofTraining/gen/imagewoof_model_custom_rgb565_224.tflite `
  --edge-config custom-cnn=ImageWoofTraining/gen/export_config_rgb565_224.json `
  --edge-model mobilenetv2-050=ImageWoofTraining/gen/mnv2_050/imagewoof_model.tflite `
  --edge-model mobilenetv4-small=ImageWoofTraining/gen/mnv4_small/imagewoof_model.tflite
```

Each model gets its own accuracy row and 95% Wilson confidence interval.
Cloud rows also include paired McNemar comparisons against each edge model.
Use `--model` and `--config` for the older single-model command, or pass
`--input`, `--output`, `--threads`, `--batch-size`, and `--keep-jpeg` to adjust
the run.

Results go to `laptop/tools/compression_experiment_3/experiments/matched_frames`
by default:

- `metrics.csv` has accuracy, confidence intervals, class accuracy, image
  sizes, fragment counts, and paired comparisons.
- `results/` has per-image predictions for each model and JPEG quality.
- `metadata.json` records the dataset, model hashes, frame details, and
  encoder/decoder versions.
- `accuracy_vs_bytes.png` shows accuracy against encoded size.
- `accuracy_vs_quality.png` shows accuracy against JPEG quality.

To redraw both plots from the saved metrics:

```powershell
python laptop/tools/compression_experiment_3/plot_results.py
```

To make a separate pair of plots for just the MobileNet models, select them
by their saved names and choose another plot directory:

```powershell
python laptop\tools\compression_experiment_3\plot_results.py `
  --edge-model mobilenetv2-050 `
  --edge-model mobilenetv4-small `
  --plot-output laptop\tools\compression_experiment_3\experiments\matched_frames_mobilenets
```

This reuses the saved metrics without rerunning inference or changing the
original figures. Selected models keep their existing line colors.

## Limitations

- ResNet-50 was trained on ImageNet, and most ImageWoof holdout images come
  from ImageNet's training set. Its measured accuracy may therefore be
  optimistic. The 162 ImageNet validation images provide a smaller
  cross-check.
- The dataset frames use Pillow's resize path; the camera resizes its own
  240×240 crop differently. Desktop TFLite can also differ from TFLite Micro
  on the device.
- The JPEGs are decoded with Pillow. This is an accuracy comparison, not a
  live cloud or network test, and it does not measure transfer time or energy.

## Conclusion

In the full-holdout run, the custom CNN reached 73.43% accuracy, MobileNetV2-0.5
reached 88.80%, and MobileNetV4-small reached 90.79%. The cloud model stayed
more accurate until about JPEG quality 7 for the custom CNN, and quality 15
for either MobileNet. Below those ranges, local inference had the higher
accuracy. These results help show when compression starts to change the
accuracy trade-off; separate experiments cover transfer time and energy.
