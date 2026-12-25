# Embedded AI Edge Network-Constrained Pipeline

## Overview

This repository implements a complete embedded AI workflow for ImageWoof classification on constrained edge hardware. The active pipeline trains and exports a compact model, runs inference on an ESP32-S3 device, forwards results over LoRa, and validates the end-to-end output on a laptop-side processing pipeline.

The project is organized around four main stages:
- model training and export in `ImageWoofTraining/`
- edge inference and wireless transmission in `firmware/edge/`
- LoRa reception and forwarding in `firmware/receiver/`
- offline evaluation and experiment analysis in `experiments/`

## Architecture

```text
┌──────────────────────┐      ┌──────────────────────┐      ┌──────────────────────┐
│  Training & Export   │      │  Edge Device         │      │  Receiver / Gateway   │
│  ImageWoofTraining/  │────▶ │  ESP32-S3 + Camera   │────▶ │  ESP32-S3 + LoRa RX  │
│  - dataset prep      │      │  - inference         │      │  - forward UART      │
│  - training          │      │  - quantized model   │      │  - message validation │
│  - TFLite export     │      │  - LoRa TX           │      │                      │
└──────────────────────┘      └──────────────────────┘      └──────────────────────┘
            │                                                       │
            └──────────────────────────────▶──────────────────────────┘
                                              │
                                      ┌───────▼────────┐
                                      │ Laptop / Analysis │
                                      │ - ingest UART   │
                                      │ - store/validate │
                                      │ - metrics / plots│
                                      └─────────────────┘
```

### Data flow

Camera frame → edge model inference → encoded result payload → LoRa transmission → receiver forwarding → laptop analysis and storage

### Key components
- `ImageWoofTraining/`: training, export, and model packaging pipeline
- `firmware/edge/`: edge firmware for capture, inference, and LoRa transmit flow
- `firmware/receiver/`: receiver firmware for LoRa receive and UART forwarding
- [Shared radio profile](firmware/common/lora_profile/README.md): common RF settings and experiment spreading-factor overrides
- [verify-firmware.ps1](firmware/tools/verify-firmware.ps1): reruns the host tests and builds every firmware variant
- `laptop/`: ingestion, validation, and database integration code
- `experiments/`: offline performance, compression, and accuracy evaluations

## Experiments

### Experiment settings and output profiles

The experiment runners and comparison runner use
[`experiments/settings/imagewoof.json`](experiments/settings/imagewoof.json) by
default. Copy it to a new JSON file and pass `--settings PATH` to select a
different dataset, ordered class mapping, edge model and cloud classifier.
Relative dataset and model paths are resolved from the repository root.
The dataset must contain one folder per class; each folder may use the
configured `folder` or `name`. All experiment runners use the same mapping.

For Experiment 2, set `experiments.jpeg_accuracy.qualities` in the profile to
choose the JPEG sweep. It must be a non-empty list of integers from 2 to 100;
`--qualities` overrides it for one run. Experiment 3 uses the qualities
recorded by Experiment 2, while Experiment 1's LoRa sweep is configured in
firmware.

For ImageNet classes, give each class its ImageNet output index as
`imagenet_index`. The legacy `"cloud": {"type": "imagenet_resnet50"}` setting
remains supported. To select a built-in Keras ImageNet model, use for example
`"cloud": {"type": "imagenet_keras", "architecture": "ConvNeXtTiny"}`.
Supported architectures are `ResNet50`, `ConvNeXtTiny` and `ConvNeXtBase`.
For other classes, train and export a separate `.keras` cloud classifier and
configure, for example:

```json
{
  "schema_version": 3,
  "profile": "cats_dogs",
  "dataset": "data/cats_dogs/val",
  "classes": [
    {"folder": "cats", "name": "cat"},
    {"folder": "dogs", "name": "dog"}
  ],
  "edge": {"model": "models/edge.tflite", "config": "models/export_config.json"},
  "cloud": {
    "type": "keras",
    "model": "models/cloud.keras",
    "preprocessing": "unit_range",
    "output": "logits"
  },
  "experiments": {"jpeg_accuracy": {"qualities": [90, 50, 10]}}
}
```

