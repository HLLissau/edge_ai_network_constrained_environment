# JPEG AI comparison

## Purpose

This experiment compares three ways of getting an ImageWoof frame classified,
by accuracy, bytes sent over LoRa and LoRa time-on-air:

| Arm | What the device does | What is sent | Classified by |
| --- | --- | --- | --- |
| 1 `1_edge_raw` | Runs the int8 model on the raw RGB565 frame | One result packet (about 27 B) | The edge model |
| 2 `2_cloud_jpeg` | Compresses the frame with JPEG (`jpge`) at several qualities | The JPEG | ResNet-50 in the cloud |
| 3 `3_cloud_jpeg_ai` | Compresses the frame with JPEG AI | The JPEG AI bitstream | ResNet-50 in the cloud |

`ref_cloud_raw` is the uncompressed cloud reference. All arms use the same
224×224 big-endian RGB565 frame as [Experiment 3](../compression_experiment_3/README.md).

JPEG AI is a learned codec (JPEG AI reference software, Simple profile). It
cannot run on the ESP32-S3, so **arm 3 runs on the laptop**, in Docker on the
CPU. It shows what a hypothetical device-side JPEG AI encoder would transmit,
not a system that can be built on this board. See
[../jpeg_ai_feasibility/findings.md](../jpeg_ai_feasibility/findings.md) for why.

The firmware for this experiment, [`firmware/edge/apps/usb_infer`](../../firmware/edge/apps/usb_infer/README.md),
is only used for arm 1. It has no camera, JPEG or LoRa code: it receives a frame
over USB, runs the model and returns the scores. Arms 2 and 3 involve no device
firmware inference at all; the frames are encoded on the laptop.

## What is compared

- **Arm 2** uses jpge qualities 50, 30, 20, 15, 10, 7, 5 and 3 (`--qualities`).
- **Arm 3, matched**: for every image and every jpge quality, JPEG AI is asked
  for the same number of bytes that jpge produced for that image
  (`jpegai_q<quality>`). This is a paired comparison, so the McNemar test uses
  the same images on both sides.
- **Arm 3, fixed rate**: JPEG AI at 0.04, 0.08 and 0.16 bits per pixel
  (`jpegai_bpp<target>`, about 250 B, 500 B and 1 kB per frame). These are below
  what jpge can reach (about 1.6 KB). Change them with `--jpeg-ai-bpp`.
- **Arm 1** runs every `--edge-model`, once per model.

Metrics per variant: accuracy with a 95 % Wilson interval, McNemar p-value
against each edge model, mean bytes, LoRa time-on-air at SF7 and SF12, PSNR and
SSIM against the received frame, and for JPEG AI the encode and decode time.

## Setup

Needs the shared Python 3.12 environment, git, git-lfs and Docker Desktop
(about 4 GB of RAM for 10 parallel JPEG AI processes and about 16 GB of disk for
the Docker image and model weights).

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -r experiments/jpeg_ai_comparison/requirements.txt
powershell -ExecutionPolicy Bypass -File experiments\jpeg_ai_comparison\setup_jpeg_ai.ps1
```

`setup_jpeg_ai.ps1` clones the reference software at the pinned commit into
`third_party/` (git-ignored), downloads its model weights through Git LFS and
pulls `diveraak/jpeg_ai:latest`. The first run also builds the entropy-coding
libraries inside the container (`JpegAiCodec.prepare`).

## How to run

Arm 1 as a desktop TFLite emulation (no board needed). The default is a
class-stratified 100-image subset (10 per class), which takes about 20 to 30
minutes on a 16-core laptop (about 15 minutes of that is JPEG AI):

```powershell
python experiments/jpeg_ai_comparison/run_comparison.py `
  --edge-model custom-cnn=ImageWoofTraining/gen/imagewoof_model_custom_rgb565_224.tflite `
  --edge-config custom-cnn=ImageWoofTraining/gen/export_config_rgb565_224.json `
  --edge-model mnv2-0.5=ImageWoofTraining/gen/mnv2_050/imagewoof_model.tflite `
  --edge-model mnv4-small=ImageWoofTraining/gen/mnv4_small/imagewoof_model.tflite `
  --jpeg-ai-parallel 10 --output experiments/jpeg_ai_comparison/output/poc_100
```

