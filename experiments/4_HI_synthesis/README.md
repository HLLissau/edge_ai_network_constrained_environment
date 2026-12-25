# Experiment 4: HI synthesis

Replays experiment 3 edge/cloud predictions and simulates confidence-based
offloading over LoRa, using experiment 1 timing measurements. No inference or
radio traffic runs here. Input must be an Experiment 3 device run with saved
`probabilities`; desktop and older device results are not supported.
Confidence is the maximum edge class probability, not a second softmax.
Cloud logits are not required.
Experiment 4 expects `results\edge_raw.json` and the `edge_raw` metrics row.
In Experiment 3, use its single-model mode (the default, or `--model` and
`--config`), rather than named `--edge-model` entries, to produce these.

## Run

```powershell
$source = 'experiments\3_Jpge_Edge_VS_Cloud_Accuracy\experiments\imagewoof\YOUR_DEVICE_RUN'
python experiments\4_HI_synthesis\run_experiment.py --source $source
python experiments\4_HI_synthesis\run_experiment.py --source $source --sweep `
    --thresholds 0.8 0.9 0.941228 0.99 --qualities raw 90 50 15
```

Use `--count 100` for a smaller test, `--no-plots` to skip plotting, and `--help`
for all options. Plots require [requirements.txt](requirements.txt).
`--output` selects a new directory; existing directories are never overwritten.

For a compact comparison of all seven policies, use
[small_configurations.json](small_configurations.json):

```powershell
python experiments\4_HI_synthesis\run_experiment.py --source $source --config experiments\4_HI_synthesis\small_configurations.json
```

It tests a small settings grid, then seven frozen validation winners.
It retains the full dataset, an 80/20 split and 10 continuous validation passes,
uses the default timing sources, and starts with an empty airtime budget.

Use `--config settings.json` to load grouped or flat JSON settings; explicit
CLI arguments override file values. Option keys use underscores instead of hyphens.
File paths are relative to the settings file; CLI paths are relative to the
working directory. Unknown keys and invalid values are rejected.
Console progress shows one overview with completed/total runs, active-worker count,
the latest model, lower/upper thresholds and quality with their counters, elapsed
time and ETA based on completed-run throughput. Per-worker rows are not displayed.
The simulation bar tracks saved runs. Built-in plotting then shows its own bar
with completed/total PNGs, elapsed time, ETA and the current plot's relative path.
Counts include per-upper-bound plots and comparison charts and advance only
after a PNG is saved successfully. Both bars update in place in terminals;
redirected logs use plain lines. Custom plotters manage their own progress.
`Output_settings.plot_mode` (CLI: `--plot-mode`) controls the built-in plot set:

- `auto` (default): overview-only for multiple configurations; detailed plots for one.
- `overview`: one best-accuracy chart per decision model, with separate upper-bound
  curves, plus the algorithm comparison and configuration-distribution boxplot
  when multiple models were configured.
- `all`: all budget, per-threshold accuracy/error and overview plots.

Quality-axis labels rotate vertically for sweeps with more than 12 qualities,
so dense sweeps retain every label without overlapping.

Every built-in plotted run also saves `thresholds_over_time_best_runs.png`,
regardless of plot mode. It shows the actual decision-time confidence threshold
for each algorithm's highest-accuracy configuration; ties use sweep order.
The thresholds are recorded during simulation, not inferred from budget plots.
Greedy policies have no confidence threshold and are noted rather than given
a fabricated curve. Custom policies without a supported threshold are also
identified in the chart. Custom plotters retain their two-argument API and
manage their own plot set.

Overview mode never renders the large detailed plots. The bar counts only the
selected PNGs. `--no-plots` still disables everything. Existing saved plots are
not removed. Explicit `overview`/`all` modes require the built-in plotter.
`--workers` (JSON: `workers`) caps parallel configuration processes, default 3.
Use `--workers 1` for sequential execution. Each worker receives input data once,
saves its own results and uses the same per-configuration seed. Summary and plot
order stay deterministic regardless of completion order. More workers use more
memory; process startup can make small tests slower. Plotting runs in the main
process after simulations finish. Policy plugins must be importable in workers.

### Training selection and held-out validation

The bundled `all_configurations.json` enables an 80/20, class-stratified split:

```json
"Evaluation_settings": {
  "train_fraction": 0.8,
  "split_seed": 42,
  "validation_runs": 10
}
```

Equivalent CLI: `--train-fraction 0.8 --split-seed 42 --validation-runs 10`. Here **train means tuning
decision settings**, not retraining the inference models.

1. Split the selected image IDs once, independently of candidate settings.
   The split seed controls membership; the simulation seed controls replay order
   and packet losses. Changing replay order does not change membership when the
   selected input image set stays the same.
2. Run the entire configured threshold/bound/quality sweep on training images only.
3. Freeze one highest-training-accuracy configuration per algorithm; ties use
   configured sweep order.
4. Evaluate **only those frozen configurations** on disjoint validation images.
   Replay the held-out subset for `validation_runs` passes (default **10**, positive
   integer). Validation accuracy never selects settings.

Both phases start as fresh simulations at **zero airtime budget** by default in
held-out mode. The bundled radio settings explicitly set `initial_budget_s: 0`.
There is no warm-up or budget/queue carry-over **between training and validation**.
An explicit initial-budget setting can override zero for other experiments.
Within validation, all passes form **one continuous simulation**: time, budgets,
queues and the packet-loss random stream carry over, with no end-of-pass draining
or resets. The first pass retains the split's replay order; subsequent passes
are freshly shuffled using the simulation seed, identically for every algorithm.
All held-out images occur exactly once in each pass. Accuracy is aggregated over
all passes; these are repeated images, **not additional independent samples**.

The total training count is `floor(train_fraction * selected_images)`, with
class proportions approximated while keeping every selected class in both
subsets. With all 3,929 images, this gives **3,143 train / 786 validation**.
The default validation replay therefore simulates **7,860 classifications** per
frozen algorithm. `--validation-runs 1` restores a single validation pass.
`--count` limits the input pool *before* splitting; every selected class needs
at least two images, and both subsets must be large enough to retain all classes.
An infeasible split fails before creating output; increase `--count` or use all images.

Held-out outputs:

- Root `result.md` / `summary.csv`: training-winner versus validation comparison.
- Validation PNGs are written directly beside the root summary, not under `val/`.
  Multi-policy plot names use `decision_N_` prefixes to avoid collisions.
- Root `budget_over_time.png`: edge airtime budgets for all frozen policies;
  dotted lines mark validation pass boundaries. Available even in overview mode.
- `split.json`: exact ordered image membership and class counts for both subsets.
- `validation_replay.json`: exact image order for every continuous validation pass.
- `selected_configurations.json`: settings frozen after the training sweep,
  including their training accuracies.
- `train/`: full training sweep, reports, per-configuration records and plots.
- `val/`: only frozen winners, with configuration, summaries, records and reports.
  Reports link to the root validation plots. Repeated records include 1-based
  `validation_pass` and `validation_position`; `classifications` counts all passes,
  while `unique_images` records the size of the held-out subset.

Validation configuration files retain the candidate grid for stable directory
indices, but `selected_configurations` identifies the configurations actually
evaluated. Accuracy reference lines are recomputed from each phase's images;
full-source reference accuracies are not reused for these plots.
The settings-distribution boxplot belongs to training only; validation has just
one frozen configuration per algorithm, not a settings distribution.

Omit `train_fraction` / `--train-fraction` for the legacy single-phase replay
and output layout. Old saved runs are never changed. This preserves small
one-image smoke tests; normal runs using the bundled JSON use held-out evaluation.

```json
{
  "Simulation_settings": {
    "seed": 42,
    "interval": 5,
    "workers": 3
  },
  "Decision_settings": {
    "sweep": true,
    "decisions": ["components.decisions:ThresholdDecision", "components.decisions:LinearBudgetDecision",
                  "components.decisions:ExponentialBudgetDecision"],
    "thresholds": [0.9, 0.94, 0.96],
    "threshold_max": [0.95, 0.97, 1.0],
    "qualities": [50, 30, 15]
  },
  "Board_configurations": {
    "image_queue_bytes": 1048576,
    "result_queue_bytes": 102400
  },
  "Radio_settings": {
    "spreading_factor": 7,
    "bandwidth_hz": 500000,
    "coding_rate": 5,
    "preamble_symbols": 8,
    "duty_cycle_percent": 9,
    "duty_window_s": 10800,
    "initial_budget_s": 972,
    "error_rate": 0.02,
    "max_retries": 3
  },
  "Output_settings": {
    "plot_mode": "auto",
    "no_plots": false
  }
}
```

For example, `--config settings.json --count 100` runs a smaller test.
This input format is separate from the generated output `config.json`.
The full [all_configurations.json](all_configurations.json) additionally groups
`source` and `timing_runs` under `Input_sources`. Sections are optional:
`Simulation_settings` holds `count`, `seed`, `interval`, `workers`;
`Evaluation_settings` holds `train_fraction`, `split_seed`;
`Decision_settings` holds policy, threshold, quality and sweep options;
`Board_configurations` holds queue limits; `Radio_settings` holds the radio profile,
duty budget and loss/retry settings;
`Output_settings` holds `output`, `plotter`, `plot_mode`, `no_plots`.
Existing flat files remain supported, but duplicate
options across flat and grouped settings and misplaced/unknown section keys
are rejected.

Defaults are defined in [hi_constants.py](components/hi_constants.py):

| Setting | Default |
| --- | --- |
| Classifications / interval | All 3,929 images / 5 seconds |
| Threshold / JPEG quality | 0.941228 / 50 |
| Packet and ACK loss / additional retries | 0.02 independently / 3 |
| Image / result queue capacity | 1 MiB / 100 KiB |
| Seed / radio profile | 42 / SF7, BW500, CR4/5 |

### Radio and duty-cycle settings

`Radio_settings` accepts one profile per run (CLI overrides use the same names
with hyphens, e.g. `--spreading-factor 9 --bandwidth-hz 125000`):

| Key | Meaning / valid values |
| --- | --- |
| `spreading_factor` | Integer 7-12 |
| `bandwidth_hz` | 125000, 250000 or 500000 Hz |
| `coding_rate` | Denominator 5-8, meaning 4/5 through 4/8 |
| `preamble_symbols` | Integer 6-65535 |
| `duty_cycle_percent` | Percentage greater than 0 and at most 100; default 9 |
| `duty_window_s` | Window in seconds, at least 60; default 10800 (3 hours) |
| `initial_budget_s` | Initial airtime seconds for both radios, between zero and capacity; omit to start full |

Capacity is `duty_window_s * duty_cycle_percent / 100`, **not** the window
duration. Thus 9% of 3 hours gives 972 seconds of airtime, not 3 hours of airtime.
Refills remain once every 60 seconds at `60 * duty_cycle_percent / 100`,
capped at capacity; changing the window alone does not change the refill rate.
Capacity must fit a maximum-size LoRa packet. To change the window while still
starting full, omit `initial_budget_s`, or update it to the desired valid balance.

The selected profile affects every image, result and ACK packet, airtime
reservations, admission decisions, retries and simulated latency. Adaptive
policies normalize against the configured capacity. Settings and derived budget
values are saved in `config.json` and reports. Protocol byte sizes and the refill
period remain fixed.

Experiment 1 processing, ACK-wait/timeout and turnaround measurements are still
used as calibration; changing SF/BW does not create new hardware measurements.
Actual ACK airtime is always a lower bound on successful packet turnaround.
Other profiles are synthetic estimates; select appropriate `timing_runs` if
matching measurements are available. Packet-loss probability remains the
configured `error_rate`, not an RF propagation model.

`--sweep` tests each threshold-quality combination with the same shuffled image
order and seed. Default qualities are raw, 90, 80, 70, 60, 50, 40, 30, 20 and 15.
Specify `--source` (experiment 3); override `--timing-runs` (experiment 1) as needed.

### Budget-adaptive policies

Select `--decision components.decisions:LinearBudgetDecision` or
`--decision components.decisions:ExponentialBudgetDecision`. Both default to the interval
[0.941228, 1.0]. The lower bound was chosen for a historical desktop run and
does not guarantee an offload rate for device results. Set the upper bound with `--threshold-max`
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
python experiments\4_HI_synthesis\run_experiment.py --source $source --sweep `
    --decision components.decisions:ExponentialBudgetDecision `
    --thresholds 0.95 0.975 0.99 --curvature 3 --qualities 50 30 15
```

