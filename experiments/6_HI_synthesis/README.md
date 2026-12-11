# Experiment 6: HI synthesis

This experiment replays experiment 3 predictions and simulates HI decisions, LoRa
transmissions, and elapsed time. It does not run inference or transmit images. The
default experiment 3 edge predictions were produced by desktop TFLite emulation;
they are not new on-device measurements.

## Run

```powershell
python experiments\6_HI_synthesis\run_experiment.py
python experiments\6_HI_synthesis\run_experiment.py --sweep
python experiments\6_HI_synthesis\run_experiment.py --sweep --count 100 `
    --thresholds 0.718274145 0.941228 0.997499057 `
    --qualities raw 90 50 15 --seed 42
```

Plots require `matplotlib` from [requirements.txt](requirements.txt). Use
`--no-plots` to run without it. Results go into a new timestamped directory under
`experiments\6_HI_synthesis\experiments`; `--output` selects another **new**
directory. The program refuses to overwrite an existing output directory.

The default run uses all 3,929 images, a five-second classification interval,
quality 50, SF7, error rate 0.02 per data packet and ACK, three retries after the
first attempt, and seed 42. The fixed default threshold is 0.941228, the
rounded 25th percentile of the full experiment 3 edge softmax confidence
distribution. It selects approximately 25% for HI; budget and packet loss can
make the actual offload rate lower. The default sweep uses this threshold and
raw, 90, 80, 70, 60, 50, 40, 30, 20 and 15. Use `--help` for other options.
Experiment defaults and fixed protocol parameters are defined in
[hi_constants.py](hi_constants.py).
`--count` selects the first N images after reproducible shuffling, without
replacement. Every sweep configuration uses the same order and seed; different
packet sequences can nevertheless consume random draws differently.

The default data sources are the experiment 3 run
`exp3-20261210-113620` and the three experiment 5 SF7 runs
`sf7-results-1perclass`, `sf7-results-repeat1` and `sf7-results-repeat2`.
Use `--source` and `--timing-runs` to override them. Each selected image must
have a matching cloud record and label in the selected experiment 3 quality.
Raw sends the full RGB565 frame and uses `cloud_raw.json`; JPEG sends the
recorded compressed size and uses the corresponding `cloud_q*.json`.

## Simulation model

* Classifications start every interval; capture, resize, preprocessing and
  inference use pooled experiment 5 local means. A new classification can run
  while an earlier transmission is queued or in progress. Encoding starts
  after a positive HI decision and uses pooled per-quality means; missing
  intermediate qualities are linearly interpolated. Encoding and later
  classifications may overlap in this synthetic model.
* The default decision applies softmax to the edge logits and requests an
  offload when top-1 confidence is **at or below** the threshold.
* At decision time, an image is admitted only if the edge has enough current
  unreserved airtime for all its data fragments and metadata. That airtime is
  reserved immediately. Results and images share a FIFO transmission queue;
  reservations prevent later images from committing the same airtime. Failed
  images release their unused reservation and queue an edge-result fallback.
* Both budgets start at 972 seconds, replenish by 5.4 seconds at each 60-second
  boundary and cap at 972 seconds. Airtime is charged to the edge for each
  transmission and to the receiver for each ACK. Initial edge-result
  transmissions wait for sufficient budget. **By design**, retries and receiver
  ACKs can drive their respective budgets negative, as requested; this is a
  simulation rule, not the normal firmware duty-cycle enforcement.
* The packet model is currently SF7 only and uses the firmware
  SF7/BW500/CR4/5 airtime formula, 11-byte
  packet headers, 244-byte image fragments, an ACK per packet, and the 53-byte
  timed metadata packet. The ACK for a lost data packet is not sent. Data or
  ACK loss triggers the measured ACK timeout and a retry. Exhausting image
  retries queues the edge result; exhausting result retries yields no delivered
  result. A packet that arrives but whose ACK is lost counts as undelivered
  unless subsequently acknowledged; duplicate receiver delivery is not modeled.
* Mean successful fragment time is calculated before simulation by pooling
  delivered, retry-free JPEG transfers, excluding duty waits and dividing their
  sender elapsed time by their data fragment count. Its measured non-airtime
  overhead is applied per successful image or metadata packet, in addition to
  the packet's actual calculated airtime. Result packets use the pooled
  retry-free local ACK wait. Losses, retries and ACK airtime are simulated
  separately, not added to the measured fragment mean a second time.
* A successfully transferred image incurs pooled cloud decode and inference
  time for its quality, interpolated when necessary. Cloud processing can
  overlap other events. The simulation drains the queue and finishes cloud
  processing after the final classification.

The measured means describe the particular hardware and runs above; timings
are approximations, not measured per-image latencies. The receiver-to-laptop
forwarding and control traffic are not modeled.

## Results

`config.json` records sources, parameters and derived timing means.
`summary.csv` compares configurations. Each configuration has `results.json`,
`summary.json` and `budget.csv`. Each result retains the complete edge record,
the complete selected-quality cloud record **only after successful offload**,
decision and delivery flags, confidence, timing, budget and error information.
`offload_attempted` distinguishes budget rejection from transmission failure.
Input loading and result-file writing are handled by [hi_io.py](hi_io.py).

`accuracy_delivered` excludes undelivered results; `accuracy_all` counts them
as incorrect. Summaries also include edge/cloud accuracy among delivered
results, offload and missed-offload counts, budget fallbacks, failed transfers,
airtime, retries, peak pending transmissions and delivery latency.

By default, each threshold gets a budget-over-time plot with all qualities, an
accuracy-by-quality plot and an offload-rate-by-quality plot. The plotted edge
budget trace is sampled at approximately the classification interval and at
transfer completions; refill boundaries are included explicitly. Budget and
decision calculations themselves use all packet events.

The accuracy plot also shows edge and raw-cloud overall accuracy from the
selected experiment 3 run's `metrics.csv`, over that run's full dataset. These
reference lines do not change when `--count` selects a subset. The default
accuracy axis is limited to 0.8–1.0, so values outside that range are clipped.
The baseline values are recorded in `config.json`.

## Plugins

Select an importable policy using `--decision my_module:MyPolicy`. Its
constructor receives the configured threshold; `decide(edge_record, confidence,
state)` must return a Boolean. `state` is a `DecisionState` containing the
current time, edge and receiver budgets, unreserved edge budget, queue length
and selected quality. Ensure the module is on `PYTHONPATH`.

Choose another importable plotting module with `--plotter my_plotter`. It must
provide `plot_results(runs, output_dir)`, where each run has `threshold`,
`summary`, and the sampled `(time_s, edge_budget_s)` trace. `--no-plots`
disables plotting.

## Tests

```powershell
python -m pytest -q experiments\6_HI_synthesis\tests
```
