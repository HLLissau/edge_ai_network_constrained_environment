# Thesis Research Structure: Edge vs. Offloaded Inference

Working reference for the thesis *Embedded AI in constrained communication
environment*. It defines the research questions, cost model and experiment plan
used to compare on-device inference with offloading images over LoRa.

## 1. Research Questions

**Main question:** Under a duty-cycle-constrained LoRa link, when should image
recognition run on the edge device, and when should it be offloaded to a larger
remote model, considering accuracy, latency and energy?

| RQ | Question | Status |
|---|---|---|
| RQ1 Accuracy | How does compression affect remote-model accuracy compared with local inference on the uncompressed image? | Done (E1) |
| RQ2 Latency | What is the time to result for each placement and configuration? | Image transfer done (E2); other terms missing |
| RQ3 Energy | What does each result cost the edge device in energy? | Missing |
| RQ4 Synthesis | Which configurations dominate, and where are the break-even points? | Depends on RQ1–RQ3 |

Also consider **capacity** (results per hour under the duty cycle) as a separate
constraint, not only a consequence of latency.

## 2. Alternatives

- **A. Local inference:** capture → preprocess → on-device inference → send one result packet.
- **B. Offload at JPEG quality q:** capture → JPEG encode → fragmented LoRa transfer → backhaul → remote inference.
- **C. Hybrid (optional/future work):** infer locally; offload only when local confidence is low.

## 3. Cost Model

Decide where the result is needed. If at the gateway/cloud, there is no return
trip; if back at the edge, add `T_return`.

**Latency**

```text
T_A       = T_cap + T_pre + T_inf,edge + T_tx,result
T_B(q,SF) = T_cap + T_enc(q) + T_tx(S_q, SF) + T_backhaul + T_inf,cloud (+ T_return)
```

**Edge energy** (system boundary: edge device only)

```text
E = sum over states of P_state * t_state
```

States: capture, compute (inference or JPEG encoding), radio TX, radio RX
(listening for ACKs), and waiting during duty pacing. Duty waits can dominate
energy unless the device sleeps during them; report this as a design factor.

**Accuracy:** top-1 on the holdout set; local on uncompressed images, remote at
each quality. Report worst-class accuracy alongside the mean.

**Capacity**

```text
results/hour <= D * 3600 / (sum of airtime per result)
```

A local result is one short packet. An offloaded image needs
`ceil(S_q / 244)` fragments plus receiver ACKs (receiver duty budget is separate).

## 4. Variables

| Type | Variables |
|---|---|
| Independent | Placement (A/B); JPEG quality, analysed as **encoded bytes**; SF7 vs SF12 |
| Controlled | BW, CR, transmit power, 9% duty pacing, resolution, models |
| Dependent | Accuracy, time to result, edge energy per result, results per hour |

## 5. Experiments

| Exp. | Measures | Status | Gap / action |
|---|---|---|---|
| E1 | Accuracy vs compression (remote vs local) | Done | Record encoder and resolution; link to other experiments by bytes |
| E2 | Image-transfer latency `T_tx(S, SF)` | Done (single runs) | Repeat for variance |
| E3 | Edge compute: `T_pre`, `T_inf,edge`, `T_enc(q)` | Missing | Timestamp on ESP32-S3 with `esp_timer` |
| E4 | Result-packet delivery `T_tx,result` | Missing | Quick to measure; see airtime estimate below |
| E5 | Edge energy per phase | Missing | Power analyser or shunt; integrate per phase |
| E6 | `T_backhaul`, `T_inf,cloud` | Missing | Measure, or argue negligible vs LoRa transfer |

## 6. Linking Experiments: Use Bytes, Not Quality

E1 and E2 use different JPEG encoders (Pillow vs firmware) and different images,
so **encoded size is the shared variable**. Equal quality numbers do not imply
equal size or distortion. E2 supports a fragment-based latency model:

```text
N = ceil(S / 244)
T_tx(S) ≈ (N - 1) * T_air / D + T_air + overhead
```

Full-fragment period `T_air / D`: about 1.11 s at SF7 and 21.41 s at SF12
(consistent with E2; e.g. 6 fragments at SF12 took about 110 s). Use this to
predict transfer latency for E1's mean byte sizes and validate against E2.

Strongest link: transmit a fixed subset of holdout images over LoRa so accuracy,
size and latency come from the same inputs.

