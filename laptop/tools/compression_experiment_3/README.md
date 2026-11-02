# Edge vs Cloud Accuracy on Matched Device Frames (Experiment 3)

Measures the accuracy side of the offload decision (thesis experiment E1):
the deployed int8 edge CNN on the uncompressed device frame, versus ImageNet
ResNet-50 ("cloud") on the same frame after it has been sent RAW or as a JPEG
produced by the firmware's own encoder. Both models see **identical pixels**;
only the transmission path differs. This replaces the earlier E1 comparison,
where the models saw differently framed images (see
`Documentation/thesis_research_structure.md`, "Comparability check").

## Frame definition

Every holdout image is mapped once to the frame the ESP32-S3 produces:
aspect-preserving bilinear cover resize, centre crop to 224x224, stored as
big-endian RGB565 (100,352 bytes). The definition is shared by training,
TFLite export and this experiment in `ImageWoofTraining/frames.py`.
On the device the frame is the central 240x240 square of the 320x240 camera
capture, resized to 224x224; for dataset images the central square is used
directly. ResNet-50 is at least as accurate on the central square as on
stretched images, so the frame does not handicap the cloud model.

The RGB565 frame is expanded to 8-bit RGB the way each consumer does it:

| Path | Expansion | Source |
|---|---|---|
| Edge inference | bit replication | `firmware/edge/components/inference/image_preprocess.cpp` |
| Cloud, RAW | `value * 255 // max` | `laptop/src/processor.py` |
| Cloud, JPEG | zero-fill before encoding, then Pillow decoding | esp32-camera `to_jpg.cpp` |

JPEGs are encoded by the firmware's `jpge.cpp` (esp32-camera component),
compiled for the host by `jpge_codec.py` with a shim that copies `to_jpg.cpp`:
H2V2 (4:2:0) subsampling, quality 2-100, output buffer 2x the frame size.
The library is built once per source revision into `build/` (MSVC on Windows,
the default C++ compiler elsewhere).

## Run

From the repository root, using the shared Python 3.12 environment:

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -r laptop/tools/compression_experiment_3/requirements.txt
python laptop/tools/compression_experiment_3/run_experiment.py
```

The default evaluates all 3,929 holdout images in `data/imagewoof2-320/val` at
qualities 100, 95, 90, 80, 70, 60, 50, 40, 30, 20, 15, 10, 9, 8, 7, 6, 5, 4, 3, 2,
using the edge model `ImageWoofTraining/gen/imagewoof_model.tflite` and
`export_config.json`. Quick check:

```powershell
python laptop/tools/compression_experiment_3/run_experiment.py --limit-per-class 1 --qualities 90 10 --output laptop/tools/compression_experiment_3/experiments/smoke
```

To compare multiple edge models in one run, repeat `--edge-model NAME=PATH`.
The export config is read from `export_config.json` beside each model when
available, otherwise the default config is used. Use `--edge-config NAME=PATH`
to override the config when a model uses a differently named export config:

```powershell
python laptop/tools/compression_experiment_3/run_experiment.py `
  --edge-model custom-cnn=ImageWoofTraining/gen/imagewoof_model_custom_rgb565_224.tflite `
  --edge-config custom-cnn=ImageWoofTraining/gen/export_config_rgb565_224.json `
  --edge-model mobilenetv2-050=ImageWoofTraining/gen/mnv2_050/imagewoof_model.tflite `
  --edge-model mobilenetv4-small=ImageWoofTraining/gen/mnv4_small/imagewoof_model.tflite
```

Each model gets its own `edge_<name>_raw` accuracy/CI row and per-image
predictions; cloud metrics include paired McNemar comparisons against every
edge model. `--model`/`--config` remain available for the legacy single-model
run. Other options include `--input`, `--threads` (TFLite threads),
`--batch-size` (ResNet-50), and `--keep-jpeg` (write every encoded JPEG under
`output/jpeg`).

**Retrain before reporting the edge result.** The edge model must be trained
and exported with `IMAGEWOOF_RGB565=true` (the default since this experiment)
so that it was trained on the same colour-quantised frames it is evaluated on.
`metadata.json` records the model SHA-256 and `trained_with_rgb565`. The cloud
results do not depend on the edge model.

## Outputs

Under `experiments/matched_frames` by default:

- `results/<variant>.json`: per-image label, prediction, scores for the ten
  classes, and transmitted bytes. Variants include `edge_<name>_raw`,
  `cloud_raw` and `cloud_q<Q>`.
- `metrics.csv`: accuracy with a Wilson 95% interval, mean/worst/best class
  accuracy, byte statistics, mean LoRa fragments (244-byte payload), accuracy
  on the ILSVRC2012 validation subset, and an exact McNemar test against each
  edge model.
- `metadata.json`: frame definition, edge model hashes/configs, expansions,
  encoder and decoder versions, and the jpge source digest.
- `accuracy_vs_bytes.png`: cloud accuracy against mean bytes (log scale).
- `accuracy_vs_quality.png`: cloud accuracy against JPEG quality.

Each figure contains one plot, all edge and cloud RAW baselines, and its own
legend. Regenerate both from the saved metrics with
`python laptop/tools/compression_experiment_3/plot_results.py`.

## Limitations

- ResNet-50 was trained on ImageNet. Most ImageWoof holdout images come from
  the ImageNet training set, so cloud accuracy is optimistic. The
  `IlsvrcValAccuracy` column reports the 162 images from the ImageNet
  validation set, which neither model trained on.
- Dataset frames are cropped from 320-px images with Pillow (antialiased),
  whereas the device resizes a 240x240 crop without antialiasing. Pixel
  statistics differ slightly from live camera frames.
- Desktop TFLite and TFLite Micro kernels may differ slightly. Desktop Pillow
  decodes JPEGs; the cloud receiver uses the same library.

## Tests

```powershell
python -m pip install pytest pytest-cov
python -m pytest laptop/tools/compression_experiment_3/tests -o addopts="" --cov=run_experiment --cov=jpge_codec --cov=plot_results --cov=frames --cov-report=term-missing --cov-fail-under=80
```

Tests cover the RGB565 byte order and expansions against the firmware and the
laptop receiver, the training dataset and teacher-cache settings, the jpge
build, statistics, standalone plots with independent legends, and an end-to-end
run on synthetic images.
