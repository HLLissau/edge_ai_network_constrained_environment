# Experiment 5: JPEG AI compression and laptop accuracy

## Purpose

Measure laptop cloud-model accuracy after JPEG AI compression and decoding of
224 x 224 device-style frames. JPEG AI runs on the laptop in Docker, not on
the edge device.

## Prerequisites

- The dataset and Python environment described in the
  [project README](../../README.md#experiment-settings-and-output-profiles).
- Docker, Git and Git LFS. The setup downloads the reference software, model
  weights and container image; Docker must be running.

## Run

From the repository root:

```powershell
python -m pip install -r experiments\5_Jpeg_AI_Compression_VS_Accuracy_Laptop\requirements.txt
powershell -ExecutionPolicy Bypass -File experiments\5_Jpeg_AI_Compression_VS_Accuracy_Laptop\setup_jpeg_ai.ps1
python experiments\5_Jpeg_AI_Compression_VS_Accuracy_Laptop\run_comparison.py `
  --jpeg-ai-bpp 0.04 0.08 0.16 --limit-per-class 1 --run my-run
```

Omit `--limit-per-class` for the full dataset. Bitrates are targets in bits
per pixel, not JPEG quality numbers; achieved sizes can differ. Alternatively,
`--experiment3-metrics` derives targets from an Experiment 3 metrics file.
Use the same dataset and sample selection for comparisons. An interrupted run
can be resumed with `--output`; use a new output when changing codec software,
container image or profile. Use `--help` for all options.

## Outputs

Runs are saved under `experiments/5_Jpeg_AI_Compression_VS_Accuracy_Laptop/output/<profile>/<run>`.
They contain accuracy and achieved-bitrate metrics, per-image predictions,
metadata and cached JPEG AI files. Use
[compare_experiments](../compare_experiments/README.md) to compare saved
results with Experiment 3.
