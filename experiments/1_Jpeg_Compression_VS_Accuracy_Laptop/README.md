# JPEG Compression Experiment 1

Measures how JPEG compression affects classification accuracy. By default it
classifies the original validation images and JPEG-compressed copies at quality
levels 95 down to 2 using ImageNet ResNet-50, then records accuracy for each
quality level. The plot also compares the results with fixed edge-model
baselines.

## Setup and run

The default dataset is `data/imagewoof2-320/val` in the repository root.
Use `--settings` to select a different dataset, classes and cloud classifier;
see the [settings instructions](../../README.md#experiment-settings-and-output-profiles).
From the repository root, install
the dependencies and run the experiment from its folder:

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -r experiments/1_Jpeg_Compression_VS_Accuracy_Laptop/requirements.txt
Set-Location experiments\1_Jpeg_Compression_VS_Accuracy_Laptop
python run_experiment.py --run my-run
python plot_comparison.py --output experiments\imagewoof\my-run
```

The first run may download ImageNet weights for the selected built-in model.
ImageNet models can be selected in the settings file (ResNet50, ConvNeXtTiny
or ConvNeXtBase). Results, compressed
images, metrics, and plots are written under
`experiments/<profile>/<run>/` inside this experiment folder. See the
[output profile instructions](../../README.md#experiment-settings-and-output-profiles) for settings,
automatic run names and explicit output paths.

To compare the supported built-in ImageNet models on the original validation
images, run:

```powershell
python compare_cloud_models.py
```

The script reports closed-set top-1/top-5 accuracy and throughput, and saves
the per-class results to
`experiments/imagewoof/cloud_model_comparison.json`. It loads each model's
ImageNet weights as needed.