## 7. Synthesis

- Per-configuration table: placement × quality × SF → accuracy, latency, energy, results/hour.
- Pareto analysis: accuracy vs latency and accuracy vs energy; identify non-dominated configurations.
- Break-even statements, e.g. "offloading improves accuracy only down to quality 6, and at that quality costs X s and Y mJ more than a local result."
- Sensitivity to SF, duty cycle and sleeping during waits.

## 8. Validity Checklist

- Repeated runs; report spread, not single observations.
- Same inputs across experiments where possible.
- Treat the remote model as a proxy unless a real cloud path is measured.
- Confirm desktop TFLite accuracy matches on-device inference.
- Define every timing boundary explicitly.
- Fix the energy system boundary.

## 9. Thesis Chapter Outline

1. Background: LoRa constraints, edge AI, offloading.
2. Method: alternatives, cost model, metrics (sections 2–4).
3. Experiments E1–E6, each with purpose, setup and results.
4. Synthesis: combined table, Pareto analysis, break-even points.
5. Discussion and limitations.
6. Conclusion.

## 10. Current Results and Facts

### E1 – Accuracy (ImageWoof holdout, 3,929 images)

- Local model: int8 TFLite, **71.88%** on original images
  ([local metrics](../data/legacy_Jpeg_Compression_VS_Accuracy_Edge_Model/imagewoof/jpeg_degradation/metrics.csv),
  not tracked by Git).
  Note: these saved results are from the 320×240-input model; current `main`
  documents a 224×224 model.
- Remote proxy: ImageNet ResNet-50 restricted to the 10 classes, run locally
  ([metrics](../experiments/2_Jpeg_Compression_VS_Accuracy_Laptop/experiments/jpeg_degradation/metrics.csv)).
  Quality 6: **77.70%**; quality 5: **69.81%**.
- Crossover against the local uncompressed baseline lies between qualities 6 and 5.
  Pillow encoder, `optimize=True`; mean quality-6 size is about 3,132 bytes.
- Paired McNemar tests (remote at quality q vs local on originals, same 3,929
  images): q6 remote better (725 vs 496 discordant, p = 6.8e-11); q5 local better
  (603 vs 684, p = 0.026).
- Class level: local mean-class 71.17%, worst 57.14%. Remote at q6: mean-class
  78.09%, worst 58.37% (Beagle); at q5: 70.55%, worst 51.44% (Beagle).
- **ImageNet overlap:** 3,767 of 3,929 holdout images use ImageNet training-set
  file names, so the ImageNet-pretrained ResNet-50 has likely seen them. On the
  162 `ILSVRC2012_val_*` images: original 92.59%, q6 79.63%, q5 67.90% (crossover
  unchanged; small n). Remote absolute accuracy is therefore optimistic.
- Compression is applied to the full ImageWoof-320 images (shorter side 320 px);
  ResNet-50 then stretches to 224×224, and the local model center-crops 320×240.
  Encoded sizes are larger than for 224×224 frames. Qualities 95–80 are larger
  than the source files (mean 25,809 B) because the sources are already JPEG.
- Accuracy was evaluated with desktop TensorFlow/TFLite, not on the ESP32-S3.

#### Comparability check (2026-10-29)

Deployed firmware model = `gen/imagewoof_model_distill02_224.tflite`
(SHA-256 `b7b6652e…`, matches `models.c`). The saved E1 local results used the
older `imagewoof_model_before_distillation_320x240.tflite` (`c1d15ace…`).
Measured on the original holdout (3,929 images; `ILSVRC2012_val` subset n = 162):

| Configuration | All | ILSVRC val subset |
|---|---|---|
| Local, deployed 224×224 int8, RGB | 74.12% | 80.25% |
| Local, deployed 224×224 int8, RGB565 | 73.73% | 77.78% |
| Local, deployed, PyTorch float (training log) | 74.45% | – |
| Remote ResNet-50, stretch to 224×224 (as in E1) | 95.50% | 92.59% |
| Remote ResNet-50, cover-resize + centre-crop 224×224 | 97.15% | 92.59% |
| Remote ResNet-50, centre-crop 224×224, RGB565 | 97.17% | 92.59% |

Pipeline facts relevant for a fair comparison:

- Same 10 classes, same label order, same holdout (official ImageWoof `val`);
  remote output restricted to the 10 ImageNet indices.
