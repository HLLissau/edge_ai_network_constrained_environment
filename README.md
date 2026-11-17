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

### Output profiles

The experiment runners and comparison runner use
[`experiments/settings/imagewoof.json`](experiments/settings/imagewoof.json) by
default. For now, this file controls **output grouping only**; it does not
configure or validate the dataset, models, classes or preprocessing.

Each runner writes under its own `experiments/<profile>/<run>` directory
(Experiments 1–3) or `output/<profile>/<run>` directory (Experiment 4 and
comparison). Without `--run`, a unique run name is generated. Pass
`--run NAME` to choose a new name; an existing name is rejected. Pass
`--settings PATH` to select a different output profile or `--output PATH` to
write to an explicit directory, including when resuming a JPEG AI cache.
`--run` and `--output` cannot be combined. New runs save the selected profile
as `settings.json`; the other run parameters are recorded in the existing
experiment metadata where available. Explicit output paths can overwrite
existing results.

Existing local ImageWoof results were moved under the `imagewoof` profile,
without changing their contents. They may lack settings snapshots, and paths
inside historical metadata still refer to their original locations.

### 1. Compression Experiment 1
Measures how JPEG quality affects ImageWoof classification accuracy by evaluating the same dataset across quality levels and comparing the degradation curve against baseline model performance.

#### Compile and run
```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -r experiments/1_Jpeg_Compression_VS_Accuracy_Laptop/requirements.txt
Set-Location experiments\1_Jpeg_Compression_VS_Accuracy_Laptop
python run_experiment.py --run my-run
python plot_comparison.py --output experiments\imagewoof\my-run
```

This experiment writes its outputs under `experiments/1_Jpeg_Compression_VS_Accuracy_Laptop/experiments/` and produces metrics and plots for the JPEG-quality sweep.

### 2. Compression Experiment 2
Runs a quantized TensorFlow Lite ImageWoof model on the laptop to evaluate JPEG-quality degradation. It evaluates the full holdout set and supports smoke checks with a limited subset.

#### Compile and run
```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -r experiments/2_Jpeg_Compression_VS_Accuracy_Edge_Model/requirements.txt
python experiments/2_Jpeg_Compression_VS_Accuracy_Edge_Model/run_experiment.py
```

For a smaller sanity check:
```powershell
python experiments/2_Jpeg_Compression_VS_Accuracy_Edge_Model/run_experiment.py --limit-per-class 1 --qualities 95 50 10 --run my-smoke
```

To regenerate plots:
```powershell
python experiments/2_Jpeg_Compression_VS_Accuracy_Edge_Model/plot_comparison.py --output experiments/2_Jpeg_Compression_VS_Accuracy_Edge_Model/experiments/imagewoof/my-smoke
```

### 3. Compression Experiment 3
Compares JPEG-compressed cloud inference against edge-device inference using the same device-style frame.

#### Prerequisite
The edge model must exist before this experiment runs:
- [ImageWoofTraining/gen/imagewoof_model.tflite](ImageWoofTraining/gen/imagewoof_model.tflite)
- [ImageWoofTraining/gen/export_config.json](ImageWoofTraining/gen/export_config.json)

The actual export path is:
1. train the ImageWoof checkpoint with `ImageWoofTraining/main.py`
2. export the int8 TFLite model with `ImageWoofTraining/export_tflite.py`
3. run the Experiment 3 script

Linux/macOS:
```bash
source .venv/bin/activate
cd ImageWoofTraining
python -m pip install -r requirements.txt
python -m pip install -r requirements-export.txt
python main.py
python export_tflite.py
cd ..
python experiments/3_Jpge_Edge_VS_Cloud_Accuracy/run_experiment.py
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
python experiments/3_Jpge_Edge_VS_Cloud_Accuracy/run_experiment.py
```

#### Quick smoke test
```bash
cd ImageWoofTraining
source ../.venv/bin/activate
IMAGEWOOF_EPOCHS=1 IMAGEWOOF_DISTILLATION_WEIGHT=0 IMAGEWOOF_BATCH_SIZE=64 IMAGEWOOF_PARALLEL_CALLS=8 python main.py
python export_tflite.py
cd ..
python experiments/3_Jpge_Edge_VS_Cloud_Accuracy/run_experiment.py --limit-per-class 1 --qualities 90 10 --run my-smoke
```

To redraw the saved results plots:
```powershell
python experiments\compare_experiments\plot_results.py --output experiments\3_Jpge_Edge_VS_Cloud_Accuracy\experiments\imagewoof\matched_frames
```

To compare saved Experiment 3 and JPEG AI results, including paired statistics,
see [compare_experiments](experiments/compare_experiments/README.md).

### 4. ImageWoof ResNet-50 Classifier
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
