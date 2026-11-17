# JPEG AI compression and laptop inference

This experiment compresses ImageWoof images with JPEG AI at selected target
bitrates, decodes them and runs Experiment 3's laptop inference model
(ImageNet-pretrained ResNet-50, restricted to the ten ImageWoof classes).
It does not run edge inference, jpge, or firmware.

The input is converted to the same 224x224 big-endian RGB565 frame used by
[Experiment 3](../compression_experiment_3/README.md), then expanded to RGB
as on the laptop receiver. JPEG AI runs on the laptop in Docker using the
reference software's Simple profile and CPU. It is not running on the ESP32-S3;
see the [feasibility assessment](../jpeg_ai_feasibility/findings.md).

## Setup

Install the requirements in the shared Python environment and set up Docker,
Git and Git LFS. From the repository root:

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -r experiments\jpeg_ai_comparison\requirements.txt
powershell -ExecutionPolicy Bypass -File experiments\jpeg_ai_comparison\setup_jpeg_ai.ps1
```

The setup downloads the reference software and its model weights and pulls
`diveraak/jpeg_ai:latest`. The first run builds its entropy-coding libraries.
Docker must be running. Downloading the image and weights requires substantial
disk space.

## Run

```powershell
python experiments\jpeg_ai_comparison\run_comparison.py `
  --jpeg-ai-bpp 0.04 0.08 0.16 `
  --limit-per-class 1 `
  --output experiments\jpeg_ai_comparison\output\smoke
```

`--jpeg-ai-bpp` specifies one or more **target bits per pixel**, in increments
of 0.01; these are not JPEG quality numbers. The default targets are 0.04,
0.08 and 0.16 bpp. Rate control is approximate, so compare the actual
`size_bytes` or `MeanBytes`, not only the requested target. Duplicate targets
are evaluated once.

Omit `--limit-per-class` to use the whole validation set. Other options include
`--input`, `--output`, `--batch-size`, `--jpeg-ai-parallel`, `--jpeg-ai-repo`
and `--jpeg-ai-image`. The default output is `output\jpeg_ai`.

The job cache is in `<output>\jpeg_ai`. It is reusable for interrupted runs;
frame contents and target bitrates identify jobs. Use a new output directory
when changing the JPEG AI software, Docker image or profile, since the cache
does not identify their versions.

## Output

The CSV and prediction records have the same base fields as Experiment 3:

- `metrics.csv`: one `cloud` row per bitrate, with `Variant`, `Model`,
  `Quality`, accuracy and Wilson confidence interval, per-class accuracy,
  encoded size and fragment statistics. `Quality` is **target bpp**, not a
  jpge quality number. There are no edge-comparison columns.
- `results\jpegai_bpp<N>.json`: one record per image with `image`,
  `true_label`, `prediction`, `scores` and `size_bytes`. `<N>` is the target
  bitrate in hundredths of a bit per pixel; for example, `bpp8` means 0.08.
- `metadata.json`: dataset, targets, frame definition, model and codec settings.
- `jpeg_ai\`: cached input frames, bitstreams and decoded reconstructions.

Use the same input set and `--limit-per-class` as Experiment 3 when comparing
results. The experiment does not automatically compare or plot other runs;
use [`compare_experiments`](../compare_experiments/README.md) for that.
ResNet-50 was trained on ImageNet, and most ImageWoof holdout images come from
its training set, so its accuracy may be optimistic.

Run the focused tests with:

```powershell
python -m pytest experiments\jpeg_ai_comparison\tests -q
```
