# Experiment 5: LoRa transfer timing with laptop-uploaded frames

The laptop uploads ImageWoof validation frames to the edge board over USB. The edge
sends each frame over LoRa to the bridge, and the runner records where the time goes:
encoding, LoRa airtime, duty-cycle waits, ACK waits, reassembly and USB forwarding.

```text
laptop --USB CDC1 (IMG1)--> edge lora_experiment --LoRa--> bridge_v2 --USB CDC1 (LU/LR)--> laptop
```

Each upload is the 224x224 big-endian RGB565 frame defined in
[frames.py](../../ImageWoofTraining/frames.py), the same frame used by Experiments 1–3.
For every upload the edge runs the full sweep: the RAW frame, then JPEG (software
`jpge`) at qualities 100, 90, 80, 70, 60, 50, 40, 30, 20, 10, 8, 6, 4 and 2. That is
15 LoRa transfers per image. No inference runs on the edge for uploaded frames.
Optionally, the cloud classifier from the experiment settings classifies each image
that arrives.

## Hardware and firmware

Connect both boards to the same laptop through their native USB ports, and flash the
**same SF preset** on both boards (from `firmware\edge\apps\lora_experiment` and
`firmware\receiver\apps\bridge_v2`):

```powershell
idf.py --preset sf7 build flash      # or --preset sf12
```

Each board shows up as two COM ports:

| Board | CDC 0 | CDC 1 |
|---|---|---|
| edge `lora_experiment` | log console | `--edge-port` (image upload) |
| bridge `bridge_v2` | log console | `--bridge-port` (forwarded images and reports) |

The edge firmware now uses TinyUSB, so its log moves from USB-Serial-JTAG to CDC 0.
If a later flash cannot find the port, hold BOOT while resetting the board. The
existing camera START path still works. While a camera experiment is running, uploads
are refused with BUSY and the runner retries.

## Run

```powershell
python -m pip install -r experiments\5_LoRa_Transfer_Timing\requirements.txt
python experiments\5_LoRa_Transfer_Timing\run_experiment.py --edge-port COM7 --bridge-port COM9 `
    --limit-per-class 1 --run sf7-pilot
```

| Option | Meaning |
|---|---|
| `--settings`, `--run`, `--output` | Shared experiment settings and output selection. Re-use `--output` to resume; samples already in `transfers.csv` are skipped. |
| `--input` | Labelled image folder (default: the dataset in the settings) |
| `--limit-per-class N` | Upload at most N images per class |
| `--skip-cloud` | Do not classify the received images (no TensorFlow needed) |
| `--batch-size` | Cloud classifier batch size |
| `--accept-timeout` | Seconds to wait for the edge to accept an upload (default 30) |
| `--variant-timeout` | Seconds to wait for each edge variant report (default 4 h) |
| `--bridge-grace` | Seconds to wait for bridge records after the sweep ends (default 5) |

The runner sends one image at a time and waits for the edge's END1 record before the
next upload. Expect long runs. Both radios use the airtime budget described in the
[LoRa profile README](../../firmware/common/lora_profile/README.md#duty-cycle-budget):
972 s of airtime, full at boot, with 5.4 s returned every minute. Transmissions only
wait once that budget is spent. RAW is 412 fragments, about 41 s of airtime at SF7 and
794 s at SF12. A fresh board therefore sends the first SF7 sweeps, or one SF12 RAW
image, without duty waits. After that, throughput is limited to 5.4 s of airtime per
minute, so each SF12 RAW image adds about 2.5 hours.

Output goes to `experiments/5_LoRa_Transfer_Timing/experiments/<profile>/<run>/`.

## Outputs

`transfers.csv` has one row per variant. The timing columns are:

| Column | Source | Meaning |
|---|---|---|
| `upload_ms` | laptop | Writing the 100 KB frame to the edge over USB (first variant only) |
| `edge_encode_us` | edge | JPEG encode, including allocating the output buffer; 0 for RAW |
| `edge_total_ms` | edge | Variant start (before encode) until the metadata ACK or failure |
| `edge_initial_wait_ms` | edge | Image ready until the first fragment's TX starts (waiting for duty budget, if the budget is spent) |
| `edge_airtime_ms` | edge | Calculated LoRa airtime of all data-fragment transmissions, including retries |
| `edge_tx_busy_ms` | edge | Measured time in the radio TX call (airtime plus 20 ms TX_DONE polling granularity) |
| `edge_duty_wait_ms` | edge | Waits for duty budget after the first fragment, until the last data fragment |
| `edge_ack_wait_ms` | edge | Time spent waiting for fragment ACKs |
| `sender_elapsed_ms` | edge | First data TX until the final data ACK |
| `data_retries`, `data_ack_timeouts` | edge | Fragment retransmissions and ACK timeouts |
| `transfer_duration_ms` | bridge | First until last received data fragment (reassembly window) |
| `receiver_metadata_wait_ms` | bridge | Last data fragment until the metadata packet arrived |
| `receiver_ack_duty_wait_ms`, `receiver_ack_airtime_ms` | bridge | Duty-budget wait and airtime of the bridge's ACKs during the transfer |
| `duplicate_fragments` | bridge | Retransmitted fragments that had already been received |
| `forward_us`, `forward_bytes` | bridge | Writing header, image and JSON to the laptop over USB, including the flush |
| `laptop_variant_ms` | laptop | Previous variant report (or upload acceptance) until this image arrived on the laptop |

`received`, `prediction` and `correct` show whether the bridge forwarded the image
and how the cloud model classified it. `metrics.csv` gives per-variant means, the
delivery rate and accuracy. `run.json` records the ports and options.

Edge and bridge clocks are not synchronised. Each duration is measured on one clock.

## Wire protocols

[lora_link.py](lora_link.py) documents the records:
- IMG1, UPL1, VAR1 and END1 on the edge upload port.
- LU images and LR packets on the bridge, including type 7, the forward report.

The firmware encoders are in
[upload_protocol.h](../../firmware/edge/apps/lora_experiment/components/lora_exp_upload/include/upload_protocol.h)
and
[message_protocol.h](../../firmware/common/message_experiment/include/message_protocol.h).

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest experiments\5_LoRa_Transfer_Timing\tests
```

The tests use the firmware's golden bytes and fake serial ports. They have not been
validated on hardware.
