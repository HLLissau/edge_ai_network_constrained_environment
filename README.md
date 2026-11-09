# Embedded AI Edge Device with ImageWoof Classification

**DTU Masters Thesis Project: Embedded AI in Network-Constrained Devices**

---

## Overview

This repository contains the active implementation of an embedded AI edge pipeline for image classification using an ImageWoof-trained model on the ESP32-S3-Sense platform. The project has moved away from the earlier proof-of-concept and facial-recognition work and now focuses on a compact, deployable ImageWoof classifier that runs on the edge device and communicates results over LoRa to a receiver and laptop pipeline.

### Core Concept
- **Edge AI**: Image classification runs on an ESP32S3 Sense using a compact TensorFlow Lite model
- **Model Training**: The training workflow lives in `ImageWoofTraining/` and exports the final model to the firmware tree
- **LoRa Communication**: Low-power, long-range wireless transmission using RFM96W 433 MHz modules
- **Cloud Processing**: The receiver forwards UART data to the laptop for processing, validation, and database storage
- **Active Workflow**: Results and sensor payloads are sent through the same end-to-end pipeline used for model evaluation and system validation

---

## Current Status

**Active focus: ImageWoof-based edge classification pipeline**

### Active components
- [x] ImageWoof training pipeline in `ImageWoofTraining/`
- [x] ESP32-S3 edge firmware with camera + inference + LoRa transmit path
- [x] Receiver firmware for LoRa-to-UART forwarding
- [x] Laptop communication components for data ingestion and storage
- [x] Docker-based local tooling for model export and validation

### Legacy / archived content
- `poc_facial_training/` is kept as a historical reference for the earlier facial-recognition PoC work and is no longer the active project path
- The current model work should be read from `ImageWoofTraining/README.md` and the edge firmware docs in `firmware/edge/`

---

## System Architecture

```
┌─────────────────┐    ┌─────────────────┐    ┌─────────────────┐
│  Edge Device     │    │   Receiver       │    │    Laptop       │
│  ESP32S3 Sense   │───▶│  ESP32S3         │───▶│  (Cloud Compute) │
│  + Camera        │ LoRa │ + RFM96W 433MHz │ UART │  PostgreSQL     │
│  + ImageWoof     │    │                 │ over │  + Docker       │
│  + LoRa TX       │    │                 │ USB  │  + Python        │
└─────────────────┘    └─────────────────┘    └─────────────────┘
```

### Data Flow
```
Camera → ESP32-S3 inference → LoRa → Receiver → UART-over-USB → Laptop → PostgreSQL
```

### Message Types
1. **results**: `{ timestamp, result: { Name, accuracy } }` - classification output from the edge device
2. **rawData**: `{ timestamp, bitstring, sizeOfBitstring }` - raw payloads used for downstream validation and debugging

---

## Repository Structure

```
.
├── README.md                        # Project overview and active workflow
├── ImageWoofTraining/               # Active training and export pipeline
│   ├── README.md
│   ├── docker-compose.yml
│   ├── Dockerfile
│   ├── run.sh
│   ├── export_model.py
│   └── main.py
├── firmware/
│   ├── common/
│   ├── edge/                       # Edge firmware for ImageWoof inference + LoRa TX
│   └── receiver/                   # Receiver firmware for LoRa RX + UART forwarding
├── experiments/                     # Offline compression / accuracy experiments
│   ├── compression_experiment_1/
│   ├── compression_experiment_2/
│   ├── compression_experiment_3/
│   └── imagewoof_resnet50/         # Shared ResNet-50 cloud classifier
├── laptop/                          # Laptop data ingestion and storage pipeline
│   ├── src/
│   ├── tests/
│   ├── Dockerfile
│   ├── docker-compose.yml
│   └── requirements.txt
├── tests/
│   ├── ai_tests/
│   ├── edge_tests/
│   ├── laptop_tests/
│   └── receiver_tests/
├── Documentation/
│   └── Mistral/
│       ├── README.md
│       └── PoC/
│           └── prd.md            # Historical project requirements note
├── poc_facial_training/             # Legacy / archived facial-recognition PoC
│   ├── README.md
│   └── DESIGN_AND_IMPLEMENTATION.md
├── TrainedModels/
│   ├── models.c
│   └── models.h
└── ImageWoofTraining/gen/           # Generated model export outputs
```

---

## Active Project Workflow

### 1. Train the model
Use the ImageWoof training pipeline in `ImageWoofTraining/` to:
- download and prepare the ImageWoof dataset
- train a compact classifier
- quantize it to TensorFlow Lite
- export generated model files into the firmware tree

### 2. Run the edge firmware
The firmware in `firmware/edge/` is responsible for:
- capturing camera frames
- running inference with the exported model
- formatting a JSON result message
- sending that message over LoRa

