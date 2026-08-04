# nRF Connect SDK Development Environment

Docker-based development environment for Nordic Thingy:53 firmware with embedded AI inference.

## Prerequisites

### Hardware
- Nordic Thingy:53 development kit
- USB cable for programming

### Software (Host Machine)
- **Docker** installed and running
- **nRF Command Line Tools** (for flashing, installed natively on host)
  - Download from: https://www.nordicsemi.com/Products/Development-tools/nRF-Command-Line-Tools

## Quick Start

### 1. Build the Docker image
```bash
docker-compose build
```

### 2. Start development container
```bash
docker-compose run --rm nrf-develop
```

This drops you into a shell with the full nRF Connect SDK v2.5.2 environment.

## Project Structure

```
firmware/
├── app/               # Your application source code
│   └── src/
│       └── main.c
├── CMakeLists.txt     # Your project configuration
├── prj.conf          # Zephyr project configuration
└── west.yml           # West manifest (optional)
```

## Creating a New Project

### Using West (recommended)
```bash
# Inside the container:
west init -m https://github.com/nrfconnect/sdk-nrf my-project
cd my-project
west update
west zephyr-export
```

### Manual setup
1. Create `app/` directory
2. Add `CMakeLists.txt`
3. Configure in `prj.conf`

## Building for Thingy:53

```bash
# From your project directory inside container:
west build -b thingy53_nrf5340_cpuapp
```

## Flashing (Host Machine - Native)

Flashing must be done natively on your host machine because it requires direct USB access.

### Linux:
```bash
# List connected devices
nrfjprog --list

# Flash compiled firmware
west flash -b thingy53_nrf5340_cpuapp
# OR
nrfjprog --program build/zephyr/merged.hex -f NRF53 --chiperase
nrfjprog --reset -f NRF53
```

### Windows:
```cmd
# List connected devices
nrfjprog --list

# Flash
west flash -b thingy53_nrf5340_cpuapp
```

### macOS:
```bash
# List connected devices
nrfjprog --list

# Flash
west flash -b thingy53_nrf5340_cpuapp
```

## Adding TFLite Model to Firmware

### Convert your Keras model to C array

In the training container (or on host with Python):
```python
import tensorflow as tf

model = tf.keras.models.load_model('model.h5')
converter = tf.lite.TFLiteConverter.from_keras_model(model)
converter.optimizations = [tf.lite.Optimize.DEFAULT]
tflite_model = converter.convert()

# Save as C source
with open('model.cc', 'w') as f:
    f.write('const unsigned char g_model[] = {')
    f.write(','.join(str(b) for b in tflite_model))
    f.write('};')
```

### Integrate into nRF Connect SDK

1. Place `model.cc` in your project's `app/src/` directory
2. Add to `CMakeLists.txt`:
```cmake
app_sources(
    src/main.c
    src/model.cc
)
```
3. Enable TensorFlow Lite in `prj.conf`:
```conf
CONFIG_TFLITE=y
CONFIG_TFLITE_MICRO=y
```

## Docker with USB Passthrough (Linux only)

For Linux users, you can flash directly from Docker by passing through the USB device:

```bash
# Find your device
ls /dev/ttyACM*

# Run with device passthrough
docker run -it --rm \
  --device /dev/ttyACM0 \
  -v $(pwd):/workspace \
  thesis-nrf-dev

# Then inside container:
west flash -b thingy53_nrf5340_cpuapp
```

## Useful Commands

| Command | Description |
|---------|-------------|
| `west build -b thingy53_nrf5340_cpuapp` | Build for Thingy:53 |
| `west flash` | Flash to connected device |
| `west debug` | Start debugging session |
| `nrfjprog --list` | List connected Nordic devices |
| `nrfjprog --recover` | Recover bricked device |

## Resources

- [nRF Connect SDK Documentation](https://developer.nordicsemi.com/nRF_Connect_SDK/doc/latest/nrf/index.html)
- [Thingy:53 Documentation](https://www.nordicsemi.com/Products/Development-hardware/Thingy-53)
- [TensorFlow Lite for Microcontrollers](https://www.tensorflow.org/lite/microcontrollers/get_started)
