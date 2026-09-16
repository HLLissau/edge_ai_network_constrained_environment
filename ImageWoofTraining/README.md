# ImageWoof Training

This folder contains a standalone training pipeline for an ImageWoof-based
edge vision experiment on the ESP32-S3-Sense.

## What it does

- Trains a small ImageWoof classifier (PyTorch) on the host machine, with GPU
  acceleration when available.
- Quantizes the trained model to int8 TFLite in a separate step (`litert-torch`
  is Linux-only, so this runs in Docker regardless of host OS).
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

Then edit `.env` for your machine and run training:

```bash
./run.sh
```

Or use Docker Compose directly (CPU-only):

```bash
docker compose build && docker compose up
```

### GPU training (native, no Docker)

On a machine with a ROCm-supported AMD GPU (e.g. RX 7900 XTX), install the
driver + ROCm PyTorch wheels once, then run training directly in your venv
instead of Docker so PyTorch can see the GPU:

1. Install the [AMD Windows ROCm driver](https://www.amd.com/en/resources/support-articles/release-notes/RN-RAD-WIN-26-2-2.html)
   (required for ROCm 7.2.1 on Windows).
2. Install the ROCm PyTorch wheels (Python 3.12 required):
   ```powershell
   pip install --no-cache-dir `
     https://repo.radeon.com/rocm/windows/rocm-rel-7.2.1/rocm_sdk_core-7.2.1-py3-none-win_amd64.whl `
     https://repo.radeon.com/rocm/windows/rocm-rel-7.2.1/rocm_sdk_devel-7.2.1-py3-none-win_amd64.whl `
     https://repo.radeon.com/rocm/windows/rocm-rel-7.2.1/rocm_sdk_libraries_custom-7.2.1-py3-none-win_amd64.whl `
     https://repo.radeon.com/rocm/windows/rocm-rel-7.2.1/rocm-7.2.1.tar.gz
   pip install --no-cache-dir `
     https://repo.radeon.com/rocm/windows/rocm-rel-7.2.1/torch-2.9.1%2Brocm7.2.1-cp312-cp312-win_amd64.whl `
     https://repo.radeon.com/rocm/windows/rocm-rel-7.2.1/torchaudio-2.9.1%2Brocm7.2.1-cp312-cp312-win_amd64.whl `
     https://repo.radeon.com/rocm/windows/rocm-rel-7.2.1/torchvision-0.24.1%2Brocm7.2.1-cp312-cp312-win_amd64.whl
   pip install -r requirements.txt --no-deps  # numpy/scikit-learn/matplotlib/pillow/seaborn only, keep the ROCm torch above
   ```
3. Verify: `python -c "import torch; print(torch.cuda.is_available(), torch.cuda.get_device_name(0))"` should print `True Radeon RX 7900 XTX`.
4. Run `python main.py` from this folder (with `.env` variables exported, or via `python-dotenv`/your shell).

On a machine without a supported GPU, just use `./run.sh` (Docker, CPU) as normal.
Same repo, same script — only the run method differs per machine.

Training settings are centralized in `.env` in this folder. Edit that file
instead of passing long environment-variable lists on the command line.

Key settings in `.env`:

- `IMAGEWOOF_BATCH_SIZE` (default `4`)
- `IMAGEWOOF_PARALLEL_CALLS` (default `2`; used as PyTorch `DataLoader` `num_workers`)
- `IMAGEWOOF_EPOCHS` (default `30`; early stopping still ends earlier when validation stalls)
- `IMAGEWOOF_INITIAL_LR` (default `0.0008`)
- `IMAGEWOOF_WEIGHT_DECAY` (default `1e-5`; set `0` to disable AdamW decay)
- `IMAGEWOOF_LABEL_SMOOTHING` (default `0.05`)
- `IMAGEWOOF_CLASS_WEIGHT` (`auto`/`on`/`off`; `auto` only applies class weighting when imbalance is significant)

`IMAGEWOOF_PREFETCH_BUFFER` no longer applies (that was a `tf.data` setting) and is ignored if still present in `.env`.

If Docker is still killed with code `137`, reduce `IMAGEWOOF_BATCH_SIZE`
first (for example `2`) and lower `IMAGEWOOF_PARALLEL_CALLS` to `1`.

Docker resource knobs:

- `cpus: 4.0` and `mem_limit: 8g` in [ImageWoofTraining/docker-compose.yml](ImageWoofTraining/docker-compose.yml) give the container more CPU/RAM.
- If Docker Desktop is the host, you can also raise the global CPU/RAM limits in Docker Desktop settings; the Compose file is the per-container override.
- To reduce memory, set lower values in the Compose file or lower `IMAGEWOOF_BATCH_SIZE`.

## Quantized export (required, runs after training)

Training writes `gen/model_checkpoint.pt` and `gen/export_config.json` but does
**not** produce the `.tflite`/firmware files itself, because the quantization
library (`litert-torch`) only supports Linux. Run the export stage in Docker
(works the same on both machines):

```bash
docker compose -f docker-compose.export.yml up --build
```

This reads the checkpoint from `gen/`, performs int8 static PT2E quantization
using the representative images saved during training, and writes the
`.tflite` plus firmware files.

## Output

After training:

- `gen/model_checkpoint.pt`, `gen/export_config.json`
- `gen/training_metadata.json`
- `gen/reserved_edge/rgb565_model/` holdout images at model input size (default `320x240`)
- `gen/reserved_edge/rgb565_upload/` holdout images resized to upload size (default `320x240`)
- `gen/reserved_edge/manifest.csv` with both file paths and dimensions (`upload_bytes` defaults to `153600`)

After the export stage:

- `gen/imagewoof_model.tflite`
- `firmware/edge/components/inference/models.c`
- `firmware/edge/components/inference/include/models.h`
- `firmware/edge/components/inference/include/imagewoof_labels.h`
