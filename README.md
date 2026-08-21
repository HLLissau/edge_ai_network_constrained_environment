# Embedded AI Edge Device with LoRa Communication

**DTU Masters Thesis Project: Embedded AI in Network-Constrained Devices**

---

## Overview

This project implements an embedded AI edge device system that communicates sensor data and inference results over LoRa to a receiver, which forwards the data to a laptop for processing and storage. The system is designed for network-constrained environments and serves as the foundation for researching AI deployment on resource-limited hardware.

### Core Concept
- **Edge AI**: AI inference runs on an ESP32S3 Sense microcontroller
- **LoRa Communication**: Low-power, long-range wireless transmission using RFM96W 433 MHz modules
- **Cloud Processing**: Laptop receives data via UART-over-USB for additional processing and database storage
- **Dual Data Path**: Supports both processed "results" and raw sensor "rawData" packages

---

## System Architecture

```
┌─────────────────┐    ┌─────────────────┐    ┌─────────────────┐
│  Edge Device     │    │   Receiver       │    │    Laptop       │
│  ESP32S3 Sense   │───▶│  ESP32S3         │───▶│  (Cloud Compute) │
│  + RFM96W 433MHz │ LoRa │ + RFM96W 433MHz │ UART │  PostgreSQL     │
│  + Camera        │    │                 │ over │  + Docker       │
│  + Microphone    │    │                 │ USB  │  + Python        │
└─────────────────┘    └─────────────────┘    └─────────────────┘
```

### Data Flow
```
Edge Device → LoRa (RFM96W 433 MHz) → Receiver → UART-over-USB → Laptop → PostgreSQL
```

### Message Types
1. **results**: `{ timestamp, result: { Name, accuracy } }` - Inference results from edge
2. **rawData**: `{ timestamp, bitstring, sizeOfBitstring }` - Raw sensor data for cloud processing (≤1024 bits)

---

## Project Phases

### Phase 1: Proof of Concept (PoC) - < 1 Week
Establish the complete communication pipeline from edge to database.

**Success Criteria:**
- Edge device sends JSON messages via LoRa
- Receiver forwards messages to laptop via UART-over-USB
- Laptop stores messages in PostgreSQL with edge-generated timestamps
- Basic retry mechanism for failed transmissions

### Phase 2: Research - 3 Months
After PoC, the project continues with agile sprints focusing on:
- Transfer rate analysis
- Latency measurement
- Accuracy validation
- Power usage optimization
- Iterative feature expansion

---

## Directory Structure

```
.
├── README.md                     # This file - project overview
├── firmware/                      # ESP32S3 firmware (edge + receiver)
│   ├── edge/
│   └── receiver/
├── laptop/                        # Laptop communication pipeline (PoC)
│   ├── src/
│   └── docker-compose.yml
├── ai_training/                  # Laptop AI training project (post-PoC)
│   ├── src/
│   └── docker-compose.yml
├── tests/                         # Test scripts
│   ├── edge_tests/
│   ├── receiver_tests/
│   ├── laptop_tests/
│   └── ai_tests/
└── Documentation/
    └── Mistral/
        ├── README.md           # Detailed development guide
        └── PoC/
            └── prd.md          # Product Requirements Document
```

---

## Hardware Components

| Component | Model | Role | Language |
|-----------|-------|------|----------|
| Edge Device | Seed Studio Xiao ESP32S3 Sense | AI inference, LoRa TX | C |
| LoRa Module | RFM96W 433 MHz | Wireless communication | - |
| Receiver | ESP32S3 | LoRa RX, UART forwarding | C |
| Cloud Compute | Laptop | Data processing, storage | Python |
| Database | PostgreSQL | Data persistence | - |

---

## Software Stack

| Component | Technology |
|-----------|------------|
| Edge Firmware | ESP-IDF / Arduino framework |
| LoRa Library | RadioLib (recommended) |
| Laptop Runtime | Python 3.x |
| Database | PostgreSQL |
| Containerization | Docker + Docker Compose |
| Development | Cross-platform (Linux/Windows) |

---

## Quick Start

### For a Fresh Session or New Developer

1. **Read the documentation:**
   - Start with this `README.md` for project overview
   - See `Documentation/Mistral/README.md` for development details, Kanban board, and implementation steps
   - Review `Documentation/Mistral/PoC/prd.md` for full requirements

2. **Set up the project structure:**
   ```bash
   # From the repository root
   mkdir -p firmware/edge/src firmware/edge/include firmware/receiver/src firmware/receiver/include
   mkdir -p laptop/src tests/edge_tests tests/receiver_tests tests/laptop_tests
   mkdir -p ai_training/src tests/ai_tests
   ```

3. **Begin with PoC:**
   - Follow the Kanban board in `Documentation/Mistral/README.md`
   - Start with hardware setup and development environment
   - Use the testing checklist to verify each component

---

## Documentation

| Document | Location | Purpose |
|----------|----------|---------|
| Project Overview | `README.md` | High-level project description |
| Development Guide | `Documentation/Mistral/README.md` | Implementation steps, Kanban, resources |
| Product Requirements | `Documentation/Mistral/PoC/prd.md` | Full technical specifications |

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
2. What baud rate should be used for UART-over-USB communication?

---

## License & Attribution

This project is part of a DTU Masters Thesis in Embedded AI for Network-Constrained Devices.

---

## Contact

For questions about this project, refer to the documentation in `Documentation/Mistral/` or consult the PRD for technical specifications.