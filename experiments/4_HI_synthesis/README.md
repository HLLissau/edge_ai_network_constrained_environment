# Experiment 4: HI synthesis

## Purpose

Simulate confidence-based edge/cloud offloading over LoRa using saved
predictions and timing measurements. This experiment runs neither inference
nor radio traffic.

## Prerequisites

- An [Experiment 3](../3_Jpge_Edge_VS_Cloud_Accuracy/README.md) device run
  containing `edge_raw` predictions with probabilities. Use Experiment 3's
  single-model mode; older runs without probabilities are not supported.
- [Experiment 1](../1_LoRa_Transfer_Timing/README.md) timing runs for
  calibration. Select suitable measurements for the simulated radio profile.
- The shared Python environment and this experiment's requirements.

## Run

From the repository root, replace the example paths with your saved runs:

```powershell
python -m pip install -r experiments\4_HI_synthesis\requirements.txt
python experiments\4_HI_synthesis\run_experiment.py `
  --source experiments\3_Jpge_Edge_VS_Cloud_Accuracy\experiments\imagewoof\my-run `
  --timing-runs experiments\1_LoRa_Transfer_Timing\experiments\imagewoof\my-timing-run
```

Use `--config` with a bundled JSON file to configure policies, inputs, radio
settings and evaluation. Config-file paths are relative to that file; CLI
paths are relative to the working directory. With held-out evaluation enabled,
settings are selected on training images and evaluated on separate validation
images. Use `--help` for all options.

## Outputs

Runs are saved under `experiments/4_HI_synthesis/experiments/` by default.
They contain a report, summaries, simulation records and plots. Held-out runs
also record the split, selected settings and separate training and validation
results. Simulated timings and queue limits are estimates, not hardware
measurements or memory guarantees.
