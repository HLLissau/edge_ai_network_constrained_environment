# Experiment 6: HI synthesis

Replays experiment 3 edge/cloud predictions and simulates confidence-based
offloading over LoRa, using experiment 5 timing measurements. No inference or
radio traffic runs here; the default edge predictions are desktop TFLite results.

## Run

```powershell
python experiments\6_HI_synthesis\run_experiment.py
python experiments\6_HI_synthesis\run_experiment.py --sweep `
    --thresholds 0.8 0.9 0.941228 0.99 --qualities raw 90 50 15
```

Use `--count 100` for a smaller test, `--no-plots` to skip plotting, and `--help`
for all options. Plots require [requirements.txt](requirements.txt).
`--output` selects a new directory; existing directories are never overwritten.

Use `--config settings.json` to load CLI options from a JSON object; explicit
CLI arguments override file values. Keys use underscores instead of hyphens.
File paths are relative to the settings file; CLI paths are relative to the
working directory. Unknown keys and invalid values are rejected.
Console progress shows completed/total runs, active models, lower/upper thresholds and qualities
with their counters, elapsed time and ETA based on completed-run throughput.
The bar tracks saved simulations; plotting follows afterward. Terminals update
in place; redirected logs use plain lines.
`--workers` (JSON: `workers`) caps parallel configuration processes, default 3.
Use `--workers 1` for sequential execution. Each worker receives input data once,
saves its own results and uses the same per-configuration seed. Summary and plot
order stay deterministic regardless of completion order. More workers use more
memory; process startup can make small tests slower. Plotting runs in the main
process after simulations finish. Policy plugins must be importable in workers.

```json
{
  "sweep": true,
  "decisions": ["components.decisions:ThresholdDecision", "components.decisions:LinearBudgetDecision",
                "components.decisions:ExponentialBudgetDecision"],
  "thresholds": [0.9, 0.94, 0.96],
  "threshold_max": [0.95, 0.97, 1.0],
  "qualities": [50, 30, 15],
  "seed": 42
}
```

For example, `--config settings.json --count 100` runs a smaller test.
This input format is separate from the generated output `config.json`.

Defaults are defined in [hi_constants.py](components/hi_constants.py):

| Setting | Default |
| --- | --- |
| Classifications / interval | All 3,929 images / 5 seconds |
| Threshold / JPEG quality | 0.941228 / 50 |
| Packet and ACK loss / additional retries | 0.02 independently / 3 |
| Image / result queue capacity | 1 MiB / 100 KiB |
| Seed / radio profile | 42 / SF7, BW500, CR4/5 |

`--sweep` tests each threshold-quality combination with the same shuffled image
order and seed. Default qualities are raw, 90, 80, 70, 60, 50, 40, 30, 20 and 15.
Override sources with `--source` (experiment 3) and `--timing-runs` (experiment 5).

### Budget-adaptive policies

Select `--decision components.decisions:LinearBudgetDecision` or
`--decision components.decisions:ExponentialBudgetDecision`. Both default to the interval
[0.941228, 1.0]; the lower bound is the fixed threshold selecting approximately
25% of source images for offload. Set the upper bound with `--threshold-max`
(JSON: `threshold_max`, default **1.0**). This accepts a single number or a list;
for example `--threshold-max 0.95 0.97 1.0`. Multiple upper bounds require `--sweep`.
Set the lower bound with
`--threshold-min`; `--thresholds` sweeps lower bounds. Bounds must satisfy
`0 <= lower < upper <= 1`. Adaptive sweeps run the Cartesian product of lower
bounds, upper bounds and qualities, skipping pairs where `lower >= upper`.
Progress and ETA count only scheduled configurations. A run with no valid
configurations fails before creating output. Fixed-policy cutoffs are unaffected
by `threshold_max`, and fixed runs are not duplicated for each upper bound.

```powershell
python experiments\6_HI_synthesis\run_experiment.py --sweep `
    --decision components.decisions:ExponentialBudgetDecision `
    --thresholds 0.95 0.975 0.99 --curvature 3 --qualities 50 30 15
```

Both use `R = clamp((available airtime - image airtime) / maximum airtime, 0, 1)`.
Image cost includes fragments and metadata; available airtime excludes reservations.
Offload only if the image fits and confidence is **strictly below** the adaptive
threshold. Linear adaptation uses `R`; exponential uses `(exp(kR)-1)/(exp(k)-1)`
with `--curvature` (default 3). Every transmission and retry still consumes airtime.
Plot thresholds denote the interval's lower bound. Less budget lowers the
dynamic threshold toward this bound, making offloading less likely.

### Compare algorithms

```powershell
python experiments\6_HI_synthesis\run_experiment.py --sweep `
    --decisions components.decisions:ThresholdDecision components.decisions:LinearBudgetDecision components.decisions:ExponentialBudgetDecision `
    --thresholds 0.95 0.975 0.99 --qualities 50 30 15