### 3. Receive and forward data
The receiver firmware in `firmware/receiver/` handles:
- receiving LoRa traffic
- validating message structure
- forwarding data over UART to the laptop

### 4. Store and analyse the results
The laptop pipeline in `laptop/` ingests the UART stream, parses incoming messages, and stores them in PostgreSQL for validation and analysis.

---

## Documentation

| Document | Location | Purpose |
|----------|----------|---------|
| Project Overview | `README.md` | Current ImageWoof-based project summary |
| Training Pipeline | `ImageWoofTraining/README.md` | Model training, export, and validation workflow |
| Edge Firmware | `firmware/edge/README.md` | ESP32-S3 inference and transmission firmware |
| Receiver Firmware | `firmware/receiver/README.md` | LoRa receiver and UART forwarder |
| Development Notes | `Documentation/Mistral/README.md` | Historical / active implementation notes |
| Legacy PoC | `poc_facial_training/README.md` | Archived facial-recognition prototype |

---

## Quick Start

### Shared Python Environment

Use the repository-root `.venv` for local Python training, laptop tools, and
compression experiments. The existing environment uses Python 3.12 and includes
the ROCm PyTorch training packages; do not recreate it or replace those packages
when installing experiment dependencies. Model export still uses its Linux
Docker environment as described in the training documentation.

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -r experiments/compression_experiment_2/requirements.txt
python experiments/compression_experiment_2/run_experiment.py
```

The embedded CNN experiment is documented in
[experiments/compression_experiment_2/README.md](experiments/compression_experiment_2/README.md).
Its default evaluates the complete ImageWoof holdout at the same JPEG qualities
as experiment 1. The duplicate `.venv-1` was removed after validating the
experiment in `.venv`. TensorBoard was retained in `.venv` and upgraded to 2.21
to support the existing setuptools version. To restore that optional tool:

```powershell
python -m pip install "tensorboard>=2.21,<2.22"
```

Select `.venv/Scripts/python.exe` in VS Code. Open a fresh terminal and activate
`.venv` rather than reusing a terminal activated against the removed environment.

### Device Workflow

1. Review the active training workflow in `ImageWoofTraining/README.md`.
2. Build and export the model so the firmware tree receives the generated model files.
3. Flash the edge firmware from `firmware/edge/`.
4. Flash the receiver firmware from `firmware/receiver/`.
5. Run the laptop pipeline and verify end-to-end message flow.

> The repository is no longer organized around the old facial-recognition PoC. The active model is ImageWoof, and the documentation should be read with that workflow in mind.

---

## Key Features

✅ **Network-Constrained AI**: Designed for embedded devices with limited connectivity
✅ **Dual Data Path**: Supports both processed results and raw sensor data
✅ **Cross-Platform**: Development environment works on Linux and Windows
✅ **Modular Architecture**: Clear separation between edge, receiver, and cloud components
✅ **Extensible**: Built to support future AI training and research phases

---

## Open Questions

To be resolved during PoC development:
1. What specific spreading factor (SF), bandwidth (BW), and coding rate (CR) should be used for LoRa in the PoC?

### ✅ Resolved
- **UART Baud Rate**: 115200 (standard for ESP32S3 USB CDC, confirmed working with receiver)

---

## Testing Strategy

### Rigid Testing Requirements
To ensure new additions do not break current implementation, this project enforces:

1. **Test-Driven Development (TDD)**
   - All new features must have corresponding tests before implementation
   - Tests must pass before code is considered complete

2. **Test Coverage**
   - Minimum 80% code coverage required for all Python code
   - Use `pytest --cov` to verify coverage
   - Coverage reports must be reviewed before merging

3. **Test Types**
   | Type | Location | Purpose |
   |------|----------|---------|
   | Unit Tests | `*/tests/` | Test individual functions in isolation |
   | Integration Tests | `*/tests/` | Test component interactions |
   | End-to-End Tests | `tests/` | Test complete system workflow |

4. **Continuous Integration**
   - All tests must pass before code is committed
   - Tests run automatically on push/pull requests
   - Database tests are marked and can be skipped with `-m "not database"`

5. **Test Execution**
   ```bash
   # Run all tests
   pytest
   
   # Run with coverage
   pytest --cov=src --cov-report=term-missing
   
   # Run only fast tests
   pytest -m "not slow and not integration and not database"
   
   # Run specific test file
   pytest tests/test_processor.py -v
   ```

6. **Test Data**
   - Sample test messages in `tests/fixtures/`
   - Mock objects for hardware dependencies
   - Test database uses separate instance from production

---

## License & Attribution

This project is part of a DTU Masters Thesis in Embedded AI for Network-Constrained Devices.

---

## Contact

For questions about this project, refer to the documentation in `Documentation/Mistral/` or consult the PRD for technical specifications.