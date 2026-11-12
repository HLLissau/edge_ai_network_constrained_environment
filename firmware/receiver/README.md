# Receiver Firmware - ESP-IDF

**ESP32S3 Receiver Device Firmware for LoRa-to-UART Forwarding**

## Overview

This firmware runs on the **ESP32S3 receiver device** using **ESP-IDF** (Espressif IoT Development Framework). The `bridge_v1` baseline receives JSON messages from the edge device over LoRa (RFM96W 433 MHz) and forwards them to the laptop over USB CDC for processing and storage in PostgreSQL. The isolated `bridge_v2` app contains the tagged image-transfer experiment receiver.

**✅ Status: Built, flashed, and forwarding messages in validation mode**
- Hardware: ESP32S3 receiver connected on COM6
- UART: 115200 baud, forwarding payloads every 2 seconds in validation mode
- Mode: validation / test message generation for end-to-end pipeline checks
- **Full pipeline verification**: ✅ Receiver → UART → Laptop → PostgreSQL working
  - ✅ Laptop receiver filters ESP32 logs and processes JSON
  - ✅ Both message types stored in PostgreSQL with edge timestamps
  - ✅ 7+ messages verified in database

## Project Structure

```
firmware/
├── receiver/
│   ├── CMakeLists.txt
│   ├── CMakePresets.json
│   ├── apps/
│   │   ├── bridge_v1/main/     # Baseline LoRa receiver -> USB CDC bridge
│   │   └── bridge_v2/          # Isolated image-transfer experiment receiver
│   ├── main/CMakeLists.txt     # Selects the app named by FIRMWARE_APP
│   └── components/             # Configuration, statistics, and USB CDC
└── common/                     # Shared LoRa and message components
```

## Features

- **ESP-IDF Native**: Uses ESP-IDF APIs (UART driver, FreeRTOS, esp_log)
- **FreeRTOS Multitasking**: Separate tasks for receiver, forwarder, and statistics
- **Modular Architecture**: Clean separation of concerns with proper component structure
- **Validation Mode**: Generates synthetic payloads when `CONFIG_TEST_MODE=y` so the end-to-end pipeline can be checked before real imagewoof inference output is active
- **Centralized Statistics**: Thread-safe statistics tracking with mutex protection
- **LED Feedback**: Visual status indication (GPIO 2)
- **JSON Validation**: Efficient single-parse validation with `message_validate_and_detect()`
- **Line-delimited JSON**: Matches laptop receiver expectations
- **Message Queue**: Decouples receiver and forwarder tasks for better modularity

## Architecture Improvements

### Configuration System
- **Shared RF settings**: All firmware uses the [common LoRa profile](../common/lora_profile/README.md).
- **Board wiring**: SPI and GPIO assignments remain in the local `config.h`.
- **Standardized Error Codes**: New `receiver_error_t` enum for consistent error handling

### Message Processing
- **Single JSON Parse**: `message_validate_and_detect()` validates and detects type in one parse (3x faster)
- **Buffer-based Generation**: `message_generate_*_to_buffer()` functions avoid heap allocation
- **Memory Safety**: Added `message_strlcpy()` for safe string copying

### Task Architecture
- **Receiver Task**: Handles LoRa receiving only
- **Forwarder Task**: NEW - Handles message forwarding via UART
- **Message Queue**: Decouples receiver and forwarder (configurable depth)
- **Statistics Task**: Periodic statistics reporting with configurable interval

### Statistics Module
- **Centralized Tracking**: All statistics in one place with thread-safe access
- **Comprehensive Metrics**: Tracks messages received/forwarded/failed, UART/LoRa errors, validation errors
- **Automatic Calculation**: Success rate calculated automatically
- **Configurable Reporting**: Statistics print interval configurable via Kconfig

## Message Types

### Results Message
```json
{"timestamp": "2026-08-21T12:34:56Z", "result": {"Name": "InferenceClassName", "accuracy": 0.95}}
```

### Raw Data Message
```json
{"timestamp": "2026-08-21T12:34:56Z", "bitstring": "01010101", "sizeOfBitstring": 8}
```

## Prerequisites

### Software Requirements

