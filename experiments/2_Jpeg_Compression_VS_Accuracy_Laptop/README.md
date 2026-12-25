# JPEG Compression Experiment 2

Measures how device-style JPEG compression affects laptop classification accuracy.
Each input is resized to cover 224x224, centre-cropped and packed as RGB565.
The RAW baseline is the receiver's RGB565 expansion. JPEGs are encoded from the
same frame using the firmware's software `jpge` encoder compiled for the laptop,
then decoded and classified on the laptop. Compression does not run on the board.
The plot also compares the results with fixed edge-model baselines.

## Setup and run

The default dataset is `data/imagewoof2-320/val` in the repository root.
Use `--settings` to select a different dataset, classes and cloud classifier;
see the [settings instructions](../../README.md#experiment-settings-and-output-profiles).
From the repository root, install the dependencies and run:

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -r experiments/2_Jpeg_Compression_VS_Accuracy_Laptop/requirements.txt
python experiments\2_Jpeg_Compression_VS_Accuracy_Laptop\run_experiment.py --run my-run
python experiments\2_Jpeg_Compression_VS_Accuracy_Laptop\plot_comparison.py --output experiments\2_Jpeg_Compression_VS_Accuracy_Laptop\experiments\imagewoof\my-run
```

The host `jpge` wrapper is included in this experiment; it compiles the encoder
from `firmware/edge/managed_components/espressif__esp32-camera/conversions`.
The build needs MSVC on Windows, or a C++ compiler on other platforms.
The first run may download ImageNet weights for the selected built-in model.
ImageNet models can be selected in the settings file (ResNet50, ConvNeXtTiny
or ConvNeXtBase). Results, compressed
images, metrics, and plots are written under
`experiments/<profile>/<run>/` inside this experiment folder. See the
[output profile instructions](../../README.md#experiment-settings-and-output-profiles) for settings,
automatic run names and explicit output paths.
Experiment 2 requires a fresh output directory, even with `--output`; an existing
or interrupted run cannot be resumed or overwritten. `frames.json` and the
per-prediction image hashes let Experiment 3 verify that its inputs match the
frames and JPEGs classified here.

The profile's `experiments.jpeg_accuracy.qualities` list sets the JPEG sweep.
Inspect the selected profile for its current quality list. To override it for
one run, use for example
`--qualities 90 10 --limit-per-class 1`. Qualities must be integers from 2 to
100. The actual sweep is recorded in `metadata.json` for Experiment 3.
`results/original.json` and the `original` metrics row refer to the RAW
device-style frame, not the original full-resolution image.
JPEGs remain under `compressed/quality_<quality>/<class>/`.

Pass the completed run to Experiment 3 with `--experiment2`; older runs of this experiment
runs do not contain the frame and image hashes required for reuse.

To compare the supported built-in ImageNet models on the original validation
images, run:

```powershell
python experiments\2_Jpeg_Compression_VS_Accuracy_Laptop\compare_cloud_models.py
```

The script reports closed-set top-1/top-5 accuracy and throughput, and saves
the per-class results to
`experiments/imagewoof/cloud_model_comparison.json`. It loads each model's
ImageNet weights as needed.
