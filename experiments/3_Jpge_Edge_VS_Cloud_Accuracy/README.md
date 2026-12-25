# Experiment 3: Edge vs. Cloud Accuracy

## Purpose

This experiment checks how much JPEG compression changes cloud-model accuracy,
and compares it with running an int8 model on the edge device. Both paths start
from the same 224×224 device-style frame; only the cloud path sends the frame
as-is or as a JPEG.

The frame is made by resizing and centre-cropping each ImageWoof image, then
packing it as big-endian RGB565. The edge model and the ResNet-50 cloud model
use the same frame.

## Setup

From the repository root, activate the shared Python 3.12 environment and
install this experiment's requirements:

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -r experiments/3_Jpge_Edge_VS_Cloud_Accuracy/requirements.txt
```

The default dataset is `data/imagewoof2-320/val` (3,929 images). Use
`--settings` to select a different dataset, ordered classes and laptop
models; see the [settings instructions](../../README.md#experiment-settings-and-output-profiles).
The default
edge model is `ImageWoofTraining/gen/imagewoof_model.tflite`; its config is
`ImageWoofTraining/gen/export_config.json`.

First run [Experiment 2](../2_Jpeg_Compression_VS_Accuracy_Laptop/README.md) to
produce the JPEGs and cloud predictions. Experiment 3 requires that completed
run; it does not re-encode or reclassify the JPEGs. The model should have been
trained and exported with RGB565 input
(`IMAGEWOOF_RGB565=true`). The run records each model's hash and config in
`metadata.json`.

The former `--experiment1` option remains available as an alias for
`--experiment2`. Saved metadata retains the legacy `experiment1` key alongside
`experiment2`. JPEG predictions from a moved run are matched using their paths
within that run and checked against the saved image hashes.

## How to run

Run the default model on all samples and qualities in the Experiment 2 run:

```powershell
python experiments\3_Jpge_Edge_VS_Cloud_Accuracy\run_experiment.py `
  --experiment2 experiments\2_Jpeg_Compression_VS_Accuracy_Laptop\experiments\imagewoof\my-run `
  --edge-device COM8
```

For a quick check, use one image from each class and two JPEG qualities:
First make an Experiment 2 run with `--limit-per-class 1 --qualities 90 10`.

```powershell
python experiments\3_Jpge_Edge_VS_Cloud_Accuracy\run_experiment.py `
  --experiment2 experiments\2_Jpeg_Compression_VS_Accuracy_Laptop\experiments\imagewoof\my-run `
  --limit-per-class 1 --qualities 90 10 `
  --run my-smoke --edge-device COM8
```

To compare several edge models in one run, repeat `--edge-model NAME=PATH`.
Configs are picked up from beside each model when named `export_config.json`;
use `--edge-config NAME=PATH` when a config has a different name:

```powershell
python experiments/3_Jpge_Edge_VS_Cloud_Accuracy/run_experiment.py `
  --experiment2 experiments\2_Jpeg_Compression_VS_Accuracy_Laptop\experiments\imagewoof\my-run `
  --edge-model custom-cnn=ImageWoofTraining/gen/imagewoof_model_custom_rgb565_224.tflite `
  --edge-config custom-cnn=ImageWoofTraining/gen/export_config_rgb565_224.json `
  --edge-model mobilenetv2-050=ImageWoofTraining/gen/mnv2_050/imagewoof_model.tflite `
  --edge-model mobilenetv4-small=ImageWoofTraining/gen/mnv4_small/imagewoof_model.tflite `
  --edge-device COM8
```

Edge inference runs on the board by default and requires `--edge-device PORT`;
there is no automatic desktop fallback. Flash
[`firmware/edge/apps/usb_infer`](../../firmware/edge/apps/usb_infer/README.md)
with the model and pass the board's protocol serial port. The board shows two
COM ports; the protocol is on CDC port 1 and the other one is the log, so check
which is which in Device Manager (COM8 below is only an example):

```powershell
python experiments/3_Jpge_Edge_VS_Cloud_Accuracy/run_experiment.py `
  --experiment2 experiments\2_Jpeg_Compression_VS_Accuracy_Laptop\experiments\imagewoof\my-run `
  --edge-model mobilenetv2-050=ImageWoofTraining/gen/mnv2_050/imagewoof_model.tflite `
  --edge-device COM8
