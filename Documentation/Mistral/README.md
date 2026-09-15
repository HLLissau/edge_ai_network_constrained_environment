# Embedded AI Edge Device with ImageWoof Workflow

## Project Overview
This repository supports a master's thesis project in embedded AI for network-constrained devices. The active system is now centered on an ESP32-S3-Sense edge device running a compact ImageWoof classifier and sending inference results to a receiver over LoRa, which then forwards the data to a laptop for processing and storage.

**System Architecture:**
- **Edge Device**: ESP32S3 Sense with camera and RFM96W 433 MHz LoRa module
- **Receiver**: ESP32S3 with RFM96W 433 MHz LoRa module
- **Cloud Compute**: Laptop connected via UART-over-USB from the receiver
- **Database**: PostgreSQL for structured message storage
- **Model Workflow**: `ImageWoofTraining/` prepares and exports the classification model used on the edge device

---

## Current Project Direction

The repository has shifted away from the earlier facial-recognition proof-of-concept. The active implementation is an ImageWoof-based image-classification pipeline.

### Current objective
Build and validate the end-to-end pipeline:
```
Camera → ESP32-S3 inference → LoRa → Receiver → UART-over-USB → Laptop → PostgreSQL
```

### Active workstreams
- ✅ ImageWoof training and export pipeline in `ImageWoofTraining/`
- ✅ Edge firmware for image capture, model inference, and LoRa transmission
- ✅ Receiver firmware for LoRa-to-UART forwarding
- ✅ Laptop data pipeline for parsing and database storage
- 🔄 Validation of the full edge-to-cloud pipeline with the ImageWoof model in place

### Key decisions
| Aspect | Decision |
|--------|----------|
| Model | ImageWoof classifier |
| Edge Hardware | ESP32S3 Sense |
| Receiver Hardware | ESP32S3 |
| LoRa Module | RFM96W 433 MHz |
| Edge/Receiver Language | C/C++ |
| Laptop Language | Python |
| Training Environment | Docker + Docker Compose |
| Database | PostgreSQL |
| Active Training Path | `ImageWoofTraining/` |

---

## Repository Layout

```
/project-root/
├── README.md                     # Project overview
├── ImageWoofTraining/            # Active model training and export pipeline
│   ├── README.md
│   ├── docker-compose.yml
│   ├── Dockerfile
│   ├── run.sh
│   ├── export_model.py
│   └── main.py
├── firmware/
│   ├── common/
│   ├── edge/                     # ESP32S3 Sense firmware with inference + LoRa TX
│   └── receiver/                 # ESP32S3 receiver firmware with LoRa RX + UART forwarding
├── laptop/                       # Laptop ingestion and database pipeline
│   ├── src/
│   ├── tests/
│   ├── Dockerfile
│   └── docker-compose.yml
├── tests/
│   ├── ai_tests/
│   ├── edge_tests/
│   ├── laptop_tests/
│   └── receiver_tests/
├── Documentation/
│   └── Mistral/
│       ├── README.md
│       └── PoC/
│           └── prd.md           # Historical notes retained for reference
├── poc_facial_training/          # Legacy facial-recognition PoC archive
│   ├── README.md
│   └── DESIGN_AND_IMPLEMENTATION.md
└── TrainedModels/
    ├── models.c
    └── models.h
```

---

## Active Workflow

### Model training
The ImageWoof workflow is the canonical training path. It prepares the dataset, trains the compact classifier, exports the quantized model, and integrates the generated C headers back into the edge firmware.

### Edge deployment
The edge firmware uses the exported model to classify live camera frames and send classification results over LoRa.

### Receiver path
The receiver ensures that the LoRa messages are captured reliably and forwarded over UART to the laptop pipeline.

### Data handling
The laptop side validates, stores, and analyses the received payloads, allowing benchmarking of inference, message reliability, and system timing.

---

## Documentation

- **Project overview**: `README.md`
- **Model training**: `ImageWoofTraining/README.md`
- **Edge firmware**: `firmware/edge/README.md`
- **Receiver firmware**: `firmware/receiver/README.md`
- **Legacy facial-recognition PoC**: `poc_facial_training/README.md`

---

## Notes

This repository still contains older documentation and a legacy facial-recognition prototype, but these should be treated as historical reference material. The active development direction is the ImageWoof-based embedded classification workflow.

---
### Hardware Verification
- [ ] RFM96W module responds on edge ESP32S3
- [ ] RFM96W module responds on receiver ESP32S3
- [x] ESP32S3 receiver connected to PC (COM6) - **Verified**
- [x] UART connection from receiver to laptop established (115200 baud) - **Verified via test messages**
- [ ] LoRa communication range test (close proximity)

### Firmware Verification
- [ ] Edge: LoRa transmission successful
- [ ] Edge: JSON serialization works for both message types
- [ ] Edge: Timestamp is generated and included
- [ ] Edge: Retry mechanism functions
- [x] Receiver: Synthetic validation message generation - **Verified**
- [x] Receiver: UART forwarding to laptop works (115200 baud) - **Verified**
- [x] **Laptop receives both message types via UART** - **Verified 2026-08-21**
  - ✅ results: `{"timestamp": "...", "result": {"Name": "...", "accuracy": ...}}`
  - ✅ rawData: `{"timestamp": "...", "bitstring": "...", "sizeOfBitstring": N}`

