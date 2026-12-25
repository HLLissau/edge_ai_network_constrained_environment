# Experiment 2: JPEG compression and laptop accuracy

## Purpose

Measure how software-jpge JPEG compression affects cloud-model accuracy on
224 x 224 RGB565 device-style frames. Encoding and classification run on the
laptop, not the edge board.

## Prerequisites

- The dataset and Python environment described in the
  [project README](../../README.md#experiment-settings-and-output-profiles).
- The ESP32 camera component and a C++ compiler (MSVC on Windows) to build
  the host jpge encoder. The first run may download model weights.

## Run

From the repository root:

```powershell
python -m pip install -r experiments\2_Jpeg_Compression_VS_Accuracy_Laptop\requirements.txt
python experiments\2_Jpeg_Compression_VS_Accuracy_Laptop\run_experiment.py --run my-run
python experiments\2_Jpeg_Compression_VS_Accuracy_Laptop\plot_comparison.py `
  --output experiments\2_Jpeg_Compression_VS_Accuracy_Laptop\experiments\imagewoof\my-run
```

The settings profile selects the dataset, model and JPEG qualities. For a
small run, add `--limit-per-class 1 --qualities 90 10`. Each run requires a
new output directory; it cannot be resumed. Use `--help` for options.

## Outputs

Runs are saved under `experiments/2_Jpeg_Compression_VS_Accuracy_Laptop/experiments/<profile>/<run>`.
They contain metrics, predictions, compressed images, frame hashes and
metadata. The `original` result is the RAW device-style frame, not the
full-resolution image. A completed run is required by
[Experiment 3](../3_Jpge_Edge_VS_Cloud_Accuracy/README.md).
