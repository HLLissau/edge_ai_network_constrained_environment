# ImageWoof model training

## Purpose

Train an ImageWoof classifier for the edge and export it as an int8 TFLite
model and firmware files. Training uses 224 x 224 RGB565-style frames and
can distill knowledge from a ResNet-50 teacher.

## Prerequisites

- The ImageWoof dataset, with `train/` and `val/` folders under
  `data/imagewoof2-320/` by default. Training and validation use `train/`;
  `val/` is reserved for holdout evaluation.
- Docker and Docker Compose for the workflow below. The training container
  uses the CPU; the separate export container provides the Linux-only tools
  needed for TFLite conversion.

## Run

From the repository root, create a settings file if one does not exist, then
edit it as needed:

```powershell
Set-Location ImageWoofTraining
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Set `IMAGEWOOF_ARCH` in `.env` to `custom` for the default CNN or a supported
timm model name for a pretrained backbone. Other settings include the dataset,
batch size, epochs, distillation and RGB565 preprocessing.

Start Docker, then train and export:

```powershell
docker compose up --build
docker compose -f docker-compose.export.yml up --build
```

Alternatively, train with `python main.py` in a suitable native Python
environment, including GPU-enabled PyTorch if available, then use the Docker
export command above. Native training reads environment variables; it does
not automatically load `.env`.

Pretrained ImageNet models may have seen ImageWoof holdout images during
pretraining, so their holdout accuracy can be optimistic.

## Outputs

Training writes the checkpoint, export configuration, training metadata and
reserved RGB565 frames under `gen/`. Export writes
`gen/imagewoof_model.tflite` and firmware model and label files under
`firmware/edge/components/inference/`, replacing files at those paths.
Evaluate the exported model on the device using
[Experiment 3](../experiments/3_Jpge_Edge_VS_Cloud_Accuracy/README.md).