Both use `R = clamp((available airtime - image airtime) / maximum airtime, 0, 1)`.
Image cost includes fragments and metadata; available airtime excludes reservations.
Offload only if the image fits and confidence is **at or below** the adaptive
threshold. Linear adaptation uses `R`; exponential uses `(exp(kR)-1)/(exp(k)-1)`
with `--curvature` (default 3). Every transmission and retry still consumes airtime.
Curvature accepts a scalar or list in JSON, for example `"curvature": [1, 3, 5]`,
or multiple CLI values: `--curvature 1 3 5`. Multiple values require `--sweep`.
Only the exponential policy sweeps curvature, in configured order, across every
valid lower/upper-bound and quality combination. Other policies are not duplicated.
Every summary records the actual curvature (`null` / empty for other policies).
Held-out evaluation freezes the winning curvature along with the bounds and quality;
validation does not sweep curvature again.
Plot thresholds denote the interval's lower bound. Less budget lowers the
dynamic threshold toward this bound, making offloading less likely.

### Expected-gain quality selection

Select `--decision components.expected_gain:ExpectedGainDecision` with held-out
evaluation enabled (`--train-fraction 0.8`). Unlike fixed-quality sweeps, this
policy chooses **edge-only or a JPEG quality separately for each image**.
Candidate qualities come from the normal `--qualities` list in sweep mode
(or the single `--quality` otherwise). It runs once for the candidate set, not
once per threshold, upper bound, curvature or quality.

