# Edge Device Firmware - ESP-IDF

**ESP32S3 Sense Edge Device Firmware for AI Inference and LoRa Transmission**

## Overview

This firmware runs on the **Seed Studio Xiao ESP32S3 Sense** edge device. It performs AI inference (future implementation) on sensor data (camera, microphone) and transmits JSON messages via LoRa (RFM96W 433 MHz) to the receiver device.

## Project Structure

```
firmware/edge/
├── CMakeLists.txt              # Root CMake configuration
├── sdkconfig.defaults          # Default Kconfig configuration
├── main/
│   ├── CMakeLists.txt          # Main component CMake
│   └── edge_main.c            # Main application entry (app_main)
└── components/                 # Reusable components
    ├── config/                 # Configuration headers
    │   ├── CMakeLists.txt
    │   └── include/config.h
    ├── ai_inference/           # Camera, detection, and face identification
    ├── lora/                   # LoRa handler
    │   ├── CMakeLists.txt
    │   ├── include/lora_handler.h
    │   └── lora_handler.c
    └── message/                # Message generation/validation
        ├── CMakeLists.txt
        ├── include/message.h
        └── message.c
```

## Features

- **ESP-IDF Native**: Uses ESP-IDF APIs (FreeRTOS, esp_log, SPI)
- **FreeRTOS Multitasking**: Separate tasks for edge processing and statistics
- **Modular Architecture**: Clean separation of concerns
- **Statistics**: Tracks messages sent/failed, success rate
- **LED Feedback**: Visual status indication (GPIO 2)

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

- **Seed Studio Xiao ESP32S3 Sense**
- **USB Cable** - For UART-over-USB debugging
- **RFM96W 433 MHz Module** (for final implementation)
- **Camera Module** (for future AI inference)
- **Microphone Module** (for future AI inference)

## Setup & Installation

### 1. Install ESP-IDF

Follow the [official ESP-IDF installation guide](https://docs.espressif.com/projects/esp-idf/en/latest/esp32s3/get-started/index.html).

### 2. Clone Your Project

```bash
cd ~/esp
cd DTU/Masters/firmware/edge
```

### 3. Set Target Chip

```bash
idf.py set-target esp32s3
```

## Configuration

### Via menuconfig

Run the configuration menu:
```bash
idf.py menuconfig
```

### Pin Assignments (config.h)

| Component | Pin | ESP-IDF Define |
|-----------|-----|----------------|
| LoRa CS | 4 | LORA_CS_PIN |
| LoRa RST | 3 | LORA_RST_PIN |
| LoRa IRQ | 1 | LORA_IRQ_PIN |
| LoRa SCK | 7 | LORA_SCK_PIN |
| LoRa MISO | 6 | LORA_MISO_PIN |
| LoRa MOSI | 5 | LORA_MOSI_PIN |
| LED | 2 | LED_PIN |

### LoRa Settings (config.h)

| Parameter | Value |
|-----------|-------|
| Frequency | 434.0 MHz |
| Bandwidth | 125.0 kHz |
| Spreading Factor | 12 |
| Coding Rate | 8 |
| Sync Word | 0x12 |
| TX Power | 10 dBm (EU/DK 433 MHz SRD limit: 10 mW e.r.p., <=10% duty cycle) |
| Preamble Length | 8 |

## Build & Flash

### Build

```bash
idf.py build
```

### Flash to ESP32S3

```bash
# List available ports
idf.py --port COM3 monitor

# Flash (replace with your port)
idf.py --port COM3 flash
```

### Monitor Serial Output

```bash
idf.py --port COM3 monitor
```

Press `Ctrl+]` to exit monitor.

## PoC Testing (Test Mode)

### What Happens in Test Mode

When in PoC mode (default):

1. The edge device **generates test messages** instead of sensing real data
2. Alternates between `results` and `rawData` message types
3. Outputs messages via UART for debugging
4. Allows validation of **Edge Device** firmware

### Expected Output

```
I (1234) MAIN: ========================================
I (1234) MAIN: EDGE DEVICE FIRMWARE - DTU EMBEDDED AI
I (1234) MAIN: ESP-IDF Version: v5.0.0
I (1234) MAIN: ========================================
I (1234) MAIN: 
I (1234) MAIN: Chip: esp32s3, Cores: 2, Revision: 0
I (1234) MAIN: 
I (1245) MAIN: All subsystems initialized
I (1245) MAIN: Starting message transmission...
I (1250) MAIN: Edge device task started
I (1250) MAIN: Statistics task started
I (1255) MAIN: {"timestamp":"2026-08-21T12:34:56Z","result":{"Name":"EdgeInference_0","accuracy":0.85}}
I (2255) MAIN: {"timestamp":"2026-08-21T12:34:58Z","bitstring":"01010101010101010101","sizeOfBitstring":20}
```

### Verification Steps

1. **Flash firmware** to ESP32S3 Sense
2. **Monitor serial** with `idf.py --port COM3 monitor`
3. **Verify JSON output**: Test messages should appear in serial monitor
4. **Connect to receiver**: For full pipeline test, connect receiver ESP32S3 and verify messages are received

## Transition to Production

To switch from PoC test mode to real LoRa transmission:

### 1. Implement Real LoRa Transmission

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
    
    handler->initialized = true;
    return true;
}

int lora_transmit(lora_handler_t* handler, const char* message) {
    int16_t state = lora.transmit(message);
    
    if (state == RADIOLIB_ERR_NONE) {
        handler->messages_sent++;
        return strlen(message);
    }
    
    handler->send_errors++;
    return 0;
}
```

### 2. Add RadioLib to Project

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

Debug messages appear on UART0 (USB CDC) at 115200 baud. Use `idf.py monitor` to view.

### UART Image Upload

The edge no longer captures frames from the camera at runtime. Instead, it waits for
raw RGB565 image data over UART and runs inference when an upload arrives.

Use the console command:

```text
upload_image [byte_count]
```

The helper script `laptop/tools/upload_image_uart.py` can send a raw image file to the
device and trigger inference automatically.

### Common Issues

1. **UART not working**
   - Verify baud rate matches (115200)
   - Check COM port selection
   - Verify USB cable connection
   - On ESP32S3, USB CDC uses GPIO 43 (TX) and 44 (RX) by default

2. **Build errors**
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
- **RadioLib** - For LoRa (add when implementing real LoRa transmission)

## Memory Usage

| Component | Stack Size | Priority |
|-----------|------------|----------|
| edge_task | 8192 bytes | 5 |
| stats_task | 4096 bytes | 1 |

Total RAM usage: ~12KB + heap

## Future Enhancements

1. **AI Inference** - Implement actual AI model on ESP32S3
2. **Sensor Integration** - Camera and microphone data capture
3. **Real LoRa Transmission** - Replace PoC mode with actual RFM96W transmission
4. **Deep Sleep** - Power saving between transmissions
5. **Error Recovery** - Automatic retry on failed transmissions
6. **Message Queuing** - Buffer messages if LoRa busy

## License

This firmware is part of a DTU Masters Thesis project in Embedded AI for Network-Constrained Devices.