Useful options: `--num-images N` (stratified subset size), `--skip-jpeg-ai`
(arms 1 and 2 only), `--jpeg-ai-parallel N` (about 1 core and 0.4 GB per process;
default 8) and `--all-images` (the whole 3,929-image holdout; JPEG AI then needs about
9 hours and several GB of RAM, because all reconstructions are held in memory).
JPEG AI jobs are cached in `<output>/jpeg_ai/`, so an interrupted run resumes;
delete that folder to force a rerun.

### Arm 1 on the real board

Flash `usb_infer` with one model, then run with `--edge-device`. The board
exposes two COM ports; the protocol is on CDC port 1 and the other one is the
log (COM8 is an example):

```powershell
cd firmware\edge\apps\usb_infer
idf.py --preset usb_infer "-DUSB_INFER_MODEL=C:/DTU/Masters/ImageWoofTraining/gen/mnv4_small/imagewoof_model.tflite" build
idf.py --preset usb_infer -p COM7 flash
cd ..\..\..\..
python experiments/jpeg_ai_comparison/run_comparison.py `
  --edge-model mnv4-small=ImageWoofTraining/gen/mnv4_small/imagewoof_model.tflite `
  --edge-device COM8 --output experiments/jpeg_ai_comparison/output/device_mnv4
```

The board holds one model per flash, so repeat for each model and run separately
(the client checks the model size and CRC and tells you which model to flash).
`Backend` is `device` for these rows and `desktop_emulation` otherwise; device
rows also report the board's `MeanPreprocessMs` and `MeanInvokeMs`. The device
path has not been run on hardware yet.

## Output

In the output folder:

- `metrics.csv`: one row per variant. Columns include `Arm`, `Codec`, `Setting`,
  `Accuracy` with `AccuracyCI95Low/High`, `MeanBytes`, `MeanAirtimeSF7_s`,
  `MeanAirtimeSF12_s` (and `MeanDutyCycleSF7_s` / `SF12_s`, the wall-clock time
  at a 9 % duty cycle), `MeanPSNR`, `MeanSSIM`, `McNemarPValueVs_<edge>` with
  `OnlyCloudCorrectVs_<edge>` / `OnlyEdgeCorrectVs_<edge>`, and for JPEG AI
  `MeanEncodeS`, `MeanDecodeS`, `TargetBpp`, `MatchedJpgeVariant`,
  `MeanSizeRatioToJpge` and the paired `PairedOnlyJpegAiCorrect` /
  `PairedOnlyJpegCorrect` / `PairedMcNemarPValue`.
- `results/*.json`: per-image predictions, bytes, PSNR and SSIM per variant.
- `metadata.json`: dataset subset, model hashes, JPEG AI settings (reference
  software commit, Docker image ID, profile), LoRa parameters and the caveats.
- `accuracy_vs_bytes.png`, `accuracy_vs_airtime.png`, `fidelity_vs_bytes.png`.
  Redraw them with `python experiments/jpeg_ai_comparison/plot_jpeg_ai.py --output <dir>`.

Tests: `python -m pytest experiments/jpeg_ai_comparison/tests -q`.

## Results

A 100-image run (10 per class, `output/poc_100`, three edge models emulated on the
desktop, ResNet-50 cloud, 1,100 JPEG AI jobs). Time on air is for the image-data
fragments only. Intervals are 95 % Wilson intervals. The subset reproduces the
Experiment 3 full-holdout numbers closely (for example jpge q5 60 % here against
58.5 % there), but it is small.

