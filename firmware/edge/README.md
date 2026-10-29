# Edge Device Firmware - ESP-IDF

**ESP32S3 Sense Edge Device Firmware for AI Inference and LoRa Transmission**

## Overview

This firmware runs on the **Seed Studio Xiao ESP32S3 Sense** edge device. It captures a QVGA frame, center-crops and resizes it to 224x224, performs ImageWoof inference, and sends the inference result and image benchmark variants over LoRa (RFM96W 433 MHz) to the receiver.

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
    ├── camera/                 # Capture, 224x224 resize, and JPEG encoding
    ├── inference/              # ImageWoof classification (10 dog breeds)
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

## Image Benchmark Sequence

The edge waits for a START command relayed from the laptop over USB and LoRa. It captures once per command, sends all variants, reports COMPLETE or FAILED, and returns to idle without another automatic capture. Repeated delivery of the most recent START ID does not rerun the capture. See [experiment control and laptop commands](../../laptop/AGENTS.md#laptop-triggered-experiments).

Status replies and receiver ACKs allow three RTOS ticks for half-duplex radio turnaround (30 ms at 100 Hz). Both directions need this guard because the radio driver polls transmit completion every two ticks.

For each captured frame, the edge sends one uncompressed RGB565 image followed by JPEG encodings at quality `100` (no additional compression), `90`, `80`, `70`, `60`, `50`, `40`, `30`, `20`, `10`, `8`, `6`, `4`, and `2`. The variants are encoded from the same captured frame, and each transmission receives a unique image number.

Images are fragmented and acknowledged over LoRa. After the final image fragment is acknowledged, the edge sends image size, format, JPEG quality, and its elapsed transmission time as a metadata packet. The receiver measures its first-to-last fragment arrival duration and forwards the image followed by a JSON metadata object over USB to the laptop. The laptop stores the original image bytes and measurements in PostgreSQL.

Each new image also reports `data_retries` (additional data-fragment send attempts),
`data_ack_timeouts` (completed data transmissions for which no valid ACK arrived
before the deadline), and `ack_timeout_ms`. The receiver adds
`expected_retry_delay_ms = data_ack_timeouts * ack_timeout_ms` to the USB JSON.
This is a nominal ACK-timeout contribution, not a measured total retry penalty:
retransmission airtime, driver delays and duty-cycle waits can add time, while
successful attempts also have ACK turnaround time. A failed radio send can cause
a retry without an ACK timeout. Counts exclude metadata/control retries because
the image transfer timer ends at the final data ACK. Measured transfer times and
goodput must not be silently corrected by subtracting this estimate.

The version-2 metadata payload is extended from 10 to 18 bytes: the existing
size/format/quality/sender-time fields followed by big-endian data retries
(uint16), data ACK timeouts (uint16), and ACK timeout milliseconds (uint32).
Update both firmware endpoints and the laptop before new experiments. The new
receiver also accepts legacy 10-byte metadata and omits unknown retry fields;
the laptop warns and stores SQL NULL, not zero, for those measurements.

### ImageWoof Resolution and Input

The embedded model and class ordering match `origin/main` at `71182f07`. Its actual TFLite input is int8 `[1, 3, 224, 224]` (NCHW), with 10 output logits. This replaces the old 48x48 face detector / 96x96 face identification path. Input quantization uses the embedded tensor's scale and zero point, and output logits are converted to softmax probabilities before confidence is transmitted.

The camera driver still captures 320x240 RGB565 because it has no native 224x224 preset. The central 240x240 square (columns 40 through 279) is bilinearly resized to 224x224 RGB565. Inference and all 15 transmitted variants use that same resized frame; resizing is not repeated per quality. RAW is now **100352 bytes** (412 LoRa data fragments), 34.7% smaller than the former QVGA RAW image. JPEG quality 100 remains lossy, not equivalent to RAW.

The ImageWoof interpreter requires a 3 MiB PSRAM tensor arena. Its operator resolver includes every operator in the actual model, including transpose, dequantize, and quantize. Preprocessing writes directly into the interpreter input without separate RGB888 buffers. Flash both edge and receiver and update the laptop together: older 320x240 records are rejected by the current laptop parser, while previously stored database rows are retained.

Host regression tests for crop/resize, byte order, dimensions, and NCHW quantization can be run from the repository root with an available native GCC:

```powershell
gcc -std=c11 -Wall -Wextra -Werror -Ifirmware\edge\components\camera\include -Ifirmware\edge\components\inference\include -Ifirmware\common\message\include firmware\edge\components\camera\image_resize.c firmware\edge\components\inference\image_preprocess.c firmware\edge\components\inference\tests\test_image_pipeline.c -lm -o "$env:TEMP\test_image_pipeline.exe"
if ($LASTEXITCODE -eq 0) { & "$env:TEMP\test_image_pipeline.exe" }
```

With TensorFlow and NumPy already installed, also run `python firmware\edge\components\inference\tests\test_model_contract.py` from the repository root. These optional CPU tests inspect the actual embedded model's tensor layout, logits, and operator requirements, and invoke it with several inputs. They do not replace on-device testing of PSRAM allocation and TFLite Micro kernels.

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
| Frequency | 433.92 MHz |
| Bandwidth | 500.0 kHz |
| Spreading Factor | 12 |
| Coding Rate | 4/5 |
| Sync Word | 0x12 |
| TX Power | 2 dBm conducted, PA_BOOST |
| Preamble Length | 8 |
| Duty pacing | 9% per device, below the 10% regulatory ceiling |

### Danish SRD Profile: Hardware Verification Required

Denmark's [radio-interface order BEK 501 of 29 May 2026](https://www.retsinformation.dk/eli/lta/2026/501), general SRD entry 17, specifies 433.050-434.790 MHz, 10 mW ERP and a 10% duty-cycle limit. Entry 18 lists 1 mW ERP without a duty-cycle restriction. Neither entry lists a bandwidth cap. The [license-exemption order BEK 499](https://www.retsinformation.dk/eli/lta/2026/499) and applicable equipment standards also apply; firmware settings alone do not certify compliance.

At 433.92 MHz, the nominal 500 kHz occupied band is 433.67-434.17 MHz. Emissions outside this nominal band still require hardware verification. Normal PA_BOOST is explicitly programmed as `Pout = 2 + OutputPower`, using its lowest setting of 2 dBm. The former configured 20 dBm was not a verified radiated-power measurement, and the old register calculation did not correctly implement that setting.

ERP is approximately `conducted dBm + antenna gain dBi - cable loss dB - 2.15`. At nominal 2 dBm, net antenna gain must be no more than 10.15 dBi to meet 10 dBm ERP; power tolerance needs additional margin.

The proposed antenna is FTT-433-11: specified 429-436 MHz, 2.5 dBi gain,
50 ohms, SMA, vertical polarisation. If fitted to both endpoints, nominal
2 dBm output with zero assumed cable loss gives approximately 2.35 dBm ERP
(1.72 mW), 7.65 dB below the selected ceiling. The antenna identification is
provisional and actual output/emissions have not been measured. Confirm both
antennas and allow for output/gain tolerances before an over-air run, or use an
appropriately shielded/conducted setup. The receiver also transmits ACKs.

### SF7 Baseline Setup

Both configuration headers currently select **SF12** for the follow-up comparison.
The completed SF7 baseline below used the same remaining radio settings.
For either profile, use the settings in the
table above. Build and flash **both** endpoints before collecting retry-aware
measurements; changing source configuration does not update a connected board.
Neither board starts an experiment automatically after flashing. With the
receiver's application data interface on COM8, start from the laptop directory:

```powershell
.\start-windows.ps1 -SerialPort COM8 -SkipDocker -StartExperiment -LogFile sf7-experiment.log
```

Use `-SkipDocker` only when PostgreSQL is already running; verify the current
data COM port rather than assuming it remains COM8. Successful completion
requires all 15 variants stored and a COMPLETE status. Inspect the dedicated
retry columns and unadjusted sender/receiver timings before comparing results.
When switching between SF7 and SF12, change the spreading factor on both endpoints,
rebuild and reflash; leave the remaining radio settings unchanged.

### Packet Integrity and Retry Recovery

Diagnostic experiment 12144 reproduced failed images: the receiver read RAW
fragment 71/412 as 71/41372, and JPEG 70 fragment 11/17 as 11/40977. The
previous receiver discarded the partial image on a mismatching fragment, so
correct retransmissions could not recover it. The console capture demonstrates
corrupted protocol bytes, but does not establish whether corruption originated
over RF or in SPI/readout.

Payload CRC is now enabled on both radios and checked before packet delivery.
Packets with a CRC error or without a payload CRC are discarded without ACK;
the sender then uses its existing timeout/retry logic. The receiver validates
fragment counts and lengths before allocating/replacing a transfer and retains
partial image data after an invalid or out-of-sequence fragment.
The airtime formula includes the 16 CRC bits so duty pacing still accounts for
the full packet. Both endpoints must be reflashed together. This CRC-enabled
profile differs from the earlier failed CRC-disabled runs and needs a new
baseline.

The corrected profile completed experiment **60834** on 23 October 2026,
14:01:43.501-14:17:26.586 local time. All 15 variants were saved to PostgreSQL
(`raw_images` IDs 44-58), totalling 168895 image bytes. START-to-COMPLETE time
was 943.085 seconds, giving whole-run image goodput of 179.09 B/s.
Four data retries recovered successfully: two for RAW, one for JPEG 100, and
one for JPEG 90. Receiver logs also recorded CRC-invalid packets being dropped.
This verifies successful recovery in this run, not the origin of the earlier
packet corruption or a statistical reliability guarantee.
The [LaTeX table](../../laptop/results/sf7-crc-results.tex) and
[CSV measurements](../../laptop/results/sf7-crc-results.csv) contain the per-image
timings, goodput, retry counts, nominal timeout contributions and radio settings.

The shared driver accounts for every transmission, including START, statuses, ACKs, results, data, metadata and retries, independently on each device. After each TX it keeps the radio receiving and waits at least `charged airtime * 91/9` before the next TX. Charged airtime is the larger of calculated packet airtime and measured TX elapsed time; timeouts are charged too. This conservative 9% schedule leaves margin below 10% over a one-hour window. The scheduler is RAM-only: do not bypass cooldown by rebooting or reinitializing; after an interrupted run allow one hour without transmission before another test.

Both profiles use explicit headers, payload CRC enabled, CR4/5 and eight preamble symbols. Low-data-rate optimization is enabled only when symbol duration is at least 16 ms (off at SF7/BW500 and SF12/BW500). The hardware driver rejects SF13 and unsupported profile settings instead of silently programming them. ACK timeout is 5 seconds; START response timeout is 10 seconds. Laptop experiment timeout defaults to 12 hours to allow SF12 duty pacing. The compliant SF7 baseline must be remeasured with the same power, frequency, pacing and other parameters before comparison; old measurements are not directly comparable.

Native airtime/power/scheduler regression tests, from the repository root:

```powershell
gcc -std=c11 -Wall -Wextra -Werror -Ifirmware\common\lora\include firmware\common\lora\lora_airtime.c firmware\common\lora\tests\test_lora_airtime.c -o "$env:TEMP\test_lora_airtime.exe"
if ($LASTEXITCODE -eq 0) { & "$env:TEMP\test_lora_airtime.exe" }
```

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
