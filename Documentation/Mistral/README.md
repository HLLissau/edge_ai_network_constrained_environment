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
- [ ] Implement UART receiver using pyserial
- [ ] Implement JSON validation against defined schemas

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

## Getting Started for a Fresh Session

1. Read the PRD: `Documentation/Mistral/PoC/prd.md`
2. Review this README for current status and next steps
3. Check the `Documentation/Mistral/PoC/` directory for any additional documents
4. Begin with hardware setup, then proceed through the numbered development steps above
