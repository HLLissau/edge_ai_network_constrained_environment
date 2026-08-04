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

### Before First Use
You must **clone the nRF Connect SDK** into this folder:
```bash
git clone --recurse-submodules --depth 1 --branch v2.5.2 \
  https://github.com/nrfconnect/sdk-nrf.git ncs
```

This downloads the SDK (~2GB) into `firmware/ncs/`.

## Quick Start

### 1. Clone the SDK (one-time setup)
```bash
cd firmware
git clone --recurse-submodules --depth 1 --branch v2.5.2 \
  https://github.com/nrfconnect/sdk-nrf.git ncs
```

### 2. Build the Docker image
```bash
docker-compose build
```

### 3. Start development container
```bash
docker-compose run --rm nrf-develop
```

### 4. Initialize West in the container
```bash
# Inside container:
cd /workspace/ncs
west update
```

Now you can build and develop.

## Project Structure

```
firmware/
├── ncs/               # nRF Connect SDK (cloned by you)
├── app/               # Your application source code
│   └── src/
│       └── main.c
├── CMakeLists.txt     # Your project configuration
├── prj.conf          # Zephyr project configuration
├── Dockerfile
├── docker-compose.yml
└── README.md
```

## Building for Thingy:53

```bash
# From your project directory inside container:
west build -b thingy53_nrf5340_cpuapp
```

The build output will be in: `build/zephyr/zephyr.hex`

## Flashing (Host Machine - Native)

Flashing must be done natively on your host machine because it requires direct USB access.

### All OS (using nRF Command Line Tools):
```bash
# Navigate to your build directory on HOST machine
cd firmware/build/zephyr

# Flash
nrfjprog --program zephyr.hex -f NRF53 --chiperase
nrfjprog --reset -f NRF53
```

### Using West (if installed on host):
```bash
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

For Linux users, you can flash directly from Docker:

```bash
# Find your device
ls /dev/ttyACM*

# Run with device passthrough
docker run -it --rm \
  --device /dev/ttyACM0 \
  -v $(pwd):/workspace \
  thesis-nrf-dev

# Then inside container:
cd /workspace/ncs
west build -b thingy53_nrf5340_cpuapp
west flash -b thingy53_nrf5340_cpuapp
```

## Creating a New Project

### Quick method using existing sample:
```bash
# Inside container, from /workspace
cp -r ncs/samples/hello_world app
cd app
mkdir -p src
# Add your source files to src/
west build -b thingy53_nrf5340_cpuapp
```

### From scratch:
1. Create `app/CMakeLists.txt`:
```cmake
cmake_minimum_required(VERSION 3.20.0)
include($ENV{ZEPHYR_BASE}/share/zephyr/pkg/zephyr/zephyr.cmake)

project(my_app)

app_sources(
    src/main.c
    src/model.cc
)

find_package(Zephyr REQUIRED HINTS $ENV{ZEPHYR_BASE})
target_link_libraries(app PRIVATE zephyr)
```

2. Create `app/prj.conf`:
```conf
CONFIG_TFLITE=y
CONFIG_TFLITE_MICRO=y
```

## Useful Commands

| Command | Description |
|---------|-------------|
| `west build -b thingy53_nrf5340_cpuapp` | Build for Thingy:53 |
| `west flash` | Flash to connected device |
| `west debug` | Start debugging session |
| `nrfjprog --list` | List connected Nordic devices |
| `nrfjprog --recover` | Recover bricked device |

## Troubleshooting

### Docker build fails with network issues
```bash
# Retry with --no-cache
docker-compose build --no-cache
```

### "west: command not found" in container
Ensure the SDK was cloned and you ran `west update` in the container.

### Flashing fails with "No device found"
- Check USB cable connection
- Run `nrfjprog --list` to verify device detection
- On Linux, ensure your user is in the `plugdev` group

## Resources

- [nRF Connect SDK Documentation](https://developer.nordicsemi.com/nRF_Connect_SDK/doc/latest/nrf/index.html)
- [Thingy:53 Documentation](https://www.nordicsemi.com/Products/Development-hardware/Thingy-53)
- [TensorFlow Lite for Microcontrollers](https://www.tensorflow.org/lite/microcontrollers/get_started)