Training images are grouped into approximately equal-count softmax-confidence
bins (`--gain-bins`, JSON `Decision_settings.gain_bins`, default **10**).
Identical confidences stay together, so fewer bins may be produced. Each bin
records empirical edge correctness and cloud correctness at every candidate
quality. No neural network is retrained. The calibration is frozen before
validation and saved as `expected_gain_calibration.json`, with bin support and
training image IDs for auditing.

At each decision, eligible qualities must fit both the unreserved airtime budget
and remaining image-buffer memory. The policy maximises
`(estimated cloud accuracy - estimated edge accuracy) / nominal image airtime`.
It keeps the edge result when no eligible quality has strictly positive gain.
Equal scores use the configured quality order. Raw softmax is a binning feature,
**not** an assumed probability of edge correctness; neither the current image's
true label nor its cloud prediction is consulted during selection.

```powershell
python experiments\4_HI_synthesis\run_experiment.py --source $source --sweep `
    --train-fraction 0.8 --validation-runs 10 `
    --decision components.expected_gain:ExpectedGainDecision `
    --qualities 15 20 30 40 50 60 80 100 raw --gain-bins 10
```

Add it to `--decisions` to compare against the other policies. Summaries use
quality `adaptive` and null threshold/bound/curvature fields; records and frozen
validation use `results/quality_adaptive` (under `decision_N` in comparisons).
Every record stores its selected `quality` (null when no offload is selected), estimated
accuracies and gain. Encoding, transmission and cloud lookup use that actual
quality. `quality_usage.json` and `quality_selection.png` show successful
offloads by quality; comparison plots show a threshold-free expected-gain
baseline. Existing boolean policy plugins continue to work unchanged.

This is a myopic expected-gain heuristic, not an optimal scheduling algorithm.
Estimates can be noisy and it need not outperform the existing policies.
It ranks qualities for the current image and admits any strictly positive
estimated gain; it does not reserve airtime for more valuable future images.
Scoring uses nominal airtime, not a learned transfer-success/deadline model.
As with existing admission calculations, candidate costs use recorded image
sizes. Additional CPU cost for trying multiple encoder qualities or predicting
their sizes is not modelled; only the selected encoding time is charged.

### Budget-gated gain policies

`components.expected_gain:LinearWithGainDecision` (`linearWithGain`) and
`components.expected_gain:ExponentialWithGainDecision` (`exponentialWithGain`)
combine the existing budget-dependent confidence cutoffs with expected-gain
quality selection. Plain `ExpectedGainDecision` remains unchanged.

For each candidate quality, compute the existing linear/exponential cutoff using
`R = clamp((available airtime - candidate image airtime) / capacity, 0, 1)`.
The image confidence must be **at or below** that cutoff. Among qualities
passing this gate and the airtime/memory checks, choose the largest strictly
positive estimated gain per nominal airtime second. Otherwise send the edge result.
Thus scarce budget lowers the confidence cutoff toward the configured lower bound;
it does not introduce a learned gain threshold or guarantee improved accuracy.

These policies share the same training-only calibration and freeze it for
validation. They sweep lower/upper bounds, plus curvature for exponential,
**once per candidate quality set**, not once per individual quality. Summaries
use quality `adaptive` and retain the actual bounds/curvature. All decision
logic stays in [expected_gain.py](components/expected_gain.py); the simulator
only executes the selected quality through its generic policy interface.

```powershell
python experiments\4_HI_synthesis\run_experiment.py --source $source `
    --config experiments\4_HI_synthesis\small_configurations.json `
    --decisions components.expected_gain:LinearWithGainDecision components.expected_gain:ExponentialWithGainDecision
