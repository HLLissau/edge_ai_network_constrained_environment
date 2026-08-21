# Embedded AI Edge Device with LoRa Communication

## Project Overview
This is a master's thesis project in embedded AI for network-constrained devices. The system enables an edge AI device to communicate data to a receiver via LoRa, which then forwards to a laptop for processing and storage.

**System Architecture:**
- **Edge Device**: Seed Studio Xiao ESP32S3 Sense with RFM96W 433 MHz LoRa module
- **Receiver**: ESP32S3 with RFM96W 433 MHz LoRa module
- **Cloud Compute**: Laptop (connected via UART-over-USB from receiver)
- **Database**: PostgreSQL with strict schema

---

## Current Phase: Proof of Concept (PoC)
**Deadline: Under 1 week**

### PoC Objective
Establish the complete communication pipeline:
```
Edge Device → LoRa (RFM96W 433 MHz) → Receiver → UART-over-USB → Laptop → PostgreSQL
```

### Key Decisions Made
| Aspect | Decision |
|--------|----------|
| Message Format | JSON with edge-generated timestamps |
| Package Types | `results` (inference data) and `rawData` (sensor data) |
| Edge Hardware | Seed Studio Xiao ESP32S3 Sense |
| Receiver Hardware | ESP32S3 |
| LoRa Module | RFM96W 433 MHz |
| Edge/Receiver Language | C |
| Laptop Language | Python |
| Development Environment | Docker + Docker Compose (cross-platform Linux/Windows) |
| Database | PostgreSQL with strict schema |
| Bitstring Limit | 1024 bits (for PoC) |

---

## Kanban Board

### 📋 Backlog
*(Tasks waiting for dependencies or lower priority)*

**Receiver Firmware (C)**
- [ ] Set up development environment for ESP32S3
- [ ] Implement LoRa reception using RFM96W library
- [ ] Implement UART-over-USB forwarding to laptop
- [ ] Configure appropriate baud rate for UART

**Laptop Software (Python)**
- [ ] Implement rawData processing pipeline
- [ ] Implement PostgreSQL storage with strict schema
- [ ] Implement error logging to database with malformed data
- [ ] Configure Docker with serial port pass-through

**Database**
- [ ] Define PostgreSQL schema:
  - Messages table (results and rawData)
  - Error log table
  - Include timestamp fields for all entries
- [ ] Create Docker Compose configuration for PostgreSQL

---

### 🚀 To Do
*(Ready to start, no dependencies)*

**Hardware Setup**
- [ ] Connect RFM96W LoRa modules to both ESP32S3 boards
- [ ] Connect receiver ESP32S3 to laptop via USB (UART configuration)
- [ ] Verify all hardware connections

**Development Environment**
- [ ] Set up Docker environment with PostgreSQL container on laptop
- [ ] Install pyserial for UART communication
- [ ] Install psycopg2 for PostgreSQL

**Edge Device Firmware (C)**
- [ ] Set up development environment for ESP32S3 (ESP-IDF or Arduino)
- [ ] Implement LoRa transmission using RFM96W library
- [ ] Implement JSON serialization for both message types:
  - `results`: `{ timestamp, result: { Name, accuracy } }`
  - `rawData`: `{ timestamp, bitstring, sizeOfBitstring }`
- [ ] Implement timestamp generation (RTC or system time)
- [ ] Implement boolean flag to select package type
- [ ] Implement basic retry mechanism for failed transmissions

**Laptop Software (Python)**
- [x] Create project structure (Dockerfile, docker-compose.yml, requirements.txt)
- [x] Implement UART receiver using pyserial (`src/receiver.py`)
- [x] Implement JSON validation against defined schemas
- [x] Implement rawData processing pipeline (`src/processor.py`)
- [x] Implement PostgreSQL storage (`src/storage.py`)
- [x] Create unit tests (test_receiver.py, test_processor.py, test_storage.py)
- [ ] Implement error logging to database with malformed data
- [ ] Configure Docker with serial port pass-through

---

### 🔄 In Progress
*(Currently being worked on)*

*(None - fresh start)*

---

### ✅ Done
*(Completed tasks)*

*(None - fresh start)*

---

## Workflow Notes

### Task Dependencies
```
Hardware Setup → Edge Firmware
                 → Receiver Firmware
                    
Development Environment → Laptop Software
                        → Database
                        → Docker Configuration
```

