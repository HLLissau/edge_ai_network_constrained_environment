# Experiment 1: LoRa transfer timing

## Purpose

Measure local inference and image transfer over LoRa, including encoding,
transmission, duty-cycle waits and cloud processing. The laptop uploads
224 x 224 RGB565 frames; the edge sends a local result and a sweep of RAW
and software-jpge JPEG images to the receiver.

## Prerequisites

- The dataset and Python environment described in the
  [project README](../../README.md#experiment-settings-and-output-profiles).
- Edge and receiver boards connected to the laptop, flashed with
  [`lora_experiment`](../../firmware/edge/apps/lora_experiment) and
  [`bridge_v2`](../../firmware/receiver/apps/bridge_v2), respectively.
  Use the same LoRa SF preset on both boards.
- The CDC 1 protocol port of each board; CDC 0 is the log port.

## Run

From the repository root, install the requirements and run:

Identify each board's CDC 1 port (reconnect boards if needed) and replace `EDGE_PORT` and `BRIDGE_PORT` below.

```powershell
python -m pip install -r experiments\1_LoRa_Transfer_Timing\requirements.txt
python experiments\1_LoRa_Transfer_Timing\run_experiment.py `
  --edge-port EDGE_PORT --bridge-port BRIDGE_PORT --limit-per-class 1 --run my-run
```

Omit `--limit-per-class` for the full dataset.
Use `--skip-cloud` to skip laptop decoding and inference, or `--output` with
an existing compatible run to resume it. LoRa duty limits can make runs long;
see the [LoRa profile](../../firmware/common/lora_profile/README.md#duty-cycle-budget).
Use `--help` for all options.

## Outputs

Runs are saved under `experiments/1_LoRa_Transfer_Timing/experiments/<profile>/<run>`.
`transfers.csv` and `local.csv` contain per-transfer and local-inference
measurements; `metrics.csv` and `local_metrics.csv` summarize them. `run.json`
records the run settings. Edge and receiver durations use separate clocks.
