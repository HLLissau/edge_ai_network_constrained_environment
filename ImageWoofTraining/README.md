# ImageWoof Training

This folder contains a standalone training pipeline for an ImageWoof-based
edge vision experiment on the ESP32-S3-Sense.

## What it does

- Distills an ImageNet-pretrained ResNet-50 teacher into a small ImageWoof
  classifier (PyTorch), with GPU acceleration for student training when available.
- Caches teacher predictions for training-split images in `gen/teacher_targets.npz`;
  the official validation split is not used to generate distillation targets.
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

- Model input size: `224x224` (aspect-preserving resize + center crop, the
  frame shared with the ResNet-50 teacher and the cloud; see `frames.py`)
- Input format: RGB565 colour precision (`IMAGEWOOF_RGB565=true`). Training,
  teacher targets, holdout and export calibration see each frame after an
  RGB565 round trip with firmware bit-replication expansion, i.e. the colours
  the ESP32-S3 camera path delivers.
- Model: int8 student distilled from ImageNet ResNet-50. `IMAGEWOOF_ARCH=custom`
  (default) trains the small CNN in `model_arch.py` from scratch; a timm model
  name fine-tunes an ImageNet-pretrained MobileNet backbone instead (see
  [Pretrained backbones](#pretrained-backbones))
- Edge output: class name + confidence

## Pretrained backbones

Set `IMAGEWOOF_ARCH` to a timm model name to fine-tune an ImageNet-pretrained
backbone, for example `mobilenetv2_050.lamb_in1k` or
`mobilenetv4_conv_small.e2400_r224_in1k`. Use ReLU-only models without
squeeze-excite or hard-swish; they quantize cleanly and need no extra
firmware ops. `build_model` in `model_arch.py`:

- replaces the head with a 10-class classifier;
- folds the ImageNet mean/std into the stem conv, so the model still takes
  `[0, 1]` RGB565 pixels like the firmware delivers;
- replaces global average pooling with `GlobalAvgPool` (sum × 1/N).

Suggested fine-tuning settings: `IMAGEWOOF_BATCH_SIZE=32`,
`IMAGEWOOF_EPOCHS=40`, `IMAGEWOOF_INITIAL_LR=0.0005`.

Caveat for the thesis: ImageWoof images come from ImageNet, so a pretrained
backbone has seen most holdout images during pretraining. The ResNet-50 cloud
model has the same exposure, but the from-scratch custom CNN does not.

The firmware uses a custom partition table (`firmware/edge/partitions.csv`,
6 MB app) because these models are 1–3 MB.

## Run

The verified workflow is:

```bash
source ../.venv/bin/activate
cd ImageWoofTraining
python -m pip install -r requirements.txt
python -m pip install -r requirements-export.txt
python main.py
python export_tflite.py
```

This creates the export artifacts needed by the experiment pipeline in `gen/`.

For a fast CPU smoke test while validating the pipeline end-to-end, use:

```bash
source ../.venv/bin/activate
IMAGEWOOF_EPOCHS=1 IMAGEWOOF_DISTILLATION_WEIGHT=0 IMAGEWOOF_BATCH_SIZE=64 IMAGEWOOF_PARALLEL_CALLS=8 python main.py
python export_tflite.py
```

`export_model.py` is a helper module and not a direct script entrypoint; the real packaging step is `export_tflite.py`.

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

### GPU training on Windows (native, no Docker)

On a machine with a ROCm-supported AMD GPU (e.g. RX 7900 XTX), install the
driver + ROCm PyTorch wheels once, then run training directly in a Python 3.12
virtual environment instead of Docker. The Docker training image is CPU-only.

1. Install the [AMD Windows ROCm driver](https://www.amd.com/en/resources/support-articles/release-notes/RN-RAD-WIN-26-2-2.html)
   (required for ROCm 7.2.1 on Windows).
2. Create or activate the project virtual environment. From PowerShell at the
  repository root:
  ```powershell
  py -3.12 -m venv .venv
  .\.venv\Scripts\Activate.ps1
  ```
  If `.venv` already exists, only run the activation command.
3. Install the ROCm PyTorch wheels into the activated environment (Python 3.12 required):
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
4. Install the non-PyTorch project dependencies into the activated environment:
  ```powershell
  python -m pip install -r ImageWoofTraining\requirements.txt
  ```
5. Verify that the activated interpreter can see the GPU:
  ```powershell
  python -c "import torch; print(torch.__version__); print(torch.cuda.is_available(), torch.cuda.get_device_name(0))"
  ```
  The output should include `rocm`, `True`, and the GPU name, for example
  `AMD Radeon RX 7900 XTX`. If `torch` is missing or `cuda.is_available()` is
  `False`, do not start training; the wrong interpreter or CPU-only PyTorch is
  active.
6. Start GPU training from `ImageWoofTraining` and load the settings from `.env`:
  ```powershell
  Set-Location .\ImageWoofTraining
  Get-Content .env | Where-Object { $_ -and -not $_.StartsWith('#') } | ForEach-Object {
     $name, $value = $_ -split '=', 2
     Set-Item -Path "Env:$name" -Value $value
  }
  python main.py
  ```
  The first line printed by training should be similar to:
  `Using device: cuda (AMD Radeon RX 7900 XTX)`.

On a machine without a supported GPU, just use `./run.sh` (Docker, CPU) as normal.
The native GPU command and Docker CPU command use the same training code and
settings; only the runtime environment differs.

Training settings are centralized in `.env` in this folder. Edit that file
instead of passing long environment-variable lists on the command line.

Key settings in `.env`:

- `IMAGEWOOF_ARCH` (default `custom`; or a timm model name, see above)
- `IMAGEWOOF_BATCH_SIZE` (default `4`)
- `IMAGEWOOF_PARALLEL_CALLS` (default `2`; used as PyTorch `DataLoader` `num_workers`)
- `IMAGEWOOF_EPOCHS` (default `120`; early stopping still ends earlier when validation stalls)
- `IMAGEWOOF_INITIAL_LR` (default `0.0008`)
- `IMAGEWOOF_WEIGHT_DECAY` (default `1e-5`; set `0` to disable AdamW decay)
- `IMAGEWOOF_LABEL_SMOOTHING` (default `0.02`)
- `IMAGEWOOF_CLASS_WEIGHT` (`auto`/`on`/`off`; default `off` for the accuracy experiment)
- `IMAGEWOOF_DISTILLATION_WEIGHT` (default `0.2`; set `0` to disable distillation)
- `IMAGEWOOF_DISTILLATION_TEMPERATURE` (default `4.0`)
- `IMAGEWOOF_TEACHER_BATCH_SIZE` (default `32`; ResNet-50 target-generation batch size)
  Docker Compose defaults to `4` to reduce peak memory during teacher-target
  generation; set this variable in `.env` to override it.
- `IMAGEWOOF_RGB565` (default `true`; train on RGB565-quantised frames. The
  teacher-target cache records this setting and is regenerated when it changes
  or when an older cache lacks it)

`IMAGEWOOF_PREFETCH_BUFFER` no longer applies (that was a `tf.data` setting) and is ignored if still present in `.env`.

If Docker is still killed with code `137`, reduce `IMAGEWOOF_BATCH_SIZE`
first (for example `2`) and lower `IMAGEWOOF_PARALLEL_CALLS` to `1`.

Docker resource knobs:

- `cpus: 16.0` and `mem_limit: 8g` in [docker-compose.yml](docker-compose.yml)
  cap container resources. Keep the memory limit below Docker Desktop's total
  allocation, leaving room for other containers.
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
`.tflite` plus firmware files. Residual adds are quantized by
`ResidualAddQuantizer`; the stock annotator misses them under current
`torch.export`.

`requirements-export.txt` is pinned. An unpinned rebuild once changed how global
pooling was lowered (int8 `MEAN` sharing the previous conv's scale), and every
prediction collapsed to one class. After changing any pin, re-check int8 holdout
accuracy against the float model.

## Output

After training:

- `gen/model_checkpoint.pt`, `gen/export_config.json`
- `gen/training_metadata.json`
- `gen/reserved_edge/rgb565_model/` holdout images at model input size (default `224x224`)
- `gen/reserved_edge/rgb565_upload/` holdout images cover-resized and center-cropped
  to the camera upload size (`320x240`)
- `gen/reserved_edge/manifest.csv` with both file paths and dimensions (`upload_bytes` is `153600`)

All RGB565 binaries are big-endian (high byte first), matching the camera,
firmware and laptop receiver.

After the export stage:

- `gen/imagewoof_model.tflite`
- `firmware/edge/components/inference/models.c`
- `firmware/edge/components/inference/include/models.h`
- `firmware/edge/components/inference/include/imagewoof_labels.h`
