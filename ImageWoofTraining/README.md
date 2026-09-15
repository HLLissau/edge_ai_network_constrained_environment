# ImageWoof Training

This folder contains a standalone training pipeline for an ImageWoof-based
edge vision experiment on the ESP32-S3-Sense.

## What it does

- Trains a small ImageWoof classifier on the host machine.
- Quantizes the model to int8 TensorFlow Lite.
- Exports the model as `models.c` / `models.h` into the ESP32 firmware tree.
- Reserves the official validation split as a holdout set for later edge-side
  testing, including UART-friendly RGB565 binaries.

## Dataset

Use one of the fast.ai ImageWoof downloads:

- `imagewoof2-320.tgz` (recommended default for this project)
- `imagewoof2-160.tgz` (faster iteration fallback)

The expected extracted layout is:

```text
data/imagewoof2-160/
  train/
  val/
```

or:

```text
data/imagewoof2-320/
  train/
  val/
```

The pipeline uses the `train/` split for model training and validation.
The `val/` split is reserved for the later edge evaluation set.

## Default experiment setup

- Model input size: `320x240` (full frame)
- Input format: RGB (from the ESP32-S3 camera's RGB565 capture path)
- Model: small int8 CNN
- Edge output: class name + confidence

## Run

Initialize local settings once:

```bash
cp .env.example .env
```

Then edit `.env` for your machine and run:

```bash
./run.sh
```

Or use Docker Compose directly:

```bash
docker compose build && docker compose up
```

Training settings are now centralized in `.env` in this folder. Edit that file
instead of passing long environment-variable lists on the command line.

Key settings in `.env`:

- `IMAGEWOOF_BATCH_SIZE` (default `4`)
- `IMAGEWOOF_PREFETCH_BUFFER` (default `2`; set `0` for `AUTOTUNE`)
- `IMAGEWOOF_PARALLEL_CALLS` (default `2`; set `0` for `AUTOTUNE`)
- `IMAGEWOOF_EPOCHS` (default `30`; early stopping still ends earlier when validation stalls)
- `IMAGEWOOF_INITIAL_LR` (default `0.0008`)
- `IMAGEWOOF_WEIGHT_DECAY` (default `1e-5`; set `0` to disable AdamW decay)
- `IMAGEWOOF_LABEL_SMOOTHING` (default `0.05`; ignored automatically on TF builds that do not support sparse label smoothing)
- `IMAGEWOOF_CLASS_WEIGHT` (`auto`/`on`/`off`; `auto` only applies class weighting when imbalance is significant)

If Docker is still killed with code `137`, reduce `IMAGEWOOF_BATCH_SIZE`
first (for example `2`) and lower `IMAGEWOOF_PARALLEL_CALLS` to `1`.

Docker resource knobs:

- `cpus: 4.0` and `mem_limit: 8g` in [ImageWoofTraining/docker-compose.yml](ImageWoofTraining/docker-compose.yml) give the container more CPU/RAM.
- If Docker Desktop is the host, you can also raise the global CPU/RAM limits in Docker Desktop settings; the Compose file is the per-container override.
- To reduce memory, set lower values in the Compose file or lower `IMAGEWOOF_BATCH_SIZE`.

## Output

- `gen/imagewoof_model.tflite`
- `gen/reserved_edge/rgb565_model/` holdout images at model input size (default `320x240`)
- `gen/reserved_edge/rgb565_upload/` holdout images resized to upload size (default `320x240`)
- `gen/reserved_edge/manifest.csv` with both file paths and dimensions (`upload_bytes` defaults to `153600`)
- `firmware/edge/components/inference/models.c`
- `firmware/edge/components/inference/include/models.h`
- `firmware/edge/components/inference/include/imagewoof_labels.h`
