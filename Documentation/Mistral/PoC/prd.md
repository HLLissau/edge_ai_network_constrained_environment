# PRD - Embedded AI Edge Device with LoRa Communication Pipeline

---

## 1. Introduction/Overview
This system enables an embedded AI edge device (ESP32S3 Sense) to communicate with a receiver over LoRa (RFM96W 433 MHz), transmitting either "results" data packages (inference outputs with confidence scores) or "rawData" packages (sensor data for cloud processing). The receiver forwards messages via UART-over-USB to a laptop acting as cloud compute, which processes and stores data in PostgreSQL. This serves as a foundation for a master's thesis in embedded AI for network-constrained devices, with a PoC due in under 1 week and full project completion in 3 months.

---

## 2. Goals
1. Establish a reliable LoRa communication pipeline between edge device and receiver
2. Implement UART-over-USB forwarding from receiver to laptop
3. Create a cross-platform (Linux/Windows) development environment using Docker
4. Store received JSON messages (both results and rawData) in PostgreSQL with a strict schema and edge-generated timestamps
5. Process rawData packages through a pipeline before storage
6. Implement message retry mechanism for failed transmissions
7. Maintain high code quality and maintainability standards for academic work

---
## 3. User Stories
1. As a researcher, I want to send test packages from the edge device so that I can verify LoRa communication works
2. As a researcher, I want the receiver to forward messages to the laptop so that I can verify the full communication chain
3. As a researcher, I want messages with edge-generated timestamps to be stored in PostgreSQL so that I can analyze when data was originally created
4. As a researcher, I want rawData packages to be processed before storage so that I can run cloud-based inference on sensor data
5. As a researcher, I want failed transmissions to be retried so that I don't lose data
6. As a researcher, I want malformed data to be logged with error information so that I can debug issues
7. As a researcher, I want the development environment to work on both Linux and Windows so that I can develop across different machines

---
## 4. Functional Requirements

### Edge Device (ESP32S3 Sense)
1. The edge device must generate a timestamp for each package at creation time
2. The edge device must send JSON-formatted "results" packages via LoRa with structure: `{ timestamp, result: { Name, accuracy } }`
3. The edge device must send JSON-formatted "rawData" packages via LoRa with structure: `{ timestamp, bitstring, sizeOfBitstring }` where bitstring max size is 1024 bits
4. The edge device must use a boolean flag (later confidence-based) to determine which package type to send
5. The edge device must use RFM96W 433 MHz for LoRa communication with bandwidth-optimized settings
6. The edge device must implement retry logic for failed transmissions

### Receiver (ESP32S3)
7. The receiver must receive LoRa messages from the edge device
8. The receiver must forward received JSON messages (including edge timestamps) via UART-over-USB to the laptop
9. The receiver must use RFM96W 433 MHz for LoRa communication with bandwidth-optimized settings

### Laptop (Cloud Compute)
10. The laptop must receive JSON messages via UART-over-USB from the receiver
11. The laptop must parse and validate incoming JSON messages against the defined schemas
12. The laptop must process rawData packages through a processData pipeline
13. The laptop must store both results and processed rawData in PostgreSQL preserving edge-generated timestamps
14. The laptop must log malformed data with error information and original timestamp to the database
15. The laptop must maintain a Docker-based development environment

---
## 5. Non-Goals (Out of Scope)
1. AI model training or optimization
2. Real-time data processing guarantees
3. Encryption or security for LoRa communication
4. Performance benchmarking (transfer rate, latency, power usage) — to be researched post-PoC
5. Production deployment considerations
6. Advanced error recovery beyond basic package retry and logging

---
## 6. Design Considerations
1. **Edge/Receiver Hardware**: Seed Studio Xiao ESP32S3 Sense (edge) and ESP32S3 (receiver), both with RFM96W 433 MHz LoRa modules
2. **Laptop Software**: Python for message processing and PostgreSQL interaction
3. **Message Format**: JSON with strict schemas for both results and rawData packages, including edge-generated timestamps
4. **Data Constraints**: rawData bitstring limited to 1024 bits maximum for PoC
5. **Timestamp Source**: All timestamps generated on edge device at package creation time
6. **Communication Protocol**: LoRa (bandwidth-optimized) for edge-to-receiver, UART-over-USB for receiver-to-laptop
7. **Development Environment**: Docker + Docker Compose for cross-platform consistency
8. **Database**: PostgreSQL with strict schema definition including timestamp fields for all message types and error logs

---
## 7. Technical Considerations
1. **Edge/Receiver Firmware**: C programming using ESP-IDF or Arduino framework
2. **Timestamp Implementation**: Edge device must have working RTC or use system time for timestamp generation
3. **Laptop Dependencies**: pyserial for UART communication, psycopg2 for PostgreSQL, Docker for containerization
4. **LoRa Configuration**: RFM96W 433 MHz with bandwidth-optimized settings (specific SF/BW/CR to be determined during PoC)
5. **UART Configuration**: Appropriate baud rate and flow control for reliable receiver-to-laptop communication
6. **Docker Setup**: Containerized PostgreSQL with strict schema including timestamp fields, with serial port pass-through for UART access
7. **Error Handling**: Logging of malformed data with error context and preserved edge timestamp to PostgreSQL error_log table
8. **Retry Mechanism**: Basic retry logic on edge device for unacknowledged transmissions

---
## 8. Success Metrics
### PoC (Under 1 Week)
1. Edge device successfully generates timestamp and sends a test package via LoRa
2. Receiver successfully receives and forwards the package with timestamp to laptop
3. Laptop successfully stores the received data in PostgreSQL with edge-generated timestamp and correct schema
4. Retry mechanism successfully handles at least one failed transmission

### Full Project (3 Months)
1. 100% of valid sent packages received and stored correctly with edge-generated timestamps
2. rawData processing pipeline executes without errors (bitstring ≤ 1024 bits)
3. All edge-generated timestamps are preserved through the entire pipeline
4. Development environment works identically on Linux and Windows
5. All components can be built and run from the provided Docker configuration
6. All malformed data is logged with error information and edge timestamp to the database

---
## 9. Open Questions
1. What specific spreading factor (SF), bandwidth (BW), and coding rate (CR) should be used for LoRa in the PoC?
2. What baud rate should be used for UART-over-USB communication?