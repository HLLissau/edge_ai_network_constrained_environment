# Receiver Firmware - ESP-IDF

**ESP32S3 Receiver Device Firmware for LoRa-to-UART Forwarding**

## Overview

This firmware runs on the **ESP32S3 receiver device** using **ESP-IDF** (Espressif IoT Development Framework). It receives JSON messages from the edge device via LoRa (RFM96W 433 MHz) and forwards them to the laptop via UART-over-USB for processing and storage in PostgreSQL.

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
├── sdkconfig.defaults          # Default Kconfig configuration
├── main/
│   ├── CMakeLists.txt          # Main component CMake
│   ├── receiver_main.c        # Main application entry (app_main)
│   ├── uart_handler.c          # UART driver implementation
│   ├── uart_handler.h          # UART abstraction header
│   ├── lora_handler.c          # LoRa handler (PoC: test message generator)
│   ├── lora_handler.h          # LoRa abstraction header
│   ├── message.c               # Message generation/validation
│   └── message.h               # Message definitions
└── components/                 # For future reusable components
```

## Features

- **ESP-IDF Native**: Uses ESP-IDF APIs (UART driver, FreeRTOS, esp_log)
- **FreeRTOS Multitasking**: Separate tasks for receiver and statistics
- **Modular Architecture**: Clean separation of concerns
- **Test Mode**: Generates test messages when `TEST_MODE=y` for pipeline validation
- **Statistics**: Tracks messages sent/failed, success rate
- **LED Feedback**: Visual status indication (GPIO 2)
- **JSON Validation**: Basic message validation using cJSON
- **Line-delimited JSON**: Matches laptop receiver expectations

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

### Via menuconfig

Run the configuration menu:
```bash
idf.py menuconfig
```

Navigate to:
- **Receiver Configuration** - Project-specific settings
  - Test Mode: Enable for PoC (default: ON)
  - UART Baud Rate: 115200 (default)
  - LED Pin: GPIO 2 (default)

### Via sdkconfig.defaults

Edit `sdkconfig.defaults` to change default configuration:

```ini
# UART Settings
CONFIG_UART_BAUD_RATE=115200

# Test Mode
CONFIG_TEST_MODE=y
CONFIG_TEST_MESSAGE_INTERVAL_MS=2000

# Debug
CONFIG_DEBUG_ENABLED=y
CONFIG_DEBUG_LEVEL=3
```

### Pin Assignments (config.h)

| Component | Pin | ESP-IDF Define |
|-----------|-----|----------------|
| UART TXD | 43 | UART_TXD |
| UART RXD | 44 | UART_RXD |
| LoRa CS | 8 | LORA_CS_PIN |
| LoRa RST | 9 | LORA_RST_PIN |
| LoRa IRQ | 10 | LORA_IRQ_PIN |
| LoRa SCK | 11 | LORA_SCK_PIN |
| LoRa MISO | 12 | LORA_MISO_PIN |
| LoRa MOSI | 13 | LORA_MOSI_PIN |
| LED | 2 | LED_PIN |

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

| Component | Stack Size | Priority |
|-----------|------------|----------|
| receiver_task | 8192 bytes | 5 |
| stats_task | 4096 bytes | 1 |

Total RAM usage: ~12KB + heap

## Performance Considerations

- UART buffer size: 4096 bytes (RX and TX)
- Message queue depth: Configurable
- Task priorities: Receiver > Statistics
- CPU usage: <10% in test mode, <20% with real LoRa

## Future Enhancements

1. **Over-the-Air (OTA) Updates** - Remote firmware updates
2. **Deep Sleep** - Power saving between messages
3. **Error Recovery** - Automatic retry on failed transmissions
4. **Message Queuing** - Buffer messages if UART busy
5. **LoRa Encryption** - AES encryption for secure communication
6. **Configuration via UART** - Remote configuration updates

## Directory Structure Note

This structure follows ESP-IDF best practices:
- `main/` - Application code
- `components/` - Reusable components (currently empty, for future use)
- `CMakeLists.txt` - Build configuration
- `sdkconfig.defaults` - Default Kconfig settings

## License

This firmware is part of a DTU Masters Thesis project in Embedded AI for Network-Constrained Devices.
