# TODO

Research plan and preliminary results: [Documentation/thesis_research_structure.md](Documentation/thesis_research_structure.md).

Edge model candidates (int8, full 3,929-image ImageWoof holdout, RGB565 224×224):

| Model | int8 holdout | Flash | MACs | Artifacts |
|---|---|---|---|---|
| Custom CNN (from scratch) | 73.4% | 70 KB | 129 M | `ImageWoofTraining/gen/imagewoof_model_custom_rgb565_224.tflite` |
| MobileNetV2-0.5 (deployed) | 88.8% | 1.0 MB | 96 M | `ImageWoofTraining/gen/mnv2_050/` |
| MobileNetV4-conv-small | 90.8% | 2.9 MB | 185 M | `ImageWoofTraining/gen/mnv4_small/` |

On-device (MobileNetV2-0.5, 160 MHz, arena in PSRAM, 50 images): 44/50 correct, preprocess 325 ms, invoke 1,777 ms.

## 1. Update graphs from earlier experiments with edge inference lines

- [x] Add one horizontal edge-accuracy line per model (custom CNN, MobileNetV2-0.5, MobileNetV4-small) instead of the single "Edge int8 CNN" line.
  - [x] `experiments/compression_experiment_3/plot_results.py` (currently one `axhline` for the edge model).
  - [x] `experiments/compression_experiment_2/plot_comparison.py`.
  - [x] `experiments/compression_experiment_1/plot_comparison.py`.
- [x] Make `run_experiment.py` (exp. 3) accept several edge models (e.g. `--edge-model name=path.tflite` repeated) so each gets its own accuracy row and CI.
- [x] Re-run experiment 3 (~25 min per model) and regenerate the figures.
- [x] Update the edge/cloud crossover quality factor in `thesis_research_structure.md` for each model.

## 2. Experiment: inference time vs. accuracy on device

- [ ] Flash each model in turn (custom CNN, MobileNetV2-0.5, MobileNetV4-small) and run the same fixed holdout subset (≥ 50 images, 5 per class, fixed seed) via the USB CDC upload port (COM8) while reading the log port (COM9).
  - Tooling is ready (not yet run on hardware): flash `firmware/edge/apps/usb_infer` with `-DUSB_INFER_MODEL=<model>` and run Experiment 3 or `jpeg_ai_comparison/run_comparison.py` with `--edge-device <protocol COM port>`. The board returns the scores and the `preprocess_us` / `invoke_us` timings in the reply, so no log parsing is needed; the arena use is still on the log port at boot.
  - Check that the board's accuracy matches the desktop emulation.
- [ ] Sweep CPU frequency (160 vs. 240 MHz, `CONFIG_ESP32S3_DEFAULT_CPU_FREQ_MHZ`).
- [ ] Optionally compare tensor arena in PSRAM vs. internal RAM where it fits.
- [ ] Turn the ad-hoc benchmark script into `laptop/tools/edge_benchmark/` (CSV output + plot of accuracy vs. latency, Pareto front).
- [ ] Report: accuracy (with Wilson CI from the full offline holdout), latency mean/SD, flash size, arena size, MACs per model.

## 3. Update the report section "Recognition Accuracy under Image Compression"

- [ ] Replace the single custom-CNN edge baseline with the three edge models and the regenerated figures from item 1.
- [ ] Update the crossover discussion (preliminary: q7–q6 ≈ 2.2 kB for the custom CNN → between q15 and q10 ≈ 3.4–2.7 kB for MobileNetV2-0.5).
- [ ] Add the ImageNet-overlap caveat: the pretrained backbones and ResNet-50 have seen most ImageWoof holdout images during pretraining; the custom CNN is the leakage-free baseline.
- [ ] Mention the int8 export fixes that affect reproducibility (sum×1/N global pooling, quantized residual adds, pinned export stack).

## 4. Report methodology section

### 4a. Models
- [ ] Cloud: ImageNet ResNet-50 (Keras), 224×224, restricted to the 10 ImageWoof classes.
- [ ] Edge: custom CNN vs. ImageNet-pretrained MobileNetV2-0.5 / MobileNetV4-small (timm), fine-tuned with ResNet-50 distillation (weight 0.2), RGB565 input, normalization folded into the stem.
- [ ] Quantization: PT2E int8 static quantization, calibration set, TFLite Micro op set, ESP-NN kernels.
- [ ] Device constraints: XIAO ESP32-S3 Sense (8 MB flash, 8 MB PSRAM, 6 MB app partition), arena size, latency.

### 4b. Power consumption: inference time vs. radio time-on-air
- [ ] Energy per decision for edge: `E_edge = P_active × (t_preprocess + t_invoke) + E_tx(result packet)`.
- [ ] Energy per decision for offload: `E_offload = P_encode × t_jpeg + Σ P_tx × ToA(fragment)` per SF and JPEG quality, plus duty-cycle waiting time (EU868, 1%/10% sub-bands).
- [ ] Measure current with a power profiler (idle, inference, LoRa TX at the configured power) rather than relying only on datasheet values; state which values are measured vs. datasheet.
- [ ] Use the LoRa time-on-air formula (SF, BW 125 kHz, CR 4/5, header, CRC, LDRO) for each fragment size.

### 4c. Experimental setup
- [ ] Hardware: XIAO ESP32-S3 Sense + RFM96W LoRa, gateway/receiver, laptop/cloud stack (Docker, Postgres).
- [ ] Dataset: ImageWoof 320 holdout (3,929 images), 320×240 RGB565 frames made by cover-resize + centre crop (same as the camera).
- [ ] Pipelines: matched-frame offline experiment (exp. 3) and on-device runs via USB CDC upload.
- [ ] Metrics and statistics: top-1 accuracy with 95% Wilson CI, per-class accuracy, latency mean/SD, energy per decision, bytes on air.
- [ ] Firmware/build details: ESP-IDF v6.1-rc1, CPU frequency, flashing procedure.

## 5. JPEG AI comparison (`experiments/jpeg_ai_comparison`)

- [x] Feasibility note (`experiments/jpeg_ai_feasibility/findings.md`): the encoder does not fit the ESP32-S3.
- [x] Laptop-emulated three-arm proof of concept (100 images): on-device raw, jpge qualities, JPEG AI at matched and fixed bitrates; accuracy, bytes, LoRa time-on-air, PSNR/SSIM.
- [ ] Re-run with `--edge-device` once the board has been flashed (see item 2).
- [ ] Scale up the image count (`--num-images`; JPEG AI takes about 8 s per image for all variants with 10 processes, so the full holdout is about 9 h) and decide whether to report JPEG AI as a bound on what learned compression could save, since it cannot run on the device.
- [ ] Add the JPEG AI curve to the report section from item 3.