Classes must be in **model output order**, matching the edge export config and
cloud outputs. The Keras cloud model must have one float32 NHWC
`[batch,224,224,3]` input and one `[batch,number_of_classes]` output. `preprocessing` is
`unit_range` (RGB divided by 255), `none` (RGB floats in 0–255), or `resnet50`
(Keras ResNet-50 preprocessing). `output` is `logits` (softmax is applied)
or `probabilities` (nonnegative values summing to one). Custom Keras layers
must be loadable by Keras without additional custom objects.

Experiments 1, 2, 3 and 5 support `--input`; Experiment 3 also supports edge
model overrides. Explicit CLI values override
settings, with effective paths recorded in metadata. Experiment 3's frame
remains 224×224 RGB565. The desktop edge interpreter supports different class
counts with `--desktop-emulation`; the default device path requires
`--edge-device PORT` and the existing ten-class firmware.
Training and firmware configuration are not yet generalized.

Each runner writes under its own `experiments/<profile>/<run>` directory
(Experiments 1–3) or `output/<profile>/<run>` directory (Experiment 5 and
comparison). Without `--run`, a unique run name is generated. Pass
`--run NAME` to choose a new name; an existing name is rejected. Pass
`--settings PATH` to select settings or `--output PATH` to
write to an explicit directory, including when resuming a JPEG AI cache.
`--run` and `--output` cannot be combined. New runs save the selected profile
as `settings.json`; run-specific overrides are recorded in experiment metadata
where available. A reused output directory must have compatible settings.
Explicit output paths can overwrite existing results, except in Experiment 2,
which requires a fresh directory. Profiles and saved settings must use schema 3.

Existing local ImageWoof results were moved under the `imagewoof` profile,
without changing their contents. They may lack settings snapshots, and paths
inside historical metadata still refer to their original locations.

### 1. LoRa Transfer Timing

Uploads ImageWoof frames to the edge device and measures RAW and JPEG
transfers over LoRa. It requires both boards; see the
[Experiment 1 README](experiments/1_LoRa_Transfer_Timing/README.md).

```powershell
python experiments\1_LoRa_Transfer_Timing\run_experiment.py --edge-port COM7 --bridge-port COM9 --limit-per-class 1 --run sf7-pilot
```

### 2. JPEG Compression vs. Remote Accuracy
Measures how JPEG quality affects ImageWoof classification accuracy by evaluating the same dataset across quality levels and comparing the degradation curve against baseline model performance.

#### Compile and run
```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -r experiments/2_Jpeg_Compression_VS_Accuracy_Laptop/requirements.txt
Set-Location experiments\2_Jpeg_Compression_VS_Accuracy_Laptop
python run_experiment.py --run my-run
python plot_comparison.py --output experiments\imagewoof\my-run
```

This experiment writes its outputs under `experiments/2_Jpeg_Compression_VS_Accuracy_Laptop/experiments/` and produces metrics and plots for the JPEG-quality sweep.

### 3. Edge vs. JPEG-Compressed Remote Accuracy
Compares JPEG-compressed cloud inference against edge-device inference using the same device-style frame.

#### Prerequisite
The edge model must exist before this experiment runs:
- [ImageWoofTraining/gen/imagewoof_model.tflite](ImageWoofTraining/gen/imagewoof_model.tflite)
- [ImageWoofTraining/gen/export_config.json](ImageWoofTraining/gen/export_config.json)

The actual export path is:
1. train the ImageWoof checkpoint with `ImageWoofTraining/main.py`
2. export the int8 TFLite model with `ImageWoofTraining/export_tflite.py`
3. run Experiment 2 to create JPEGs and cloud predictions, then pass that run to Experiment 3
4. flash `usb_infer` with the selected model and provide its CDC 1 protocol port