```

Records include `quality_thresholds` for every candidate. `decision_threshold`
is the chosen quality's cutoff when offloading, or the maximum candidate cutoff
for an edge-only outcome (an envelope, not a sufficient offload condition).
Threshold-time plots use this convention. Each model also gets a quality-selection
histogram for its best training configuration or frozen validation configuration.

### Greedy budget-only policy

Select `--decision components.decisions:GreedyBudgetDecision` to offload whenever
the **whole image** fits the unreserved airtime budget, regardless of confidence.
The same queue-memory, transmission and retry rules still apply. If the image
does not fit, the edge result is queued instead.

Greedy ignores threshold and adaptive-bound settings, running **once per quality**
in a sweep. Its records use `results/quality_Q` (under `decision_N` in comparisons);
threshold fields in summaries are `null` / empty CSV cells and reports say
`N/A (budget only)`. Overview charts show accuracy by quality. The algorithm
comparison includes its best-quality accuracy as a horizontal baseline,
since it is independent of threshold. The bundled `all_configurations.json`
includes this policy.

```powershell
python experiments\4_HI_synthesis\run_experiment.py --source $source --sweep `
    --decision components.decisions:GreedyBudgetDecision --qualities 50 30 15
```

### Compare algorithms

```powershell
python experiments\4_HI_synthesis\run_experiment.py --source $source --sweep `
    --decisions components.decisions:ThresholdDecision components.decisions:LinearBudgetDecision components.decisions:ExponentialBudgetDecision components.decisions:GreedyBudgetDecision `
    --thresholds 0.95 0.975 0.99 --qualities 50 30 15
```

