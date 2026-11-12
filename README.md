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

### 1. Compression Experiment 1
Measures how JPEG quality affects ImageWoof classification accuracy by evaluating the same dataset across quality levels and comparing the degradation curve against baseline model performance.

#### Compile and run
```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -r experiments/compression_experiment_1/requirements.txt
Set-Location experiments\compression_experiment_1
python run_experiment.py
python plot_comparison.py
```

This experiment writes its outputs under `experiments/compression_experiment_1/experiments/` and produces metrics and plots for the JPEG-quality sweep.

### 2. Compression Experiment 2
Runs a quantized TensorFlow Lite ImageWoof model directly on the laptop to study JPEG-quality degradation without requiring the ESP32 hardware. It evaluates the full holdout set and supports quick smoke checks with a limited subset.

#### Compile and run
```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -r experiments/compression_experiment_2/requirements.txt
python experiments/compression_experiment_2/run_experiment.py
```

For a smaller sanity check:
```powershell
python experiments/compression_experiment_2/run_experiment.py --limit-per-class 1 --qualities 95 50 10 --output experiments/compression_experiment_2/experiments/smoke
```

To regenerate plots:
```powershell
python experiments/compression_experiment_2/plot_comparison.py
```

### 3. Compression Experiment 3
Compares JPEG-compressed cloud inference against edge-device inference using the same device-style frame setup, making it useful for evaluating where compression starts to change the accuracy trade-off.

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
python experiments/compression_experiment_3/run_experiment.py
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
python experiments/compression_experiment_3/run_experiment.py
```

> `ImageWoofTraining/export_model.py` is a helper module, not a standalone entrypoint. The required artifacts are created by `main.py` and then packaged by `export_tflite.py`.

#### Quick smoke test
Use the project’s reduced CPU-friendly run to generate the artifacts and validate the path without waiting for a full training run:
```bash
cd ImageWoofTraining
source ../.venv/bin/activate
IMAGEWOOF_EPOCHS=1 IMAGEWOOF_DISTILLATION_WEIGHT=0 IMAGEWOOF_BATCH_SIZE=64 IMAGEWOOF_PARALLEL_CALLS=8 python main.py
python export_tflite.py
cd ..
python experiments/compression_experiment_3/run_experiment.py --limit-per-class 1 --qualities 90 10 --output experiments/compression_experiment_3/experiments/smoke
```

To redraw the saved results plots:
```powershell
python experiments/compression_experiment_3/plot_results.py
```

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

This README focuses on the current active ImageWoof workflow and the experiment-driven evaluation path used to tune the network-constrained deployment.