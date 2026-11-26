# JPEG AI proof-of-concept findings

This collection contains plots and examples from two related 100-image
ImageWoof proof-of-concept runs. Both used the same ten images per class; the
examples below use the **same source image for every variant** of a class.
These are exploratory results, not a full-dataset evaluation.

The laptop cloud classifier was ImageNet ResNet-50, restricted to the ten
ImageWoof classes. JPEG AI used the reference software's Simple profile on a
laptop CPU in Docker, not on the ESP32-S3. The edge-model baselines are
desktop TFLite emulations, **not measurements on the device**, even where an
older graph title says "on-device inference".

## Graphs

The earlier `poc_100` run used eight JPEG qualities, JPEG AI targets based on
each individual JPEG's size, and three additional fixed JPEG AI targets:

- [Accuracy versus achieved bpp](graphs/poc_100/accuracy_vs_bpp.png)
- [Accuracy versus estimated LoRa time-on-air](graphs/poc_100/accuracy_vs_airtime.png)
- [Reconstruction fidelity versus achieved bpp](graphs/poc_100/fidelity_vs_bpp.png):
  PSNR and SSIM are measured against the uncompressed 16 bpp RGB565 frame,
  expanded to 8-bit RGB. That frame is the reference, so it is shown as a dotted
  line with SSIM = 1 and PSNR = ∞. The caption below the plot explains how to
  read both metrics.
- [Metrics](graphs/poc_100/metrics.csv) and [run metadata](graphs/poc_100/metadata.json)

The later `smoke_mean_100` run used 20 fixed JPEG AI targets derived from the
mean JPEG sizes in the full Experiment 3 dataset. Its comparison uses the 100
images common to all variants:

- [Accuracy versus achieved bpp](graphs/smoke_mean_100/accuracy_vs_bpp.png)
- [JPEG accuracy versus quality](graphs/smoke_mean_100/accuracy_vs_quality.png)
- [Combined metrics](graphs/smoke_mean_100/metrics.csv),
  [paired statistics](graphs/smoke_mean_100/paired_statistics.csv),
  [comparison metadata](graphs/smoke_mean_100/metadata.json) and
  [JPEG AI run metadata](graphs/smoke_mean_100/jpeg_ai_metadata.json)

For example, in the later comparison JPEG quality 3 reached 27% accuracy at
0.274 achieved bpp, while JPEG AI targeting 0.27 bpp reached 88% at 0.289
achieved bpp. At JPEG quality 50 and JPEG AI target 1.07 bpp, both reached 93%,
at 1.080 and 1.100 achieved bpp respectively. These are sample means, not
per-image byte matches. The 100-image sample is small, and the reported
pairwise p-values are not corrected for multiple comparisons. The LoRa
time-on-air estimates exclude handshakes, acknowledgements and retransmissions.

Size-based graphs were regenerated from the saved metrics using the updated
[plotting tool](../../experiments/compare_experiments/plot_results.py).
Their x-axis is `MeanBytes * 8 / (224 * 224)`: **achieved**, not target bpp.
Saved metrics retain the byte columns and also include achieved `MeanBpp`;
edge-result packets have no image bitrate.
The JPEG-quality and LoRa-airtime graphs retain their original axes.
To redraw the accuracy and fidelity plots from this collection:

```powershell
python experiments\compare_experiments\plot_results.py --output Documentation\jpegAIPoCFindings\graphs\poc_100
python experiments\compare_experiments\plot_results.py --output Documentation\jpegAIPoCFindings\graphs\smoke_mean_100
```

## Image examples

The first image by sorted path was selected from each class in the common
100-image sample, without selecting by prediction or visual quality.