```

For an explicitly requested laptop-only run, use `--desktop-emulation` instead
of `--edge-device`. `--threads` controls that interpreter.

The laptop sends each raw RGB565 frame over USB (CRC-checked), the board runs
preprocessing and inference, and the softmax result comes back. The client
checks that the flashed model's size and CRC match `--edge-model` and asks you
to flash the right one otherwise, so run one model per flash. `metrics.csv`
gains `Backend` (`device` or `desktop_emulation`) and the board's mean
`MeanPreprocessMs` / `MeanInvokeMs`. The `usb_infer` firmware has no LoRa and
no image-transfer code; it exists only for this measurement.

Rebuild and flash the current `usb_infer` firmware before running: the updated
protocol returns both dequantized logits and softmax probabilities. Device
result records save these in `logits` and `probabilities`; `scores` retains
the probabilities for compatibility. Each record also includes `frame_sha256`,
the SHA-256 of the uploaded RGB565 frame. Older device runs contain probabilities
only; their missing logits and frame hashes cannot be recovered from those runs.

Each model gets its own accuracy row and 95% Wilson confidence interval.
Use `--model` and `--config` for the older single-model command, or pass
`--input`, `--output`, `--threads`, and `--keep-jpeg` to adjust the run.
`--qualities` selects a subset present in Experiment 2; `--keep-jpeg` copies
those JPEGs into this run. The dataset, class and cloud settings must match.
Frame, JPEG and prediction-file hashes are checked before use, so changes fail
explicitly instead of silently pairing stale results.

Results go to `experiments/3_Jpge_Edge_VS_Cloud_Accuracy/experiments/<profile>/<run>`
by default; see the [output profile instructions](../../README.md#experiment-settings-and-output-profiles):

- `metrics.csv` has accuracy, confidence intervals, class accuracy, image
  sizes and fragment counts. For each `cloud_q<quality>` JPEG row, `MeanBpp`
  is the mean encoded size in bits divided by 224 x 224 pixels; it is not
  rounded. Raw and edge rows leave `MeanBpp` empty.
- `results/` has per-image predictions for each model and JPEG quality.
- `metadata.json` records the source Experiment 2 run, dataset, model hashes,
  frame details, encoder source digest and decoder version.

Experiment 5 can read `metrics.csv` to use the mean JPEG sizes as JPEG AI
bitrate targets; see its [instructions](../5_Jpeg_AI_Compression_VS_Accuracy_Laptop/README.md).
For paired comparisons and plots against JPEG AI, use
[`compare_experiments`](../compare_experiments/README.md). The experiment
itself does not calculate cross-variant comparisons or generate plots.

## Optional PSNR/SSIM post-processing

The main run saves inference, accuracy and size results without calculating
PSNR/SSIM. Once it completes, run [image_metrics.py](image_metrics.py) separately:

```powershell
python experiments\3_Jpge_Edge_VS_Cloud_Accuracy\image_metrics.py `
  --source experiments\3_Jpge_Edge_VS_Cloud_Accuracy\experiments\imagewoof\YOUR_RUN
```

This needs the original dataset and the source Experiment 2 run recorded in
`metadata.json`, but no board or inference. It verifies frame, prediction and
JPEG hashes and processes all qualities saved in the Experiment 3 run.

It adds per-image `psnr` and `ssim` to `results/cloud_q<quality>.json`, and
`MeanPSNR`/`MeanSSIM` to JPEG rows in `metrics.csv`. Predictions, accuracy,
sizes and edge results are unchanged. Existing fidelity values are recalculated
when the script is rerun; earlier completed runs retain their saved values.

The reference is the receiver's RGB frame (`value * 255 // max` expansion of
RGB565). Mean PSNR averages finite per-image values. SSIM uses an 11 x 11
Gaussian window (sigma 1.5), averaged over RGB. This optional CPU-heavy step is
not required by Experiment 4.

## Limitations

- ResNet-50 was trained on ImageNet, and most ImageWoof holdout images come
  from ImageNet's training set. Its measured accuracy may therefore be
  optimistic. The 162 ImageNet validation images provide a smaller
  cross-check.
- Dataset frames use Pillow's resize path; camera frames use the firmware's
  bilinear resizer. Desktop TFLite can also differ from TFLite Micro on the device.
- Optional image-quality calculations decode JPEGs with Pillow. This is an accuracy comparison, not a
  live cloud or network test, and it does not measure transfer time or energy.

## Conclusion

In the full-holdout run, the custom CNN reached 73.43% accuracy, MobileNetV2-0.5
reached 88.80%, and MobileNetV4-small reached 90.79%. The cloud model stayed
more accurate until about JPEG quality 7 for the custom CNN, and quality 15
for either MobileNet. Below those ranges, local inference had the higher
accuracy.
