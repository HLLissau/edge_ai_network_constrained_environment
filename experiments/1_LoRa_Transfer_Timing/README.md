# Experiment 1: LoRa transfer timing with laptop-uploaded frames

The laptop uploads ImageWoof validation frames to the edge board over USB. The edge
sends each frame over LoRa to the bridge, and the runner records where the time goes:
encoding, LoRa airtime, duty-cycle waits, ACK waits, reassembly and USB forwarding.

```text
laptop --USB CDC1 (IMG1)--> edge lora_experiment --LoRa--> bridge_v2 --USB CDC1 (LU/LR)--> laptop
```

Each upload is the 224x224 big-endian RGB565 frame defined in
[frames.py](../../ImageWoofTraining/frames.py), the same frame used by Experiments 1–3.
For every upload the edge first runs the **local path**: it classifies the frame with
its on-device model and sends the existing single-result packet (label and confidence)
to the bridge over LoRa, using stop-and-wait with an ACK. It then runs the full sweep: the RAW frame,
then JPEG (software `jpge`) at qualities 100, 90, 80, 70, 60, 50, 40, 30, 20, 10, 8,
6, 4 and 2. That is 15 LoRa image transfers per upload. Unless `--skip-cloud` is
given, the laptop decodes each image that arrives and classifies it with the cloud
model, one image at a time, and times both steps.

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
If a later flash cannot find the port, hold BOOT while resetting the board. If the
board's COM ports do not appear after flashing over the native USB port, the board did
not leave the bootloader. Reset it with `python -m esptool --chip esp32s3 -p <port>
--after watchdog_reset chip_id` (or press RST). The camera START path sends compact
type-8 inference batches. Each packet has
the standard 11-byte LR header and a payload containing a count followed by 7-byte
records (`image_id u32 BE`, ImageWoof `class_index u8`, `confidence_per_mille u16 BE`).
The ten class indices follow the model order (`Shih-Tzu`, `Rhodesian Ridgeback`, `Beagle`,
`English Foxhound`, `Border Terrier`, `Australian Terrier`, `Golden Retriever`,
`Old English Sheepdog`, `Samoyed`, `Dingo`). A packet holds at most 34 records. The
configurable camera capture count defaults to 1, preserving one capture per START;
counts 1–33 send a final partial batch, and 34 sends a full batch. To opt in to full
batches, set `LORA_CAMERA_RESULT_BATCH_CAPTURE_COUNT` to 34 in `idf.py menuconfig`
under “LoRa experiment profile”. Storage is bounded to one 34-entry batch; the image
sweep uses the final captured frame. The USB-upload path continues to send the original
single type-1 result and `LOC1` report; batching does not replace the Experiment 1
sweep protocol. While a camera experiment is running, uploads are refused with BUSY and
the runner retries.

## Run

```powershell
python -m pip install -r experiments\1_LoRa_Transfer_Timing\requirements.txt
python experiments\1_LoRa_Transfer_Timing\run_experiment.py --edge-port COM7 --bridge-port COM9 `
    --limit-per-class 1 --run sf7-pilot
```

| Option | Meaning |
|---|---|
| `--settings`, `--run`, `--output` | Shared experiment settings and output selection. Re-use `--output` to resume; samples already in `transfers.csv` are skipped. Runs made before the local path and cloud timing columns existed cannot be resumed. |
| `--input` | Labelled image folder (default: the dataset in the settings) |
| `--limit-per-class N` | Upload at most N images per class |
| `--skip-cloud` | Do not decode and classify the received images (no TensorFlow needed) |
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

Output goes to `experiments/1_LoRa_Transfer_Timing/experiments/<profile>/<run>/`.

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
| `laptop_variant_ms` | laptop | Previous variant report (or the local-path report, for the first variant) until this image arrived on the laptop |
| `report_unix_s` | laptop | Unix time at which the edge's VAR1 report for this variant arrived, i.e. when the edge finished it. Gives elapsed time across a run (including resumed runs) for the sustained result-delivery rate and the measured airtime share |
| `cloud_decode_ms` | laptop | Decoding the received JPEG, or expanding RAW RGB565, to 224x224 RGB |
| `cloud_infer_ms` | laptop | One cloud-model `predict` call on that single image, after a warm-up call. Includes Keras call overhead |

`received`, `prediction`, `correct` and `cloud_confidence` show whether the bridge
forwarded the image and how the cloud model classified it. `metrics.csv` gives
per-variant means, the delivery rate and accuracy. `run.json` records the ports and
options.

`local.csv` has one row per upload, for the local path. The edge reports it in a LOC1
record before the sweep starts:

| Column | Source | Meaning |
|---|---|---|
| `edge_status` | edge | `delivered`, `inference_failed` or `lora_failed` |
| `report_unix_s` | laptop | Unix time at which the LOC1 record arrived |
| `edge_prediction`, `edge_confidence`, `correct` | edge | On-device prediction (the label forwarded by the bridge, if it arrived) and its softmax confidence |
| `edge_preprocess_us` | edge | RGB565 frame to quantised int8 input tensor |
| `edge_invoke_us` | edge | Model invocation |
| `result_initial_wait_us` | edge | Result ready until its first TX starts (waiting for duty budget, if spent) |
| `result_airtime_us` | edge | Calculated airtime of all result transmissions, including retries |
| `result_duty_wait_us` | edge | Waits for duty budget before retransmissions |
| `result_ack_wait_us` | edge | Time spent waiting for the result ACK |
| `result_retries`, `result_ack_timeouts` | edge | Result retransmissions and ACK timeouts |
| `edge_local_total_us` | edge | Start of preprocessing until the result ACK |
| `forward_us` | bridge | Writing the result packet to the laptop over USB |
| `laptop_local_ms` | laptop | Upload accepted until the result packet arrived on the laptop |

The bridge forwards a result to the laptop before it sends the ACK, so a delivered
result has reached the laptop. `local_metrics.csv` gives the means over delivered
results, the delivery rate and on-device accuracy.

Edge and bridge clocks are not synchronised. Each duration is measured on one clock.

## Wire protocols

[lora_link.py](lora_link.py) documents the records:
- IMG1, UPL1, LOC1, VAR1 and END1 on the edge upload port.
- LU images and LR packets on the bridge, including type 1 legacy inference results,
  type 8 compact inference batches, and type 7 forward reports.

The firmware encoders are in
[upload_protocol.h](../../firmware/edge/apps/lora_experiment/components/lora_exp_upload/include/upload_protocol.h)
and
[message_protocol.h](../../firmware/common/message_experiment/include/message_protocol.h).

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest experiments\1_LoRa_Transfer_Timing\tests
```

The tests use the firmware's golden bytes and fake serial ports. They have not been
validated on hardware.
