# Edge AI in a network-constrained environment

This project studies image classification and edge/cloud offloading under
LoRa network constraints. It combines ImageWoof model training, ESP32-S3 edge
inference, wireless transfer, laptop-side processing and experiment analysis.

## System overview

```text
ImageWoof training -> int8 edge model
                           |
Camera / laptop frames -> edge device -> LoRa -> receiver -> laptop
                           |                                  |
                      local inference                  cloud inference
```

The experiments use a shared 224 x 224 RGB565 frame for edge and cloud
comparisons. Depending on the application, the edge sends a classification
result, an image, or both. Offline experiments also evaluate compression and
offloading without live radio traffic.

## Getting started

1. Prepare the ImageWoof dataset under `data/imagewoof2-320/` with `train/`
   and `val/` directories.
2. Set up Python 3.12 and the dependencies listed by the relevant component.
   To create and activate a Windows virtual environment from the repository
   root, if one does not already exist:

   ```powershell
   py -3.12 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

3. Follow the [training guide](ImageWoofTraining/README.md) to train and
   export a model, if needed.
4. Follow the appropriate experiment or firmware guide below for hardware,
   software and run instructions.

The documented model export and JPEG AI workflows use Docker; ESP-IDF is
required to build and flash the ESP32 firmware. Specific requirements are in
each guide.

## Repository

| Directory | Contents |
| --- | --- |
| [ImageWoofTraining](ImageWoofTraining/README.md) | Model training and export |
| [firmware/edge](firmware/edge) | Edge-device applications and components |
| [firmware/receiver](firmware/receiver) | LoRa receiver applications |
| [firmware/common](firmware/common) | Shared firmware components and radio settings |
| [laptop](laptop) | Receiver-side processing and tools |
| [experiments](experiments) | Experiment runners, shared code and analysis |
| [Documentation](Documentation) | Project documentation |
| [data](data) | Local datasets and exported results |

Firmware verification is described in the
[shared LoRa profile](firmware/common/lora_profile/README.md).

## Experiments

Each experiment has its own setup, run instructions and outputs:

1. [LoRa transfer timing](experiments/1_LoRa_Transfer_Timing/README.md)
2. [JPEG compression and laptop accuracy](experiments/2_Jpeg_Compression_VS_Accuracy_Laptop/README.md)
3. [Edge vs. cloud accuracy](experiments/3_Jpge_Edge_VS_Cloud_Accuracy/README.md)
4. [HI synthesis](experiments/4_HI_synthesis/README.md)
5. [JPEG AI compression and laptop accuracy](experiments/5_Jpeg_AI_Compression_VS_Accuracy_Laptop/README.md)

Additional tools include [saved-result comparisons](experiments/compare_experiments/README.md)
and the [ImageWoof ResNet-50 classifier](experiments/imagewoof_resnet50/README.md).
Shared experiment code lives in [experiments/common](experiments/common).

## Experiment settings and output profiles

Several runners use [imagewoof.json](experiments/settings/imagewoof.json) as
their default profile. It defines the dataset, ordered classes, edge and cloud
models, and JPEG quality settings. Copy a profile and use `--settings PATH`
where supported; relative dataset and model paths are resolved from the
repository root. Class order must match the model outputs.

Runners offer options for selecting inputs and output locations; use their
READMEs or `--help` for details. Outputs are generally stored in the relevant
experiment's directory by profile and run. Experiment 4 uses its own JSON
configuration for simulation inputs and settings.

Datasets, generated models and many run outputs are Git-ignored. See
[.gitignore](.gitignore) before relying on Git to preserve generated files.