`--decisions` replaces `--decision` and uses common settings for every algorithm.
If thresholds are omitted, confidence-based policies use 0.941228 as their sweep parameter:
a fixed cutoff for the original policy, a lower bound for adaptive policies.
`decision_comparison.png` shows one curve per confidence-based algorithm across
thresholds. Each point selects the best accuracy across all qualities and adaptive
upper bounds and curvatures at that threshold; the winning settings can vary between points.
Greedy appears as a horizontal best-quality baseline. Labels are
`threshold`, `linear`, `exponential` and `greedy`; custom policies use their class
name. Ties use configured sweep order. The reports and threshold-time chart
still select each algorithm's overall best configuration. Winning settings
remain in the reports. Its Y-axis fits the
plotted values with 10% padding (at least 0.001), clipped to [0, 1].
Multi-algorithm training or legacy single-phase runs also save
`accuracy_by_algorithm_threshold_boxplot.png`
in every plot mode, including overview. Each algorithm/threshold box contains
**all** tested qualities, upper bounds and curvatures, without selecting winners. Greedy has
one separate threshold-free box across qualities. Boxes show median and
interquartile range; whiskers extend to 1.5 IQR and outliers are shown.
Sample counts may differ (adaptive policies sweep additional upper bounds and curvatures).
This measures sensitivity to the tested settings, **not** confidence intervals,
repeated-seed uncertainty or held-out generalisation. Best-of-sweep comparisons
on the evaluation set can be optimistic; establishing generalisation requires
separate tuning/evaluation data and, for run variability, repeated seeds.
Detailed plots go under `decision_N`; records under `results/decision_N`.
For multiple upper bounds, adaptive records and detailed plots are additionally
nested under `upper_M` (the upper bound's configured index). The model-level
best-quality chart distinguishes upper bounds with separate curves; the
algorithm comparison selects one winner per threshold for each algorithm.
Reports list one winning quality per valid lower/upper/curvature combination.
Single-upper-bound runs retain their existing paths.
When multiple curvatures are configured, exponential records and detailed plots
also use `curvature_K` (configured index), outside any `upper_M` directory.
Overview curves and report representatives distinguish each upper-bound/curvature
combination. A single curvature retains the existing paths.
The configuration and aggregate summary identify each algorithm. Single-policy
runs keep the existing layout. Comparisons also work with one threshold.
Older saved adaptive runs swept upper bounds; their results are unchanged
and should not be interpreted as lower-bound sweeps.

## Simulation rules

- Offload when edge top-1 softmax confidence is **at or below** the threshold.
  Both fixed and adaptive policies include equality; adaptive policies use their dynamic cutoff and
  greedy uses budget only. Successful offloads use the selected-quality cloud prediction.
- Images require sufficient unreserved airtime and queue memory at decision
  time. Budget rejection, memory exhaustion or transfer failure falls back to
  sending the edge result.
- Image buffers remain allocated through transmission. Results use a separate
  FIFO: seven bytes per record plus one 12-byte packet-buffer allowance.
  Full batches of 34 take priority between image packets; the final partial
  batch drains after classification ends. Result overflow or exhausted retries
  produces an explicitly undelivered result.
- Both airtime budgets use the configured duty cycle, window and initial balance.
  Defaults start at 972 seconds and refill 5.4 seconds every 60 seconds, capped
  at 972. Initial result batches wait for budget; retries and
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

`--decision my_module:MyPolicy` replaces a fixed-quality policy. Its constructor takes the
threshold; `decide(edge_record, confidence, state)` returns a Boolean. State
exposes budgets, time, quality and queue occupancy/capacity.
Policies may instead return `DecisionResult(offload, quality, diagnostics)` from
[decisions.py](components/decisions.py). For example:

```python
return DecisionResult(True, "30", {"selection_reason": "policy-specific"})
# Or keep the edge result:
return DecisionResult(False, None, {"selection_reason": "keep edge"})
```

`quality` must identify an available variant when offloading. To choose among
qualities, read `state.quality_candidates` (quality, image bytes, nominal airtime)
and supply `cloud_variants` in `Simulation`. The runner supplies these and the
frozen training calibration for the expected-gain policies.

The policy owns admission, quality ranking and its optional diagnostics.
Diagnostics are copied into result records and cannot overwrite simulation
fields. The simulator only supplies state/costs and executes the selected
quality, enforcing airtime/memory limits, encoding, transfers and cloud lookup.
It does not interpret expected-gain estimates; those are produced entirely by
[expected_gain.py](components/expected_gain.py). A shared adapter preserves
existing Boolean policies and their threshold diagnostics.
`--plotter my_plotter` supplies `plot_results(runs, output_dir)`.
Put custom modules on `PYTHONPATH`.
All helper modules now live in [components/](components/); the root retains the
entry point, input JSON and documentation. Legacy built-in identifiers
`decisions:...` and `--plotter plot_results` remain accepted as aliases; new
output metadata uses the package-qualified identifiers.

```powershell
python -m pytest -q experiments\4_HI_synthesis\tests
```