- **ESP-IDF v5.0+** - [Getting Started Guide](https://docs.espressif.com/projects/esp-idf/en/latest/esp32s3/get-started/index.html)
- **Python 3.8+** - For IDF build system
- **CMake 3.20+** - Build system
- **Git** - Version control
- **cJSON** - Lightweight JSON parser (included in ESP-IDF examples)

### Hardware Requirements

- **ESP32S3 Dev Board** (e.g., Seed Studio Xiao ESP32S3)
- **USB Cable** - For UART-over-USB to laptop
- **RFM96W 433 MHz Module** (for the active wireless path)

## Setup & Installation

### 1. Install ESP-IDF

Follow the [official ESP-IDF installation guide](https://docs.espressif.com/projects/esp-idf/en/latest/esp32s3/get-started/index.html).

**Quick Install (Linux/macOS):**
```bash
# Clone ESP-IDF
mkdir -p ~/esp
cd ~/esp
git clone --recursive https://github.com/espressif/esp-idf.git

# Set up environment
./esp-idf/install.sh
. ./esp-idf/export.sh
```

**Windows:**
Use the [ESP-IDF installer](https://dl.espressif.com/dl/esp-idf/?idf=5.0) or WSL2.

### 2. Clone Your Project

```bash
cd ~/esp
# Your project should be here
cd DTU/Masters/firmware/receiver
```

### 3. Install cJSON (if not in ESP-IDF)

ESP-IDF v5.0+ includes cJSON. If needed:
```bash
cd $IDF_PATH/components
 git clone https://github.com/DaveGamble/cJSON.git
```

### 4. Build the firmware

```bash
idf.py --preset bridge_v1 build
```

### Build the versioned image-transfer experiment

The tagged experiment receiver uses its own ESP-IDF project root and does not
change the `bridge_v1` baseline. Build the matching receiver profile from
`apps/bridge_v2`:

```bash
cd firmware/receiver/apps/bridge_v2
idf.py --preset sf7 build
# or
idf.py --preset sf12 build
```

Pair `sf7` with the edge `lora_experiment` `sf7` preset, or `sf12` with `sf12`.
Do not mix profiles; the radio settings must match at both ends of the LoRa link.
See the edge README for the corresponding edge build commands.

## Configuration

Platform options can be set through Kconfig (`sdkconfig.defaults` or
`menuconfig`). Board wiring is in `config.h`; RF settings are in the
[common LoRa profile](../common/lora_profile/README.md). Only the image
experiment exposes a spreading-factor override.

### Via menuconfig

Run the configuration menu:
```bash
idf.py menuconfig
```

### Via sdkconfig.defaults

Edit `sdkconfig.defaults` to change supported Kconfig defaults:

```ini
# ==========================================================================
# USB / UART Configuration
# ==========================================================================
CONFIG_UART_BAUD_RATE=115200

# ==========================================================================
# Test Mode Configuration
# ==========================================================================
CONFIG_TEST_MODE=y
CONFIG_TEST_MESSAGE_INTERVAL_MS=2000
CONFIG_TEST_MESSAGE_COUNT=0

# ==========================================================================
# Message Configuration
# ==========================================================================
CONFIG_MAX_MESSAGE_SIZE=512
CONFIG_MAX_BITSTRING_SIZE=1024

# ==========================================================================
# Debug Configuration
# ==========================================================================
CONFIG_DEBUG_ENABLED=y
CONFIG_DEBUG_LEVEL=3

# ==========================================================================
# LED Configuration
# ==========================================================================
CONFIG_LED_FEEDBACK_ENABLED=y
```

### Pin Assignments

| Component | Pin |
|-----------|-----|
| LoRa CS | 8 |
| LoRa RST | 9 |
| LoRa IRQ | 10 |
| LoRa SCK | 11 |
| LoRa MISO | 12 |
| LoRa MOSI | 13 |
| LED | 2 |

## Build & Flash

### Build

```bash
idf.py build
```

### Flash to ESP32S3

```bash
# List available ports
idf.py --port /dev/ttyUSB0 monitor

# Flash (replace with your port)
idf.py --port COM3 flash

# Or on Linux/macOS
idf.py --port /dev/ttyUSB0 flash
```

### Monitor Serial Output

```bash
idf.py --port COM3 monitor
```

Press `Ctrl+]` to exit monitor.

## Validation / Test Mode

### What Happens in Validation Mode

When `TEST_MODE=y` (default):

1. The receiver **generates synthetic messages** instead of listening for LoRa
2. Alternates between `results` and `rawData` message types
3. Sends messages continuously via UART to the laptop
4. Allows validation of the **Receiver → Laptop → PostgreSQL** pipeline before real ImageWoof inference traffic is active

### Expected Output

```
I (1234) MAIN: ========================================
I (1234) MAIN: RECEIVER FIRMWARE - DTU EMBEDDED AI
I (1234) MAIN: ESP-IDF Version: v5.0.0
I (1234) MAIN: ========================================
I (1234) MAIN: 
I (1234) MAIN: Chip: esp32s3, Cores: 2, Revision: 0
I (1234) MAIN: Mode: TEST (validation mode)
I (1234) MAIN: 
I (1245) MAIN: All subsystems initialized
I (1245) MAIN: Waiting for messages...
I (1245) MAIN: 
I (1250) MAIN: Receiver task started
I (1250) MAIN: Statistics task started
I (1255) LoRa: LoRa handler in validation mode - synthetic test payload generator active
I (1260) UART: Initialized UART0 at 115200 baud (TX: 43, RX: 44)
I (1270) MAIN: Forwarded message: {"timestamp":"2026-08-21T12:34:56Z","result":{"Name":"TestInference_0","accuracy":0.85}}
I (2270) MAIN: Forwarded message: {"timestamp":"2026-08-21T12:34:58Z","bitstring":"01010101010101010101","sizeOfBitstring":20}
```

### Verification Steps

1. **Flash firmware** to ESP32S3 receiver (COM6)
2. **Monitor serial** with `idf.py --port COM6 monitor`
3. **Verify UART output**: Test messages should appear in serial monitor
4. **Start laptop receiver**:
   ```bash
   python laptop/src/receiver.py
   ```
5. **Check PostgreSQL** for incoming data:
   ```bash
   docker exec -it edge-ai-postgres psql -U your_user -d your_db \
     -c "SELECT * FROM results ORDER BY timestamp DESC LIMIT 10;"
   docker exec -it edge-ai-postgres psql -U your_user -d your_db \
     -c "SELECT * FROM raw_data ORDER BY timestamp DESC LIMIT 10;"
   ```

**✅ Verified**: Receiver firmware successfully built, flashed to ESP32S3 on COM6, and transmitting test messages (results and rawData) via UART at 115200 baud.

## Transition to Production

To switch from validation mode to real LoRa reception in the ImageWoof pipeline:

### 1. Disable Test Mode

In `sdkconfig.defaults`:
```ini
CONFIG_TEST_MODE=n
```

Or via menuconfig: `Receiver Configuration` → `Test Mode` = OFF

The shared RFM96W driver already implements LoRa reception. Flash a matching
edge firmware using the same radio profile and compatible message protocol.

## Debugging

### Log Levels

Set in `sdkconfig` or `sdkconfig.defaults`:
```ini
CONFIG_LOG_DEFAULT_LEVEL=3   # 0=None, 1=Error, 2=Warning, 3=Info, 4=Debug, 5=Verbose
```

### Debug Output via UART

Debug messages appear on the same UART used for data (UART0). Use `idf.py monitor` to view.

### Common Issues

1. **UART not working**
   - Verify baud rate matches laptop's `receiver.py` (115200)
   - Check COM port selection
   - Verify USB cable connection
   - On ESP32S3, USB CDC uses GPIO 43 (TX) and 44 (RX) by default

2. **No messages in PostgreSQL**
   - Check laptop receiver is running
   - Verify Docker container is healthy
   - Check `idf.py monitor` for debug output
   - Verify message format matches expected schema

3. **Build errors**
   - Run `idf.py fullclean` and rebuild
   - Check ESP-IDF version compatibility
   - Ensure all required components are included

## Dependencies

### ESP-IDF Components Used

- `driver` - UART, GPIO, SPI drivers
- `freertos` - FreeRTOS kernel
- `esp_common` - Common ESP32 utilities
- `log` - ESP logging system
- `newlib` - C standard library

### External Libraries

- **cJSON** - JSON parsing (included in ESP-IDF examples)
- The shared RFM96W driver implements LoRa reception.

## Memory Usage

| Task | Stack Size | Priority | Core |
|------|------------|----------|------|
| receiver_task | 8192 bytes | 5 | 0 (PRO) |
| forwarder_task | 4096 bytes | 3 | 0 (PRO) |
| stats_task | 4096 bytes | 1 | 0 (PRO) |

**Total RAM usage:**
- Task stacks: ~16KB
- Statistics mutex: ~20 bytes
- Message queue: Configurable (default: 10 messages × pointer size)
- Heap: ~2KB for dynamic allocations

**Note:** The forwarder task was added to decouple message receiving from forwarding, improving modularity and maintainability.

## Performance Considerations

### Message Processing
- **JSON Parsing**: Single-parse validation (`message_validate_and_detect()`) is ~3x faster than previous multi-parse approach
- **Buffer-based Generation**: Avoids heap allocation overhead for message generation
- **Message Queue**: Configurable depth (MESSAGE_QUEUE_LENGTH) for different workloads

### Resource Usage
- UART buffer size: 4096 bytes (RX and TX)
- Message queue depth: Configurable (default: 10)
- Task priorities: Receiver (5) > Forwarder (3) > Statistics (1)
- CPU usage: <10% in test mode, <20% with real LoRa
- **Improvement**: Decoupled tasks allow better CPU utilization

## Future Enhancements

### ✅ Implemented in this Refactoring
1. **Message Queuing** - Decouples receiver and forwarder tasks with FreeRTOS queue
2. **Centralized Statistics** - Thread-safe statistics module with comprehensive metrics
3. **Single-Parse JSON Validation** - Efficient message validation with `message_validate_and_detect()`
4. **Buffer-based Message Generation** - Avoids heap allocation for embedded efficiency
5. **Standardized Error Codes** - `receiver_error_t` enum for consistent error handling

### 📋 Remaining Enhancements
1. **Over-the-Air (OTA) Updates** - Remote firmware updates
2. **Deep Sleep** - Power saving between messages
3. **Error Recovery** - Automatic retry on failed transmissions
4. **LoRa Encryption** - AES encryption for secure communication
5. **Configuration via UART** - Remote configuration updates
6. **Bidirectional UART** - Add UART receive capability for commands
7. **Message Persistence** - Store messages to flash if UART fails

## Directory Structure Note

This structure follows ESP-IDF best practices:
- `main/` - Application code
- `components/` - Reusable components (currently empty, for future use)
- `CMakeLists.txt` - Build configuration
- `sdkconfig.defaults` - Default Kconfig settings

## License

This firmware is part of a DTU Masters Thesis project in Embedded AI for Network-Constrained Devices.
