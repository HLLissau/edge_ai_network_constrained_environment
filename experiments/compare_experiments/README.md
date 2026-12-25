# Compare saved experiments

Compare Experiment 3's edge, raw cloud and jpge results with the standalone
JPEG AI experiment. This tool only reads saved results: it does not run models,
compression, Docker or device firmware. It does not directly compare standalone
Experiment 2 or the legacy laptop edge-model experiment.

## Run

Run [Experiment 3](../3_Jpge_Edge_VS_Cloud_Accuracy/README.md) and
[JPEG AI](../5_Jpeg_AI_Compression_VS_Accuracy_Laptop/README.md) first, ideally on the same images.
From the repository root:

```powershell
python -m pip install -r experiments\compare_experiments\requirements.txt
python experiments\compare_experiments\compare_results.py `
  --experiment3 experiments\3_Jpge_Edge_VS_Cloud_Accuracy\experiments\imagewoof\matched_frames `
  --jpeg-ai experiments\5_Jpeg_AI_Compression_VS_Accuracy_Laptop\output\imagewoof\my-matched-mean `
  --run my-comparison
```

Each input directory must contain `metrics.csv`, `metadata.json` and the
per-variant files under `results`. Existing Experiment 3 results with paired
columns are supported; those columns are recalculated rather than reused.
Historical JPEG AI `jpegai_q*` rows, whose per-image bitrate targets were
matched to jpge sizes, are also supported.
The output directory must differ from both inputs. Use `--show` to display
the plots. New comparisons go under `output\<profile>\<run>`; see the
[output profile instructions](../../README.md#experiment-settings-and-output-profiles).

## Matching and outputs

Images are matched by path relative to the dataset root recorded in each run.
All metrics and pairwise exact McNemar tests use the **intersection across all
variants**. Other images are excluded, with a message and counts in metadata.
Empty intersections, duplicate images, conflicting labels, incompatible frame
formats, or different cloud-model identities and class orders are errors.
Custom Keras models are identified by their SHA-256, preprocessing, output
type and class order. Legacy ImageWoof results without these identity fields
remain compatible with the original ImageWoof mapping. Matching paths do
not prove identical image content; use the same dataset version in both runs.

The output contains:

- `metrics.csv`: combined per-variant accuracy, Wilson intervals and sizes,
  recalculated on the common images. `Source` and `QualityUnits` distinguish
  Experiment 3 jpge quality from JPEG AI target bpp or historical matched targets.
- `paired_statistics.csv`: every pair of variants, common image count,
  counts correct only for A or B, and exact McNemar p-value. P-values are not
  corrected for multiple comparisons.
- `accuracy_vs_bpp.png`: jpge and JPEG AI cloud accuracy against mean
  **achieved** bits per pixel, with edge and raw-cloud accuracy baselines.
  Bpp is `MeanBytes * 8 / (frame width * frame height)`, not the JPEG AI target.
- `accuracy_vs_quality.png`: jpge quality versus accuracy and the same
  baselines. JPEG AI bpp is not a jpge quality and is not plotted on this axis.
- `metadata.json`: input directories, image counts and matching assumptions.

`metrics.csv` retains the byte counts and includes `MeanBpp` for image
variants; edge-result packets do not have an image bitrate. Frame dimensions
are saved in comparison metadata. Plotting legacy comparisons without frame
metadata emits a warning and uses the original 224x224 frame.

To redraw plots from saved metrics without running inference or compression:

```powershell
python experiments\compare_experiments\plot_results.py --output PATH
```

If every compared JPEG and JPEG AI variant has per-image `psnr`/`ssim`
records, `metrics.csv` also gets `MeanPSNR` and `MeanSSIM` over the common
images, and `fidelity_vs_bpp.png` is drawn. Saved metrics that already contain
these columns (as in the earlier PoC) are also plotted. A caption explains the
metrics, and the uncompressed frame (16 bpp; PSNR = ∞, SSIM = 1) is the green
reference. JPEG-quality and LoRa-time axes
are not converted to bpp. Older `accuracy_vs_bytes.png` and
`fidelity_vs_bytes.png` files are not overwritten by the new filenames.

Add `--max-bpp 1 --plot-output DIR` to draw only compressed variants at or
below 1 achieved bpp. In zoomed fidelity plots, the off-axis raw frame is shown
as an SSIM = 1 line and a PSNR = ∞ note.

The edge baselines show classification accuracy, not the size or airtime of a
transmitted result packet. Desktop-emulated edge results are not on-device
measurements.

Run tests with `python -m pytest experiments\compare_experiments\tests -q`.