| Class | Example folder | Source image |
|---|---|---|
| Shih-Tzu | [open](samples/n02086240_Shih-Tzu/) | `ILSVRC2012_val_00002701.JPEG` |
| Rhodesian Ridgeback | [open](samples/n02087394_Rhodesian_Ridgeback/) | `ILSVRC2012_val_00000102.JPEG` |
| Beagle | [open](samples/n02088364_Beagle/) | `ILSVRC2012_val_00005291.JPEG` |
| English Foxhound | [open](samples/n02089973_English_Foxhound/) | `ILSVRC2012_val_00003671.JPEG` |
| Border Terrier | [open](samples/n02093754_Border_Terrier/) | `ILSVRC2012_val_00000832.JPEG` |
| Australian Terrier | [open](samples/n02096294_Australian_Terrier/) | `ILSVRC2012_val_00003690.JPEG` |
| Golden Retriever | [open](samples/n02099601_Golden_Retriever/) | `ILSVRC2012_val_00001112.JPEG` |
| Old English Sheepdog | [open](samples/n02105641_Old_English_Sheepdog/) | `ILSVRC2012_val_00004361.JPEG` |
| Samoyed | [open](samples/n02111889_Samoyed/) | `ILSVRC2012_val_00000590.JPEG` |
| Dingo | [open](samples/n02115641_Dingo/) | `ILSVRC2012_val_00001212.JPEG` |

Each class folder contains:

- `original.JPEG`: the original ImageWoof dataset file, which is already a
  lossy JPEG.
- `frame.png`: a lossless, viewable representation of the 224x224 RGB565
  frame after receiver-style RGB expansion, and the exact input pixels used
  by JPEG AI. The frame was produced by cover-resizing and centre-cropping the
  source image. It is not the raw RGB565 byte stream.
- `jpeg/qNNN.jpg`: the firmware's software jpge JPEG at each of the 20
  Experiment 3 quality levels. The JPEG encoder consumes the RGB565 frame
  and uses zero-fill RGB expansion.
- `jpeg_ai/smoke_mean/bpp_N.NN.png` and `.bits`: the saved reconstruction
  and compressed bitstream at each of the 20 later fixed targets.
- `jpeg_ai/poc_per_image/qNNN.png` and `.bits`: the earlier reconstruction
  and bitstream using a target derived from that image's JPEG size at quality
  `NNN`. This is not a JPEG AI "quality" setting.
- `jpeg_ai/poc_fixed/bpp_N.NN.png` and `.bits`: the earlier fixed targets
  0.04, 0.08 and 0.16 bpp.

JPEG AI `.png` files are **decoded reconstructions for viewing**, not the
JPEG AI compressed files. Use the accompanying `.bits` files for the actual
encoded sizes. [sample_manifest.csv](sample_manifest.csv) lists every example,
its source, frame hash, setting, encoded byte count and achieved bpp.

The original JPEG bitstreams were not retained by Experiment 3, so the JPEG
examples were regenerated with its recorded jpge source digest
`8f8ba1ac4a75a211`. All regenerated sizes were checked against the saved
per-image results. Their byte-for-byte identity with the original run cannot
be verified. JPEG AI reconstructions and bitstreams were copied from the saved
run caches; their sizes were checked against the saved results. The source
frame matched both runs' cached input pixels for every selected image.

## Later JPEG quality-to-target mapping

JPEG qualities and JPEG AI targets use different units. Each later target
below is the full Experiment 3 dataset's mean JPEG bpp rounded to 0.01 bpp.
It is a fixed target, not a per-image size match; achieved bitrates can differ.

| JPEG quality | JPEG AI target bpp | JPEG quality | JPEG AI target bpp |
|---:|---:|---:|---:|
| 100 | 7.06 | 15 | 0.54 |
| 95 | 3.70 | 10 | 0.44 |
| 90 | 2.59 | 9 | 0.41 |
| 80 | 1.79 | 8 | 0.39 |
| 70 | 1.43 | 7 | 0.37 |
| 60 | 1.20 | 6 | 0.34 |
| 50 | 1.07 | 5 | 0.32 |
| 40 | 0.93 | 4 | 0.30 |
| 30 | 0.79 | 3 | 0.27 |
| 20 | 0.63 | 2 | 0.26 |

The dataset images and derived examples may be subject to third-party rights;
check the applicable permissions before redistributing them publicly.