### Suggested Order of Work
1. **Start with Hardware Setup** (blocks firmware development)
2. **Set up Development Environment** (can be done in parallel with hardware)
3. **Edge Device Firmware** (once hardware is ready)
4. **Receiver Firmware** (once hardware is ready)
5. **Laptop Software** (once development environment is ready)
6. **Database & Docker** (once development environment is ready)

### Parallelizable Tasks
- Hardware Setup + Development Environment Setup
- Edge Firmware + Receiver Firmware (once hardware is ready)
- Laptop Software + Database Schema (once development environment is ready)

---

## Post-PoC Workflow

After PoC completion, the project will continue in an **agile format with sprints**:

1. **Research Phase** (Next after PoC)
   - Transfer rate analysis
   - Latency measurement
   - Accuracy validation
   - Power usage optimization

2. **Iterative Development**
   - Each sprint will have defined goals and deliverables
   - Continuous integration of findings from research phase
   - Gradual expansion of features based on PoC foundation

---

## Documentation

- **Product Requirements Document (PRD)**: `Documentation/Mistral/PoC/prd.md`
  - Contains full system requirements, success metrics, and technical specifications

## Open Questions to Resolve During PoC
1. What specific spreading factor (SF), bandwidth (BW), and coding rate (CR) should be used for LoRa?
2. What baud rate should be used for UART-over-USB communication?

---

## Project Directory Structure
```
/project-root/
├── firmware/
│   ├── edge/                  # ESP32S3 Sense firmware
│   │   ├── src/
│   │   ├── include/
│   │   └── CMakeLists.txt
│   └── receiver/              # ESP32S3 Receiver firmware
│       ├── src/
│       ├── include/
│       └── CMakeLists.txt
├── laptop/                   # Laptop communication pipeline (PoC)
│   ├── src/
│   │   ├── receiver.py       # UART receiver
│   │   ├── processor.py      # rawData processing
│   │   └── storage.py        # PostgreSQL storage
│   ├── requirements.txt
│   ├── Dockerfile
│   └── docker-compose.yml
├── ai_training/              # Laptop AI training project (post-PoC)
│   ├── src/
│   │   ├── models/
│   │   ├── datasets/
│   │   └── training.py
│   ├── requirements.txt
│   ├── Dockerfile
│   └── docker-compose.yml
├── tests/                    # Test scripts
│   ├── edge_tests/
│   ├── receiver_tests/
│   ├── laptop_tests/
│   └── ai_tests/
└── Documentation/
    └── Mistral/
        ├── README.md          # This file
        └── PoC/
            └── prd.md         # Product Requirements Document
```

---

## PoC Timeline (1 Week)

| Day | Focus Areas | Key Deliverables |
|-----|-------------|------------------|
| 1 | Hardware setup, Docker environment | RFM96W modules connected, Docker + PostgreSQL running |
| 2 | Hardware verification, Dev environments | All hardware connections verified, ESP32S3 IDEs ready |
| 3 | Edge firmware (LoRa TX, JSON) | Edge can send test messages via LoRa |
| 4 | Receiver firmware (LoRa RX, UART) | Receiver can receive and forward messages |
| 5 | Laptop software (UART, JSON, DB) | Laptop can receive, parse, and store messages |
| 6 | Integration testing | Full pipeline tested end-to-end |
| 7 | Buffer / Final adjustments | All PoC success metrics met |

---

## Testing Checklist

### Hardware Verification
- [ ] RFM96W module responds on edge ESP32S3
- [ ] RFM96W module responds on receiver ESP32S3
- [ ] UART connection from receiver to laptop established
- [ ] LoRa communication range test (close proximity)

### Firmware Verification
- [ ] Edge: LoRa transmission successful
- [ ] Edge: JSON serialization works for both message types
- [ ] Edge: Timestamp is generated and included
- [ ] Edge: Retry mechanism functions
- [ ] Receiver: LoRa reception successful
- [ ] Receiver: UART forwarding to laptop works

### Laptop Verification
- [ ] UART receiver captures incoming data
- [ ] JSON parsing validates message structure
- [ ] rawData processing pipeline executes
- [ ] PostgreSQL storage works for both message types
- [ ] Error logging captures malformed data

### End-to-End Test
- [ ] Edge sends results package → Receiver forwards → Laptop stores in DB
- [ ] Edge sends rawData package → Receiver forwards → Laptop processes and stores in DB
- [ ] All timestamps preserved from edge to database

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
   | Laptop Receiver | `laptop/tests/test_receiver.py` | ✅ Created |
   | Laptop Processor | `laptop/tests/test_processor.py` | ✅ Created |
   | Laptop Storage | `laptop/tests/test_storage.py` | ✅ Created |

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