- Student: trained on ImageWoof `train` with a 10% internal split for checkpoint
  selection; distillation targets come from ResNet-50 on `train` only.
- Student, distillation teacher and firmware all use cover-resize + centre-crop
  224×224; E1 remote evaluation instead stretches the full image (aspect ratio lost).
- E1 compresses the full ImageWoof-320 image, not the 224×224 frame that the
  device transmits, so E1 bytes do not match E2 bytes.
- Remaining inherent differences (state, do not remove): ImageNet training
  overlap of ResNet-50, float32 vs int8, model size and compute.
- Every model variant logs `reserved_accuracy` on the holdout; state that the
  deployed variant was selected on the internal validation split, or the holdout
  is no longer fully independent.
- On-device preprocessing (RGB565, non-antialiased bilinear resize) differs
  slightly from the Pillow path; `rgb565_upload` holdout files are stretched to
  320×240, unlike the laptop evaluation.

Recommended E1 protocol: centre-crop each holdout image to 224×224, apply RGB565
quantisation, JPEG-encode that frame per quality, and feed the decoded 224×224
image to both the deployed int8 model and ResNet-50. Report the ILSVRC val subset
as a sensitivity check.

#### Implemented matched-frame protocol (branch `accuracy-matched-frames`)

Decisions: frame = central square → 224×224 big-endian RGB565; edge model
retrained on RGB565-quantised frames; cloud JPEGs made with the firmware's
`jpge` encoder compiled for the host.

- `ImageWoofTraining/frames.py` defines the frame once; training, teacher
  targets, holdout export, TFLite calibration and experiment 3 all use it.
  `IMAGEWOOF_RGB565=true` (default) applies the RGB565 round trip with firmware
  bit replication; the teacher cache is invalidated when the setting changes.
- Fixed: RGB565 binaries (`save_rgb565_binary`, `upload_dataset_image.py`) were
  little-endian, so UART-uploaded holdout frames had swapped colour bytes on
  the device; now big-endian. The upload frame is cover-cropped to 320×240
  instead of stretched.
- `experiments/3_Jpge_Edge_VS_Cloud_Accuracy`: each edge int8 model on the RAW
  frame (`edge_<name>_raw`), ResNet-50 on the RAW frame as decoded by the
  laptop receiver (`cloud_raw`), and ResNet-50 on jpge JPEGs of the same
  frame, quality 100–2 (`cloud_q<Q>`). Bytes are the actual transmitted sizes,
  so E1 links to E2 through bytes/fragments. Metrics include a Wilson 95% CI
  for every edge and cloud accuracy, per-model paired McNemar comparisons,
  and the ILSVRC val subset.
- **Offline rerun completed (2026-11-02):** all three RGB565 int8 models were
  evaluated on the full 3,929-image holdout. Device flashing and on-device
  measurement remain in E2. The run is reproducible with repeated
  `--edge-model NAME=PATH` options; use `--edge-config NAME=PATH` for an export
  config that is not named `export_config.json` beside its model.

Full rerun (2026-11-02, matched RGB565 frames, firmware `jpge`, 244-byte
fragments):

| Variant | Accuracy (95% CI) | ILSVRC val | Mean bytes | Fragments |
|---|---|---|---|---|
| Cloud, RAW | 97.10% (96.53–97.58) | 92.6% | 100,352 | 412.0 |
| Cloud, q15 | 91.78% (90.88–92.60) | 88.9% | 3,373 | 14.3 |
| Cloud, q10 | 86.00% (84.88–87.05) | 85.2% | 2,732 | 11.7 |
| Cloud, q8 | 80.30% (79.03–81.51) | 78.4% | 2,442 | 10.5 |
| Cloud, q7 | 76.64% (75.29–77.93) | 72.2% | 2,301 | 9.9 |
| Cloud, q6 | 69.05% (67.59–70.48) | 66.0% | 2,153 | 9.3 |

Cloud remains above 95% through q50 (6,694 bytes). The full-holdout
cloud/edge accuracy crossovers are model-dependent:

- **Custom CNN (73.43%):** between q7 (76.64%, 2,301 bytes) and q6 (69.05%,
  2,153 bytes), about 9–10 fragments.
- **MobileNetV2-0.5 (88.80%):** between q15 (91.78%, 3,373 bytes) and q10
  (86.00%, 2,732 bytes), about 12–14 fragments.
