# Receiver Firmware - ESP-IDF

**ESP32S3 Receiver Device Firmware for LoRa-to-UART Forwarding**

## Overview

This firmware runs on the **ESP32S3 receiver device** using **ESP-IDF** (Espressif IoT Development Framework). It receives inference results and fragmented RAW/JPEG image benchmark variants from the edge device via LoRa (RFM96W 433 MHz), then forwards complete images and JSON measurements over USB to the laptop for processing and storage in PostgreSQL.

**✅ Status: Built, flashed, and transmitting test messages**
- Hardware: ESP32S3 receiver connected on COM6
- UART: 115200 baud, forwarding test messages every 2 seconds
- Mode: PoC (test message generator active)
- **Full pipeline verification**: ✅ Receiver → UART → Laptop → PostgreSQL working
  - ✅ Laptop receiver filters ESP32 logs and processes JSON
  - ✅ Both message types stored in PostgreSQL with edge timestamps
  - ✅ 7+ messages verified in database

## Project Structure

```
firmware/receiver/
├── CMakeLists.txt              # Root CMake configuration
├── sdkconfig.defaults          # Default Kconfig configuration (ALL config here!)
├── main/
│   ├── CMakeLists.txt          # Main component CMake
│   └── receiver_main.c        # Main application entry (app_main)
├── components/
│   ├── config/                 # Configuration headers (derived from sdkconfig)
│   │   └── include/config.h    # Type definitions, error codes, config mappings
│   ├── uart/                   # UART abstraction layer
│   │   ├── uart_handler.c      # UART driver implementation
│   │   └── include/uart_handler.h
│   ├── lora/                   # LoRa abstraction layer
│   │   ├── lora_handler.c      # LoRa handler (supports PoC and Production)
│   │   └── include/lora_handler.h
│   ├── message/                # Message processing
│   │   ├── message.c           # Message generation/validation/parsing
│   │   └── include/message.h   # Message definitions and types
│   ├── statistics/             # Centralized statistics tracking
│   │   ├── statistics.c        # Statistics implementation
│   │   └── include/statistics.h
│   └── cjson/                  # cJSON library (local copy)
│       ├── cJSON.c
│       └── include/cJSON.h
```

## Features

- **ESP-IDF Native**: Uses ESP-IDF APIs (UART driver, FreeRTOS, esp_log)
- **FreeRTOS Multitasking**: Separate tasks for receiver, forwarder, and statistics
- **Modular Architecture**: Clean separation of concerns with proper component structure
- **Test Mode**: Generates test messages when `CONFIG_TEST_MODE=y` for pipeline validation
- **Centralized Statistics**: Thread-safe statistics tracking with mutex protection
- **LED Feedback**: Visual status indication (GPIO 2)
- **Binary UART Records**: Result records remain binary; complete image records carry a JSON measurements trailer
- **Message Queue**: Decouples receiver and forwarder tasks for better modularity

## Architecture Improvements

### Configuration System
- **Single Source of Truth**: All configuration values are now in `sdkconfig.defaults`
- **No Hardcoded Values**: `config.h` only contains macros that map to `CONFIG_*` values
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
Inference results use the binary `LR` record and are forwarded immediately. Complete image records use `LU` and include JSON measurements after their image bytes; the record format is documented in [the laptop UART protocol](../../laptop/AGENTS.md).

### Image Benchmark

