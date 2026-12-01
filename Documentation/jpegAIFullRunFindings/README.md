# Full ImageWoof JPEG AI comparison

## Scope and outputs

The full validation set contains 3,929 images across all 10 ImageWoof classes.
Each image is converted to the same 224 x 224 RGB565 frame for every arm:

- Edge classification of the uncompressed frame (desktop TFLite emulation,
  not a new on-device measurement).
- Software jpge JPEG at Experiment 3's 20 quality settings, followed by cloud
  classification.
- JPEG AI Simple profile at 18 target bitrates, followed by cloud classification.
  JPEG AI runs on the desktop CPU, not on the ESP32-S3.

The cloud classifiers are ImageNet-pretrained ResNet50 and ConvNeXtTiny, with
outputs restricted to the 10 ImageWoof classes. This is a closed-set benchmark;
these results should not be interpreted as accuracy on an unrelated dataset.

The completed ResNet50 comparison is in [resnet50](resnet50):

- [Accuracy, achieved bitrate <= 1 bpp](resnet50/under_1bpp/accuracy_vs_bpp.png).
- [Fidelity, achieved bitrate <= 1 bpp](resnet50/under_1bpp/fidelity_vs_bpp.png).
- [Full-range accuracy](resnet50/accuracy_vs_bpp.png) and
  [full-range fidelity](resnet50/fidelity_vs_bpp.png).
- [Combined metrics](resnet50/metrics.csv),
  [paired statistics](resnet50/paired_statistics.csv),
  [comparison metadata](resnet50/metadata.json), and
  [JPEG AI metadata](resnet50/jpeg_ai_metadata.json).

The [ConvNeXtTiny comparison](convnext_tiny) reuses the same 70,722 cached
reconstructions rather than encoding again:

- [Accuracy, achieved bitrate <= 1 bpp](convnext_tiny/under_1bpp/accuracy_vs_bpp.png).
- [Fidelity, achieved bitrate <= 1 bpp](convnext_tiny/under_1bpp/fidelity_vs_bpp.png).
- [Full-range accuracy](convnext_tiny/accuracy_vs_bpp.png) and
  [full-range fidelity](convnext_tiny/fidelity_vs_bpp.png).
- [Combined metrics](convnext_tiny/metrics.csv),
  [paired statistics](convnext_tiny/paired_statistics.csv),
  [comparison metadata](convnext_tiny/metadata.json), and
  [JPEG AI metadata](convnext_tiny/jpeg_ai_metadata.json).

## Bitrate settings

JPEG AI targets match the rounded full-set mean JPEG bitrates from Experiment 3:

| jpge quality | JPEG AI target (bpp) |
|---:|---:|
| 40 | 0.93 |
| 30 | 0.79 |
| 20 | 0.63 |
| 15 | 0.54 |
| 10 | 0.44 |
| 9 | 0.41 |
| 8 | 0.39 |
| 7 | 0.37 |
| 6 | 0.34 |
| 5 | 0.32 |
| 4 | 0.30 |
| 3 | 0.27 |
| 2 | 0.26 |

Additional targets are 0.20, 0.16, 0.12, 0.08 and 0.05 bpp, below the mean
bitrate of jpge q2. The mapping above is the experimental design, not an
assertion that achieved sizes match exactly.

Graphs use **achieved mean bpp = mean encoded bytes x 8 / (224 x 224)**, never
the requested target. All 18 JPEG AI settings achieve mean rates below 1 bpp;
individual images may exceed it. The raw RGB565 frame is 100,352 bytes, or
16 bpp. Sizes describe codec payloads, not radio framing overhead.

## Selected ResNet50 results

These are nearby rates, not exactly equal bitrate pairs:

| Codec setting | Achieved mean bpp | Top-1 accuracy | Mean PSNR (dB) | Mean SSIM |
|---|---:|---:|---:|---:|
| jpge q2 | 0.2621 | 25.96% | 21.51 | 0.5192 |
| JPEG AI target 0.26 | 0.2780 | 88.32% | 29.52 | 0.8273 |
| jpge q10 | 0.4355 | 86.00% | 26.75 | 0.7445 |
| JPEG AI target 0.44 | 0.4488 | 93.05% | 31.31 | 0.8711 |
| jpge q40 | 0.9342 | 94.99% | 31.04 | 0.8811 |
| JPEG AI target 0.93 | 0.9530 | 95.80% | 34.61 | 0.9246 |

Uncompressed ResNet50 accuracy is 97.10%. Edge baselines are 73.43%
(custom CNN), 88.80% (MobileNetV2-0.50), and 90.79% (MobileNetV4-small).
The JPEG AI advantage is especially large at low rates in this benchmark.
It does not establish that JPEG AI encoding is feasible on the ESP32-S3.

## Selected ConvNeXtTiny results

These settings are at nearby, not identical, achieved bitrates. Fidelity is
the same as above because both classifiers use the same reconstructed images.

| Codec setting | Achieved mean bpp | Top-1 accuracy |
|---|---:|---:|
| jpge q2 | 0.2621 | 53.12% |
| JPEG AI target 0.26 | 0.2780 | 86.99% |
| jpge q10 | 0.4355 | 91.30% |
| JPEG AI target 0.44 | 0.4488 | 92.14% |
| jpge q40 | 0.9342 | 96.33% |
| JPEG AI target 0.93 | 0.9530 | 96.18% |

Uncompressed ConvNeXtTiny accuracy is 97.99%.

## Fidelity and statistics

Both codecs are compared with the same receiver RGB frame: RGB565 channels
expanded to 8 bits with `value * 255 // channel_max`. JPEG AI encodes that RGB
image; jpge consumes the RGB565 bytes using its own channel expansion.

- PSNR is `10 * log10(255^2 / MSE)` over RGB samples. The reported mean is
  the mean of finite per-image PSNR values, not PSNR of pooled MSE.
  An identical image has infinite PSNR (stored as JSON `null`).
- SSIM uses an 11 x 11 Gaussian window, sigma 1.5, reflected boundaries, and
  averages the spatial scores over RGB channels. An identical image has SSIM 1.
- The raw frame's fidelity reference is marked in green; it is off-axis in
  the <= 1 bpp figures.
- Shaded accuracy intervals are Wilson intervals. Paired statistics use exact
  McNemar tests on the same images, without multiple-comparison correction.
  Each combined comparison contains all 3,929 images in all 42 variants.

## Execution and reproducibility

The CPU Docker encoder used 16 parallel, single-threaded jobs. The run was
paused and resumed across November 26-27, 2026; elapsed wall time therefore
includes interruptions and is not an encoding-speed benchmark. One job hit a
shared bitrate-matcher file race. The batch driver now isolates that scratch
file per job; the failed job was recovered without recompressing completed jobs.
All 70,722 jobs have non-empty metadata, bitstream and reconstruction files.

The underlying runs are under:

- `experiments/3_Jpge_Edge_VS_Cloud_Accuracy/experiments/<profile>/full_val_fidelity`
- `experiments/4_Jpeg_AI_Compression_VS_Accuracy_Laptop/output/<profile>/full_val_under1`
- `experiments/compare_experiments/output/<profile>/full_val_under1`

Profiles are `imagewoof` (ResNet50) and `imagewoof_convnext_tiny`. The second
JPEG AI run uses the first profile's `jpeg_ai` cache. Settings snapshots and
metadata accompany the comparisons; the large codec cache is not duplicated here.
