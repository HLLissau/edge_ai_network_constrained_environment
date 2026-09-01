# Edge Device Firmware

Firmware for the Seeed Studio XIAO ESP32S3 Sense with an RFM96W 433 MHz LoRa module.

The device captures camera frames, runs face detection and identification with TensorFlow Lite Micro, serializes the result as JSON, and transmits it over LoRa.

## Runtime

`main/edge_main.c` is the only application entry point. It starts:

- An inference task that captures frames, runs both models, creates JSON, and transmits results.
- A statistics task that reports inference and LoRa activity.

The main components are:

- `components/ai_inference`: camera, preprocessing, models, and inference wrapper.
- `components/message`: JSON serialization and validation.
- `components/lora`: direct RFM96W register driver.
- `components/config`: board pins and application settings.

## Message Format

Detected face:

```json
{"timestamp":"2026-08-27T12:00:00Z","result":{"Name":"Soren","accuracy":0.98}}
```

No detected face:

```json
{"timestamp":"2026-08-27T12:00:00Z","result":{"Name":"No-face","accuracy":0.57}}
```

The timestamp is formatted as UTC. The device clock must be synchronized externally; without an RTC or time synchronization, timestamps will start near 1970.

## Hardware

| Signal | GPIO |
| --- | ---: |
| LoRa CS | 4 |
| LoRa RST | 3 |
| LoRa IRQ | 1 |
| LoRa SCK | 7 |
| LoRa MISO | 6 |
| LoRa MOSI | 5 |
| Status LED | 2 |

LoRa settings must match the receiver:

- Frequency: 433.0 MHz
- Bandwidth: 125 kHz
- Spreading factor: 12
- Coding rate: 4/5
- Sync word: `0x12`
- TX power: 20 dBm
- Preamble: 8 symbols

## Docker Workflow

Docker provides the pinned ESP-IDF `v6.1-rc1` toolchain. The source tree is mounted into the container and build output is stored in a Docker-managed volume.

Requirements: Docker Desktop or Docker Engine with Compose v2.

Build:

```powershell
.\docker.ps1 build
```

Flash and monitor from Linux, macOS, or WSL2:

```bash
IDF_DEVICE=/dev/ttyACM0 docker compose --profile hardware run --rm flash
IDF_DEVICE=/dev/ttyACM0 docker compose --profile hardware run --rm monitor
```

On Windows, Docker Desktop cannot directly use a `COM` port inside a Linux container. Attach the board to WSL2 with `usbipd-win`, open a WSL2 terminal, and run the commands above using the resulting `/dev/ttyACM0` or `/dev/ttyUSB0` path. Running `docker.ps1 flash -Device /dev/ttyACM0` from native PowerShell will not work because that device path does not exist on the Windows host.

## Host Build

The local ESP-IDF workflow remains available when ESP-IDF `v6.1-rc1` is installed and activated:

```bash
idf.py build
idf.py --port COM3 flash
idf.py --port COM3 monitor
```

## Configuration

Board and application settings are in [components/config/include/config.h](components/config/include/config.h). ESP-IDF hardware settings are in `sdkconfig` and `sdkconfig.defaults`.