### Laptop Verification
- [x] UART receiver captures incoming data - **Verified via manual test**
- [x] JSON parsing validates message structure - **Verified via unit tests**
- [x] rawData processing pipeline executes - **Verified via unit tests**
- [x] PostgreSQL storage works for both message types - **Verified via unit tests**
- [x] Error logging captures malformed data - **Verified via unit tests**

### End-to-End Test
- [ ] Edge sends results package → Receiver forwards → Laptop stores in DB
- [ ] Edge sends rawData package → Receiver forwards → Laptop processes and stores in DB
- [x] **Receiver sends results → Laptop stores in DB** - **Verified 2026-08-21**
- [x] **Receiver sends rawData → Laptop processes and stores in DB** - **Verified 2026-08-21**
- [x] All timestamps preserved from edge to database - **Verified (edge timestamps stored)**

---

## Resources

### Hardware Documentation
- [Seed Studio Xiao ESP32S3 Sense](https://wiki.seeedstudio.com/XIAO_ESP32S3_Sense/) - Datasheet, pinout, specifications
- [RFM96W LoRa Module](https://www.hoperf.com/modules/lora/RFM96W.html) - Datasheet and technical reference
- [ESP32-S3 Datasheet](https://www.espressif.com/sites/default/files/documentation/esp32-s3_datasheet_en.pdf) - Official Espressif documentation

### Software & Libraries
- [ESP-IDF Framework](https://docs.espressif.com/projects/esp-idf/en/latest/) - Official ESP32 development framework
- [Arduino-ESP32 Core](https://github.com/espressif/arduino-esp32) - Arduino support for ESP32
- [RadioLib](https://github.com/jgromes/RadioLib) - Recommended C++ library for RFM96W (Arduino-compatible)
- [pyserial](https://pyserial.readthedocs.io/en/latest/) - Python serial port library
- [psycopg2](https://www.psycopg.org/docs/) - PostgreSQL adapter for Python
- [Docker Documentation](https://docs.docker.com/) - Containerization guides
- [Docker Compose](https://docs.docker.com/compose/) - Multi-container setup
- [PostgreSQL](https://www.postgresql.org/docs/) - Database documentation

### Development Tools
- [PlatformIO](https://platformio.org/) - Cross-platform IDE for embedded development
- [VS Code](https://code.visualstudio.com/) - Recommended editor with Docker integration

---

## Testing Requirements

### Rigid Testing Enforcement
To prevent regressions and ensure system reliability:

1. **Before Implementation**
   - Write tests first (TDD approach)
   - Tests define expected behavior before code is written
   - Add tests to Kanban as separate tasks

2. **Test Coverage**
   - All Python code must maintain ≥80% test coverage
   - Run `pytest --cov=src --cov-report=term-missing` to check
   - Coverage reports are mandatory for all PRs

3. **Test Suites per Component**
   | Component | Test Location | Current Status |
   |-----------|---------------|---------------|
   | Edge Firmware | `firmware/edge/tests/` | To be created |
   | Receiver Firmware | `firmware/receiver/tests/` | To be created |
   | Laptop Receiver | `laptop/tests/test_receiver.py` | ✅ 21 tests |
   | Laptop Processor | `laptop/tests/test_processor.py` | ✅ 10 tests |
   | Laptop Storage | `laptop/tests/test_storage.py` | ✅ 18 tests |
   | **Total** | | **49 tests, 82% coverage** ✅ (exceeds 80% minimum) |

4. **Testing Workflow**
   ```
   1. Add new test file for component
   2. Write tests for all public functions
   3. Run tests (they should fail initially)
   4. Implement code to make tests pass
   5. Run full test suite to ensure no regressions
   6. Check coverage meets 80% minimum
   ```

5. **Integration Testing**
   - End-to-end tests in root `tests/` directory
   - Test complete pipeline: Edge → LoRa → Receiver → UART → Laptop → DB
   - Hardware-in-the-loop tests where possible

6. **Regression Protection**
   - All existing tests must pass after any change
   - New code must not reduce overall test coverage
   - Breaking changes require updating affected tests

---

## Getting Started for a Fresh Session

1. Read the PRD: `Documentation/Mistral/PoC/prd.md`
2. Review this README for current status, Kanban board, and next steps
3. Check the `Documentation/Mistral/PoC/` directory for any additional documents
4. Create the project directory structure (see above)
5. Begin with tasks in the **To Do** column, respecting dependencies shown in Workflow Notes
6. **Write tests first** for any new functionality (see Testing Requirements above)
7. Use the Resources section to access relevant documentation
8. Follow the PoC Timeline as a guide for the 1-week deadline
9. Move tasks to **In Progress** as you begin working on them
10. Verify each component using the Testing Checklist
11. Run `pytest` before considering any task complete