```

`--decisions` replaces `--decision` and uses common settings for every algorithm.
If thresholds are omitted, all policies use 0.941228 as their sweep parameter:
a fixed cutoff for the original policy, a lower bound for adaptive policies.
`decision_comparison.png` shows each algorithm's best accuracy at each threshold,
labeled with its winning quality (first quality wins ties). Its Y-axis fits the
plotted values with 10% padding (at least 0.001), clipped to [0, 1].
Detailed plots go under `decision_N`; records under `results/decision_N`.
For multiple upper bounds, adaptive records and detailed plots are additionally
nested under `upper_M` (the upper bound's configured index). The model-level
best-quality chart and algorithm comparison distinguish upper bounds with
separate curves. Reports list one winning quality per valid lower/upper pair.
Single-upper-bound runs retain their existing paths.
The configuration and aggregate summary identify each algorithm. Single-policy
runs keep the existing layout. Comparisons also work with one threshold.
Older saved adaptive runs swept upper bounds; their results are unchanged
and should not be interpreted as lower-bound sweeps.

## Simulation rules

- Offload when edge top-1 softmax confidence is **at or below** the threshold.
  Successful offloads use the selected-quality cloud prediction.
- Images require sufficient unreserved airtime and queue memory at decision
  time. Budget rejection, memory exhaustion or transfer failure falls back to
  sending the edge result.
- Image buffers remain allocated through transmission. Results use a separate
  FIFO: seven bytes per record plus one 12-byte packet-buffer allowance.
  Full batches of 34 take priority between image packets; the final partial
  batch drains after classification ends. Result overflow or exhausted retries
  produces an explicitly undelivered result.
- Both airtime budgets start at 972 seconds and refill 5.4 seconds every
  60 seconds, capped at 972. Initial result batches wait for budget; retries and
  receiver ACKs may drive budgets negative **by simulation design**.
- Capture, inference, encoding and cloud processing use pooled measured means;
  intermediate-quality timings are interpolated. Work may overlap queued
  transmissions. Packet loss and retries are simulated separately.
- Timings are approximations. USB forwarding, control traffic and duplicate
  receiver delivery are not modeled. Queue limits exclude allocator overhead,
  capture buffers, model memory and encoder workspace; they do not certify
  available device memory.

The result format matches firmware type 8, using canonical ImageWoof class
indices. Firmware stores one bounded batch, not the simulator's asynchronous
queues. Camera START defaults to one capture; set
`LORA_CAMERA_RESULT_BATCH_CAPTURE_COUNT=34` in `idf.py menuconfig` for a full
batch. USB-upload single-result behavior is unchanged.

## Results and plots

New runs use this layout; existing saved runs are not moved:

```text
hi-YYYYMMDD-HHMMSS/
    config.json
    summary.csv
    result.md
    *.png
    results/
        threshold_1_quality_50/
            results.json
            summary.json
            budget.csv
```

Records retain edge predictions, successful cloud predictions, decisions,
delivery status, timings and errors. Summaries include accuracy, offloads,
fallbacks, queue usage, airtime and latency. [hi_io.py](components/hi_io.py) handles file I/O.

Every new run automatically fills [result_template.md](components/result_template.md).
Single-policy runs write `result.md` at the run root. Multi-policy runs write
`decision_N/result.md` alongside each model's plots and a root `result.md` comparing
the models' best configurations. Reports include settings, accuracy winners and
ties, airtime/latency, delivery/fallback counts, and relative links to saved data
and available plots. They are also generated with `--no-plots`; old runs are not
modified. Customize the shared template without changing report-generation code.

- **Accuracy:** `accuracy_all` counts undelivered results as incorrect;
  `accuracy_delivered` excludes them. Plots use a 0.8-1.0 axis and full-source
  edge/raw-cloud accuracy references, independent of `--count`.
- **Error rate:** `missed_offloads / HI_decisions`, including budget, memory and
  transfer failures. No HI decisions means an undefined rate, plotted as a gap.
- **Budget:** edge airtime over simulated time, with qualities shown together.
- **Best quality:** only for multiple thresholds. Shows maximum `accuracy_all`
  per threshold, labeled with its quality. Ties choose the first sweep quality.

## Plugins and tests

`--decision my_module:MyPolicy` replaces the policy. Its constructor takes the
threshold; `decide(edge_record, confidence, state)` returns a Boolean. State
exposes budgets, time, quality and queue occupancy/capacity.
`--plotter my_plotter` supplies `plot_results(runs, output_dir)`.
Put custom modules on `PYTHONPATH`.
All helper modules now live in [components/](components/); the root retains the
entry point, input JSON and documentation. Legacy built-in identifiers
`decisions:...` and `--plotter plot_results` remain accepted as aliases; new
output metadata uses the package-qualified identifiers.

```powershell
python -m pytest -q experiments\6_HI_synthesis\tests
```