Linux/macOS:
```bash
source .venv/bin/activate
cd ImageWoofTraining
python -m pip install -r requirements.txt
python -m pip install -r requirements-export.txt
python main.py
python export_tflite.py
cd ..
python experiments/2_Jpeg_Compression_VS_Accuracy_Laptop/run_experiment.py --run my-run
python experiments/3_Jpge_Edge_VS_Cloud_Accuracy/run_experiment.py --experiment2 experiments/2_Jpeg_Compression_VS_Accuracy_Laptop/experiments/imagewoof/my-run --edge-device /dev/ttyACM1
```

PowerShell on Windows:
```powershell
.\.venv\Scripts\Activate.ps1
cd ImageWoofTraining
python -m pip install -r requirements.txt
python -m pip install -r requirements-export.txt
python main.py
python export_tflite.py
cd ..
python experiments\2_Jpeg_Compression_VS_Accuracy_Laptop\run_experiment.py --run my-run
python experiments\3_Jpge_Edge_VS_Cloud_Accuracy\run_experiment.py --experiment2 experiments\2_Jpeg_Compression_VS_Accuracy_Laptop\experiments\imagewoof\my-run --edge-device COM8
```

#### Quick smoke test
```bash
cd ImageWoofTraining
source ../.venv/bin/activate
IMAGEWOOF_EPOCHS=1 IMAGEWOOF_DISTILLATION_WEIGHT=0 IMAGEWOOF_BATCH_SIZE=64 IMAGEWOOF_PARALLEL_CALLS=8 python main.py
python export_tflite.py
cd ..
python experiments/2_Jpeg_Compression_VS_Accuracy_Laptop/run_experiment.py --limit-per-class 1 --qualities 90 10 --run my-smoke-input
python experiments/3_Jpge_Edge_VS_Cloud_Accuracy/run_experiment.py --experiment2 experiments/2_Jpeg_Compression_VS_Accuracy_Laptop/experiments/imagewoof/my-smoke-input --limit-per-class 1 --qualities 90 10 --run my-smoke --edge-device /dev/ttyACM1
```

To redraw the saved results plots:
```powershell
python experiments\compare_experiments\plot_results.py --output experiments\3_Jpge_Edge_VS_Cloud_Accuracy\experiments\imagewoof\matched_frames
```

To compare saved Experiment 3 and JPEG AI results, including paired statistics,
see [compare_experiments](experiments/compare_experiments/README.md).

### 4. HI Synthesis

Simulates offloading using Experiment 3 predictions and Experiment 1 timing
measurements; see the [HI synthesis README](experiments/4_HI_synthesis/README.md).

### 5. JPEG AI Compression

Evaluates JPEG AI compression and remote classification; see the
[JPEG AI README](experiments/5_Jpeg_AI_Compression_VS_Accuracy_Laptop/README.md).

### Legacy laptop edge-model experiment

The former Experiment 2 is retained in
[legacy_Jpeg_Compression_VS_Accuracy_Edge_Model](experiments/legacy_Jpeg_Compression_VS_Accuracy_Edge_Model/README.md),
including its locally generated results.

### ImageWoof ResNet-50 Classifier
Uses an ImageNet-pretrained ResNet-50 model and restricts the output to the ten ImageWoof dog-breed classes for local classification and quick evaluation of single images.

#### Compile and run
```powershell
cd experiments\imagewoof_resnet50
python -m pip install -r requirements.txt
python classify.py "C:\path\to\image.jpg"
```

Optional top-k prediction selection:
```powershell
python classify.py "C:\path\to\image.jpg" --top 5
```

## Repository layout

```text
.
├── README.md
├── ImageWoofTraining/
├── firmware/
├── experiments/
├── laptop/
├── Documentation/
├── data/
├── TrainedModels/
└── ...
```

## Recommended workflow

1. Train and export the ImageWoof model from `ImageWoofTraining/`
2. Run the relevant experiment in `experiments/` to benchmark compression and accuracy
3. Flash the edge firmware in `firmware/edge/`
4. Flash the receiver firmware in `firmware/receiver/`
5. Validate the total pipeline using the laptop-side ingestion tools