| Variant | Bytes | Accuracy (95 % CI) | ToA SF7 | ToA SF12 | PSNR / SSIM |
| --- | ---: | --- | ---: | ---: | --- |
| Edge custom CNN (raw frame) | 26 | 78 % (69–85) | 0.016 s | 0.37 s | |
| Edge MobileNetV2-0.5 | 27 | 90 % (83–95) | 0.016 s | 0.37 s | |
| Edge MobileNetV4-small | 27 | 91 % (84–95) | 0.016 s | 0.37 s | |
| Cloud, raw frame | 100,352 | 92 % (85–96) | 41.1 s | 792.8 s | |
| jpge q50 | 6,773 | 93 % (86–97) | 2.78 s | 53.6 s | 31.4 / 0.891 |
| jpge q10 | 2,738 | 83 % (75–89) | 1.13 s | 21.8 s | 26.6 / 0.737 |
| jpge q5 | 2,003 | 60 % (50–69) | 0.83 s | 15.9 s | 23.9 / 0.626 |
| jpge q3 | 1,717 | 27 % (19–36) | 0.71 s | 13.7 s | 21.8 / 0.538 |
| JPEG AI matched to q50 | 7,155 | 93 % (86–97) | 2.94 s | 56.6 s | 35.0 / 0.935 |
| JPEG AI matched to q10 | 2,791 | 92 % (85–96) | 1.15 s | 22.2 s | 30.8 / 0.868 |
| JPEG AI matched to q5 | 2,131 | 89 % (81–94) | 0.88 s | 16.9 s | 29.9 / 0.844 |
| JPEG AI matched to q3 | 1,845 | 90 % (83–95) | 0.76 s | 14.7 s | 29.4 / 0.829 |
| JPEG AI 0.16 bpp | 1,037 | 76 % (67–83) | 0.43 s | 8.3 s | 27.6 / 0.758 |
| JPEG AI 0.08 bpp | 565 | 72 % (63–80) | 0.24 s | 4.6 s | 25.8 / 0.695 |
| JPEG AI 0.04 bpp | 317 | 45 % (36–55) | 0.14 s | 2.7 s | 23.9 / 0.618 |

What the run shows:

- **JPEG AI against jpge at the same size.** From q50 to q15 there is no
  detectable accuracy difference (paired McNemar p ≥ 0.34). From q10 down, JPEG AI
  is better: p = 0.049 at q10, 0.004 at q7 and below 0.001 at q5 and q3. At about
  1.8 KB (matched to q3; JPEG AI produced 1.075× jpge's bytes there) it keeps 90 %
  where jpge falls to 27 %. PSNR is 3.6 to 7.6 dB higher at matched size.
- **Below jpge's floor.** jpge cannot go under about 1.6 KB (q2). JPEG AI still
  reaches 76 % at 1.0 KB and 72 % at 565 B, similar to the custom CNN but
  significantly below the two MobileNets (p < 0.01).
- **Against on-device inference.** No size-matched JPEG AI variant differs
  significantly from the MobileNet edge models (p ≥ 0.37; with 100 images, small
  differences cannot be excluded), but each costs at least 40×
  the airtime of the 27 B result packet. The cheapest of them (1.8 KB) needs 0.76 s
  against 0.016 s at SF7 and 14.7 s against 0.37 s at SF12. Sending the result is the
  cheapest option by far; JPEG AI moves the cloud-inference curve to smaller sizes
  than jpge allows.
- **Cost on the laptop.** JPEG AI encode took 1.3 to 1.7 s per frame and decode 0.14
  to 0.22 s on one CPU thread in the container. Only one job's timing was invalid
  (the reference software times with the wall clock, which stepped backwards once);
  it is excluded from the means and counted in `metadata.json`.

The p-values are not corrected for multiple comparisons.

## Limitations

- ResNet-50 was trained on ImageNet and most ImageWoof images come from its
  training set, so its accuracy may be optimistic (see Experiment 3).
- Arm 3 is laptop-emulated. The JPEG AI encoder took 1 to 2 s per frame on this
  laptop's CPU and its models are about 1 GB, far beyond the ESP32-S3.
- Time-on-air is the modelled airtime of the data fragments only (BW 500 kHz,
  CR 4/5, 244 B per fragment, 11 B header, as in `firmware/common/lora_profile`).
  The handshake, ACKs and retransmissions are excluded. Wall-clock time applies a
  9 % duty cycle.
- JPEG AI rate control only approximates the requested size: expect about ±10 %
  at moderate rates and 1.1 to 1.5× at the lowest rates. Tables and plots use the
  achieved bytes.
- A 100-image subset gives wide confidence intervals; read the intervals and the
  paired p-values rather than the point accuracies.
- JPEG AI runs in the Docker Hub image `diveraak/jpeg_ai`, not a fresh build of the
  repository's Dockerfile, with the repository mounted and its entropy coders rebuilt.
- PSNR and SSIM are computed in `image_metrics.py` (SSIM: 11×11 Gaussian window,
  σ 1.5, averaged over the colour channels) and are only used to compare the codecs
  with each other.