- **MobileNetV4-conv-small (90.79%):** also between q15 and q10, with the
  same byte/fragment range. At q15, cloud is only 0.99 percentage points
  higher; the paired McNemar p-value is 0.0466.

For these crossover comparisons, discordant counts are listed as cloud-only
correct / edge-only correct: custom CNN at q7, 639/513 (p = 2.3e-4), and q6,
530/702 (p = 1.1e-6); MobileNetV2-0.5 at q15, 270/153 (p = 1.4e-8), and q10,
240/350 (p = 6.8e-6); MobileNetV4-conv-small at q15, 202/163 (p = 0.0466),
and q10, 174/362 (p = 3.3e-16).

On the 162-image ILSVRC validation subset, the crossovers shift to q8–q7 for
the custom CNN (78.4% vs. 72.2%), q95–q90 for MobileNetV2-0.5 (93.2% vs.
92.0%), and q20–q15 for MobileNetV4-conv-small (92.0% vs. 88.9%).

#### Edge model candidates (2026-11-02 rerun, matched RGB565 frames, int8, all 3,929 holdout images)

All students are distilled from ResNet-50 on RGB565 frames.
ImageNet-pretrained backbones are fine-tuned with timm (`IMAGEWOOF_ARCH`).

| Edge model | int8 holdout (95% CI) | Float | Worst class | Model size | MACs | TFLM arena |
|---|---|---|---|---|---|---|
| Custom CNN, from scratch | 73.43% (72.02–74.79) | 73.48% | 50.0% | 70 KB | 129 M | 1.52 MB |
| **MobileNetV2-0.5 (deployed)** | **88.80% (87.78–89.75)** | 90.30% | 78.1% | 1.0 MB | 96 M | 1.32 MB |
| MobileNetV4-conv-small | 90.79% (89.84–91.65) | 91.22% | 71.9% | 2.9 MB | 185 M | 0.93 MB |

- **Pretrained backbones and leakage:** they have seen most holdout images
  during ImageNet pretraining, as has the ResNet-50 cloud model. The
  from-scratch CNN has not, so it is the leakage-free edge baseline.
- **Quantization fixes:** the int8 export required two fixes.
  - Global pooling must be written as sum × 1/N; `MEAN` reused the conv's scale
    and collapsed the model to a single class.
  - Residual adds need explicit annotation; otherwise they run in float.
### E2 – Image-transfer latency

Results: [SF7](../laptop/results/sf7-crc-results.tex),
[SF12](../laptop/results/sf12-crc-results.tex).

- Settings: 433.92 MHz, BW 500 kHz, CR 4/5, preamble 8, explicit header, CRC on,
  LDRO off, configured PA_BOOST 2 dBm, 9% duty pacing per device, 244 image
  bytes per fragment (255-byte packet, 11-byte header), stop-and-wait ACKs,
  30 ms ACK guard, 5 s ACK timeout, 3 attempts.
- Metric: elapsed sender time from first data TX to final data ACK
  (includes duty waits; not RF airtime alone; not end-to-end latency).
- RAW (100,352 B, 412 fragments): 552.838 s at SF7, 9155.538 s at SF12 (≈16.6×).
- Smallest JPEG: 6.780 s at SF7, 109.678 s at SF12.
- Different frames per SF run, so JPEG sizes differ between runs; single runs only.

### Reference rates (BW 500 kHz, CR 4/5)

| SF | Nominal (bps) | 9% ceiling (bps) | 9% ceiling (B/s) | Full-packet airtime | Packet-aware 9% goodput |
|---|---:|---:|---:|---:|---:|
| 7 | 21,875 | 1,968.8 | 246.09 | 99.904 ms | 219.81 B/s |
| 12 | 1,171.9 | 105.5 | 13.18 | 1,927.168 ms | 11.39 B/s |

Whole-run goodput: 179.09 B/s at SF7 (72.8% of 9% ceiling) and 10.89 B/s at SF12
(82.6%). Use transfer duration as the primary metric; normalised goodput (%) is
a supporting efficiency metric.

### Result packet (local inference)

11-byte header + 1-byte label length + label + 2-byte confidence ≈ 14 + label
bytes (about 34 bytes for a 20-character label); fits in one packet. Estimated
airtime for 34 bytes: about 19 ms at SF7 and about 0.41 s at SF12. Not yet measured.