The laptop initiates each single-capture experiment through the binary data USB CDC interface. The receiver relays START over LoRa with bounded retries and forwards ACCEPTED, COMPLETE, FAILED, BUSY, or UNREACHABLE status records to the laptop. The edge remains idle until START and returns to idle after the run. See [laptop experiment control](../../laptop/AGENTS.md#laptop-triggered-experiments).

Image data uses acknowledged LoRa fragments. A metadata packet follows the final fragment and identifies the image size, image type, quality and sender-side elapsed time. The receiver measures the time between arrival of the first and last image fragments, then emits the image body followed by a JSON metadata object over USB. See [the laptop UART protocol](../../laptop/AGENTS.md) for the binary record layout.

New metadata also carries data-fragment retry attempts, data ACK timeouts, and
the sender's configured ACK timeout. USB JSON includes `data_retries`,
`data_ack_timeouts`, `ack_timeout_ms`, and `expected_retry_delay_ms`
(`data_ack_timeouts * ack_timeout_ms`). PostgreSQL stores all four as dedicated
nullable columns in `raw_images`, as well as preserving them in
`processed_data.transmission_metadata`. The nominal timeout contribution explains
retry-related outliers; it is not the measured total retry penalty and does not
include retransmission airtime or duty-cycle waits. Metadata/control retries are
excluded. See [the edge measurement definitions](../edge/README.md) for details.

The JSON size limit is now 512 bytes. Old 10-byte LoRa metadata is still accepted
without retry fields; old database rows remain NULL for these fields. New images
with no retries explicitly store zero counts and zero expected delay. The laptop
adds missing columns automatically when connecting to PostgreSQL; no historical
retry counts are inferred from transfer times.

Payload CRC is enabled and required on received packets. CRC errors are dropped
before reassembly, leaving the sender to retry. Invalid fragment headers and
out-of-sequence fragments no longer destroy an otherwise valid partial image.
See [packet integrity and recovery](../edge/README.md#packet-integrity-and-retry-recovery)
for the diagnostic evidence and the profile change.

Current experiment images are 224x224, matching the main-branch ImageWoof input resolution. RAW RGB565 is 100352 bytes; the maximum accepted image body is 200704 bytes. Compression ratios use this 100352-byte RAW baseline. Update both firmware endpoints and the laptop together when changing resolution.

The prepared Danish SRD comparison profile uses SF12, 500 kHz bandwidth, coding rate 4/5, and an eight-symbol preamble at 433.92 MHz on both endpoints. PA_BOOST output is configured to 2 dBm, with conservative 9% duty pacing independently applied to both data and ACK transmitters. Confirm the antenna identification and power budget on both endpoints before over-air tests. See [the edge SRD profile](../edge/README.md#danish-srd-profile-hardware-verification-required) for current Danish sources, the provisional FTT-433-11 antenna budget, restart precautions, and timing details, and [SF7 setup](../edge/README.md#sf7-baseline-setup) for deployment and the laptop command. RFM96W supports SF6 through SF12, not SF13; this driver's supported explicit-header profiles are SF7-SF12. A new SF7 baseline must use the same corrected frequency, power and duty pacing; the old unrestricted run is not directly comparable.

Image and experiment-status ACKs share a three-RTOS-tick turnaround guard (30 ms at the current 100 Hz tick rate). The edge radio polls transmit completion every two ticks; replying immediately can put the ACK on air before the edge switches from transmit to receive. This guard is included in sender elapsed time and inter-fragment receiver timing.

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
- **RFM96W 433 MHz Module** (for final implementation, optional for PoC)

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

### 4. Set Target Chip

```bash
idf.py set-target esp32s3
```

## Configuration

**All configuration is now done through Kconfig (`sdkconfig.defaults` or `menuconfig`).**
The `config.h` file only contains derived macros and type definitions.

### Via menuconfig

Run the configuration menu:
```bash
idf.py menuconfig
```

### Via sdkconfig.defaults

Edit `sdkconfig.defaults` to change default configuration. All values are pulled from here:

```ini
# ==========================================================================
# UART Configuration
# ==========================================================================
CONFIG_UART_PORT=UART_NUM_0
CONFIG_UART_TXD_PIN=43
CONFIG_UART_RXD_PIN=44
CONFIG_UART_BAUD_RATE=115200

# ==========================================================================
# LoRa / SPI Configuration
# ==========================================================================
CONFIG_LORA_SPI_HOST=SPI2_HOST
CONFIG_LORA_SPI_CLOCK_SPEED=SPI_MASTER_FREQ_10M
CONFIG_LORA_CS_PIN=8
CONFIG_LORA_SCK_PIN=11
CONFIG_LORA_MISO_PIN=12
CONFIG_LORA_MOSI_PIN=13
CONFIG_LORA_RST_PIN=9
CONFIG_LORA_IRQ_PIN=10

CONFIG_LORA_FREQUENCY=433.0
CONFIG_LORA_SPREADING_FACTOR=12
CONFIG_LORA_BANDWIDTH=125.0
CONFIG_LORA_CODING_RATE=5
CONFIG_LORA_TX_POWER=20
CONFIG_LORA_SYNC_WORD=0x12
CONFIG_LORA_PREAMBLE_LENGTH=8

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
# Statistics Configuration
# ==========================================================================
CONFIG_STATISTICS_ENABLED=y
CONFIG_STATISTICS_INTERVAL_SEC=10

# ==========================================================================
# Debug Configuration
# ==========================================================================
CONFIG_DEBUG_ENABLED=y
CONFIG_DEBUG_LEVEL=3

# ==========================================================================
# LED Configuration
# ==========================================================================
CONFIG_LED_FEEDBACK_ENABLED=y
CONFIG_LED_PIN=2
```

### Pin Assignments

| Component | Pin | CONFIG_* Value |
|-----------|-----|----------------|
| UART TXD | 43 | CONFIG_UART_TXD_PIN |
| UART RXD | 44 | CONFIG_UART_RXD_PIN |
| LoRa CS | 8 | CONFIG_LORA_CS_PIN |
| LoRa RST | 9 | CONFIG_LORA_RST_PIN |
| LoRa IRQ | 10 | CONFIG_LORA_IRQ_PIN |
| LoRa SCK | 11 | CONFIG_LORA_SCK_PIN |
| LoRa MISO | 12 | CONFIG_LORA_MISO_PIN |
| LoRa MOSI | 13 | CONFIG_LORA_MOSI_PIN |
| LED | 2 | CONFIG_LED_PIN |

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

## PoC Testing (Test Mode)

### What Happens in Test Mode

When `TEST_MODE=y` (default):

1. The receiver **generates test messages** instead of listening for LoRa
2. Alternates between `results` and `rawData` message types
3. Sends messages continuously via UART to laptop
4. Allows validation of **Receiver → Laptop → PostgreSQL** pipeline

### Expected Output

```
I (1234) MAIN: ========================================
I (1234) MAIN: RECEIVER FIRMWARE - DTU EMBEDDED AI
I (1234) MAIN: ESP-IDF Version: v5.0.0
I (1234) MAIN: ========================================
I (1234) MAIN: 
I (1234) MAIN: Chip: esp32s3, Cores: 2, Revision: 0
I (1234) MAIN: Mode: TEST (PoC)
I (1234) MAIN: 
I (1245) MAIN: All subsystems initialized
I (1245) MAIN: Waiting for messages...
I (1245) MAIN: 
I (1250) MAIN: Receiver task started
I (1250) MAIN: Statistics task started
I (1255) LoRa: LoRa handler in PoC mode - test message generator active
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

To switch from PoC test mode to real LoRa reception:

### 1. Disable Test Mode

In `sdkconfig.defaults`:
```ini
CONFIG_TEST_MODE=n
```

Or via menuconfig: `Receiver Configuration` → `Test Mode` = OFF

### 2. Implement Real LoRa Receiver

Replace `lora_handler.c` with RadioLib implementation:

```c
#include "RadioLib.h"

RFM96W lora = new Module(LORA_CS_PIN, LORA_IRQ_PIN, LORA_RST_PIN);

bool lora_init(lora_handler_t* handler) {
    // Initialize SPI
    spi_bus_config_t buscfg = {
        .miso_io_num = LORA_MISO_PIN,
        .mosi_io_num = LORA_MOSI_PIN,
        .sclk_io_num = LORA_SCK_PIN,
        .quadwp_io_num = -1,
        .quadhd_io_num = -1,
        .max_transfer_sz = 32,
    };
    
    spi_device_interface_config_t devcfg = {
        .clock_speed_hz = 10 * 1000 * 1000, // 10 MHz
        .mode = 0,
        .spics_io_num = LORA_CS_PIN,
        .queue_size = 1,
    };
    
    spi_device_handle_t spi;
    spi_bus_initialize(LORA_SPI_HOST, &buscfg, SPI_DMA_CH_AUTO);
    spi_bus_add_device(LORA_SPI_HOST, &devcfg, &spi);
    
    // Initialize RFM96W
    int16_t state = lora.begin(LORA_FREQUENCY, 
                               LORA_BANDWIDTH, 
                               LORA_SPREADING_FACTOR,
                               LORA_CODING_RATE,
                               LORA_SYNC_WORD,
                               LORA_TX_POWER,
                               0);
    
    if (state != RADIOLIB_ERR_NONE) {
        ESP_LOGE(TAG_LORA, "Failed to initialize LoRa: %d", state);
        return false;
    }
    
    lora.startReceive();
    handler->initialized = true;
    return true;
}

int lora_receive(lora_handler_t* handler, char* buffer, size_t buffer_size) {
    String str;
    int16_t state = lora.readData(str);
    
    if (state == RADIOLIB_ERR_NONE) {
        size_t len = str.length();
        if (len >= buffer_size) len = buffer_size - 1;
        memcpy(buffer, str.c_str(), len);
        buffer[len] = '\0';
        lora.startReceive();
        return len;
    }
    
    return 0;
}
```

### 3. Add RadioLib to Project

Add to `CMakeLists.txt`:
```cmake
# Add RadioLib component (if using)
set(EXTRA_COMPONENT_DIRS ${EXTRA_COMPONENT_DIRS} $ENV{IDF_PATH}/examples/common_components/radio)
```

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
- **RadioLib** - For LoRa (add when implementing real LoRa)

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
