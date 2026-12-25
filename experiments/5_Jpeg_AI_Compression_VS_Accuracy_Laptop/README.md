# Experiment 5: JPEG AI compression and laptop inference

This experiment compresses images with JPEG AI at selected target bitrates,
decodes them and runs the configured laptop inference model. The default is
ImageNet-pretrained ResNet-50 restricted to the ten ImageWoof classes.
It does not run edge inference, jpge, or firmware.

The input is converted to the same 224x224 big-endian RGB565 frame used by
[Experiment 3](../3_Jpge_Edge_VS_Cloud_Accuracy/README.md), then expanded to RGB
as on the laptop receiver. JPEG AI runs on the laptop in Docker using the
reference software's Simple profile and CPU. It is not running on the ESP32-S3;
see the [feasibility assessment](../jpeg_ai_feasibility/findings.md).

## Setup

Install the requirements in the shared Python environment and set up Docker,
Git and Git LFS. From the repository root:

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -r experiments\5_Jpeg_AI_Compression_VS_Accuracy_Laptop\requirements.txt
powershell -ExecutionPolicy Bypass -File experiments\5_Jpeg_AI_Compression_VS_Accuracy_Laptop\setup_jpeg_ai.ps1
```

The setup downloads the reference software and its model weights and pulls
`diveraak/jpeg_ai:latest`. The first run builds its entropy-coding libraries.
Docker must be running. Downloading the image and weights requires substantial
disk space.

## Run

```powershell
python experiments\5_Jpeg_AI_Compression_VS_Accuracy_Laptop\run_comparison.py `
  --jpeg-ai-bpp 0.04 0.08 0.16 `
  --limit-per-class 1 `
  --run my-smoke
```

`--jpeg-ai-bpp` specifies one or more **target bits per pixel**, in increments
of 0.01; these are not JPEG quality numbers. The default targets are 0.04,
0.08 and 0.16 bpp. Rate control is approximate, so compare the actual
`size_bytes` or achieved `MeanBpp`, not only the requested target. Duplicate targets
are evaluated once.

To target the mean JPEG size for every quality in a saved Experiment 3 run:

```powershell
python experiments\5_Jpeg_AI_Compression_VS_Accuracy_Laptop\run_comparison.py `
  --experiment3-metrics experiments\3_Jpge_Edge_VS_Cloud_Accuracy\experiments\imagewoof\matched_frames\metrics.csv `
  --run my-matched-mean
```

For each `cloud_q<quality>` row, the runner reads `MeanBpp` and rounds it to
the nearest 0.01 bpp (ties to even). Old Experiment 3 CSVs without `MeanBpp`
are supported by computing `MeanBytes * 8 / (224 * 224)`. The encoder must
receive at least 0.01 bpp; invalid or smaller rounded targets are errors.
If multiple qualities round to the same target, it is encoded only once.
`metadata.json` records the source CSV and each JPEG quality's exact mean bpp
and rounded target. This is **one target per quality for all images**, not
per-image byte matching. JPEG AI rate control is approximate, so achieved
sizes may differ from the JPEG mean and from the target.

`--experiment3-metrics` and `--jpeg-ai-bpp` are mutually exclusive. Use the
same dataset and sample selection as the Experiment 3 run when comparing.
Omit `--limit-per-class` to use the whole validation set. Other options include
`--input`, `--output`, `--batch-size`, `--jpeg-ai-parallel`, `--jpeg-ai-repo`,
`--jpeg-ai-image` and `--jpeg-ai-cache`. Use `--settings` to select the dataset, classes and cloud
model. New runs go under `output\<profile>\<run>`; see the
[settings instructions](../../README.md#experiment-settings-and-output-profiles).

The job cache is in `<output>\jpeg_ai`. It is reusable for interrupted runs;
frame contents and target bitrates identify jobs. Use a new output directory
when changing the JPEG AI software, Docker image or codec profile, since the
cache does not identify their versions. To resume, pass the existing run
directory with `--output`; `--run` always creates a new run.

Parallel jobs use separate bitrate-matcher scratch files because the reference
encoder deletes and rewrites them. If a job fails, its `.enc.log` or `.dec.log`
remains beside its output. Repeating the same command retries unfinished jobs
without recompressing completed ones.

To classify an existing run's reconstructions with another cloud model, keep
the same images and targets, then pass the first run's cache with
`--jpeg-ai-cache`. This avoids encoding again:

```powershell
python experiments\5_Jpeg_AI_Compression_VS_Accuracy_Laptop\run_comparison.py `
  --settings experiments\settings\imagewoof_convnext_tiny.json `
  --output experiments\5_Jpeg_AI_Compression_VS_Accuracy_Laptop\output\imagewoof_convnext_tiny\full_val_under1 `
  --jpeg-ai-cache experiments\5_Jpeg_AI_Compression_VS_Accuracy_Laptop\output\imagewoof\full_val_under1\jpeg_ai `
  --jpeg-ai-bpp 0.05 0.08 ...
```

## Output

The CSV and prediction records have the same base fields as Experiment 3:

- `metrics.csv`: one `cloud` row per bitrate, with `Variant`, `Model`,
  `Quality`, accuracy and Wilson confidence interval, per-class accuracy,
  encoded size and fragment statistics. `MeanBpp` is the achieved mean encoded
  size times eight divided by 224 x 224 pixels. `Quality` is **target bpp**, not a
  jpge quality number. `MeanPSNR` and `MeanSSIM` compare the decoded
  reconstruction with the receiver's RGB frame, as in Experiment 3. There are no edge-comparison columns.
- `results\jpegai_bpp<N>.json`: one record per image with `image`,
  `true_label`, `prediction`, `scores`, `size_bytes`, `psnr` and `ssim`. `<N>` is the target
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
python -m pytest experiments\5_Jpeg_AI_Compression_VS_Accuracy_Laptop\tests -q
```
