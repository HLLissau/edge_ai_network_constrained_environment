# Experiment 3: Edge vs. cloud accuracy

## Purpose

Compare on-device edge inference with cloud predictions for RAW and
software-jpge JPEG versions of the same 224 x 224 RGB565 frames. Cloud
predictions and JPEGs are reused from Experiment 2.

## Prerequisites

- A completed [Experiment 2](../2_Jpeg_Compression_VS_Accuracy_Laptop/README.md)
  run and the same dataset and settings.
- An exported edge model and a board flashed with
  [`usb_infer`](../../firmware/edge/apps/usb_infer/README.md). Use its CDC 1
  protocol port, not the log port. The firmware requires ten classes.
- The shared Python environment and this experiment's requirements.

## Run

From the repository root:

Identify the board's CDC 1 port (reconnect it if needed) and replace `EDGE_PORT` below.

```powershell
python -m pip install -r experiments\3_Jpge_Edge_VS_Cloud_Accuracy\requirements.txt
python experiments\3_Jpge_Edge_VS_Cloud_Accuracy\run_experiment.py `
  --experiment2 experiments\2_Jpeg_Compression_VS_Accuracy_Laptop\experiments\imagewoof\my-run `
  --edge-device EDGE_PORT --run my-run
```

Replace the run path. `--limit-per-class` and `--qualities`
select a subset of the source run. Repeat `--edge-model NAME=PATH` to compare
models; flash the matching model before each evaluation. The runner checks
the flashed model and input hashes. Use `--help` for all options.

## Outputs

Runs are saved under `experiments/3_Jpge_Edge_VS_Cloud_Accuracy/experiments/<profile>/<run>`.
They contain `metrics.csv`, per-image predictions in `results/`, and
`metadata.json`. Device records include probabilities, logits, frame hashes
and inference timings.

PSNR and SSIM are optional post-processing:

```powershell
python experiments\3_Jpge_Edge_VS_Cloud_Accuracy\image_metrics.py `
  --source experiments\3_Jpge_Edge_VS_Cloud_Accuracy\experiments\imagewoof\my-run
```

Use [compare_experiments](../compare_experiments/README.md) for plots and
comparisons with JPEG AI.
