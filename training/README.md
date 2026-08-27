# Training Environment

Docker-based training environment for embedded AI models.

## Quick Start

### Using docker-compose (recommended)

The easiest way to run training is using docker-compose, which automatically:
- Builds the training container
- Mounts the project directory
- Persists generated files to `/gen` on the host

```bash
# Make sure /gen directory exists and is writable
sudo mkdir -p /gen
sudo chown -R $USER:$USER /gen

# Build and run
docker-compose build && docker-compose up
```

After training completes, generated files (TFLite models, etc.) will be available in `/gen` on your host machine.

### Using docker directly

```bash
# Build the image
docker build -t thesis-training .

# Run with volume mounts for data and generated files
docker run -it --rm \
  -v $(pwd)/../:/workspace \
  -v /gen:/workspace/training/gen \
  --name training-container \
  thesis-training
```

### Using the convenience script

```bash
./run.sh
```

This script creates `/gen` if it doesn't exist, builds the container, and runs training.

## Requirements

- Docker and docker-compose installed
- Training data must be available at `<project-root>/data/`
- ESP32 directory must be available at `<project-root>/esp32/` if you want C headers generated
- `/gen` directory will be created automatically for output files

## Output

Generated files are saved to:
- `/gen/` on the host machine (TFLite models)
- `<project-root>/esp32/main/models.c` and `models.h` (ESP32 C headers)

## Adding GPU Support

If you have NVIDIA GPU support, use `tensorflow:2.15.0-gpu` base image instead.
