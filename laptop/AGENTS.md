# UART Protocol From Firmware

Use these instructions when changing the laptop UART receiver or image parser.

## Transport

- UART is binary, not line-delimited. Read it as a byte stream; do not decode image data as text.
- Multi-byte integer fields are unsigned big-endian.
- The current protocol version is `2`; reject other versions.
- Inference result records are forwarded immediately.
- Images are buffered by the receiver until every LoRa fragment and its trailing metadata packet have been received.
- The laptop receives no individual LoRa fragments or ACK records.
- Firmware now requires LoRa payload CRC and retains partial image state after
  rejected fragments so retransmissions can recover. This changes radio airtime
  slightly, not the UART record layout. Both endpoints must use the same profile.

## UART Result Record

The receiver forwards the original LoRa result packet unchanged.

Header, 11 bytes:

| Offset | Size | Value |
| --- | --- | --- |
| 0 | 2 | `LR` (`0x4C 0x52`) |
| 2 | 1 | Protocol version: `2` |
| 3 | 1 | Type: `1` (result) |
| 4 | 2 | Result message ID |
| 6 | 2 | Fragment index: `0` |
| 8 | 2 | Fragment count: `1` |
| 10 | 1 | Payload length |

Result payload: UTF-8 label length (1 byte), label bytes, then confidence per-mille (2 bytes; `0..1000`). Total record length is `11 + payload_length`.

## UART Image Record

One image record contains a 20-byte header, the complete image body, and a UTF-8 JSON object immediately after the body.

| Offset | Size | Value |
| --- | --- | --- |
| 0 | 2 | `LU` (`0x4C 0x55`) |
| 2 | 1 | Protocol version: `2` |
| 3 | 1 | Type: `2` (image) |
| 4 | 2 | Image number/message ID |
| 6 | 2 | Width: `224` |
| 8 | 2 | Height: `224` |
| 10 | 1 | Image format: `1` RAW RGB565, `2` JPEG |
| 11 | 1 | JPEG quality (`0` for RAW) |
| 12 | 4 | Image body length |
| 16 | 4 | JSON metadata length |
| 20 | body length | Original image bytes |
| 20 + body length | metadata length | UTF-8 JSON measurement object |

RAW bodies are exactly `224 * 224 * 2 = 100352` bytes. JPEG bodies vary in length. The receiver accepts image bodies up to `200704` bytes. Preserve image bytes exactly. The edge captures at 320x240, center-crops to 240x240 and bilinearly resizes once to 224x224; inference and all transmitted variants use this same RGB565 frame. The ImageWoof model from main expects int8 `[1, 3, 224, 224]` (NCHW). Inference confidence is the softmax probability of the winning class.

The JSON object contains:

```json
{
  "image_number": 7,
  "image_size_bytes": 100352,
  "transfer_duration_ms": 45000,
  "image_type": "RAW",
  "jpeg_quality": null,
  "compression_ratio": 1.0,
  "raw_size_bytes": 100352,
  "sender_elapsed_ms": 45120,
  "data_retries": 1,
  "data_ack_timeouts": 1,
  "ack_timeout_ms": 5000,
  "expected_retry_delay_ms": 5000
}
```

`transfer_duration_ms` is measured by the receiver from arrival of the first image fragment through arrival of the final fragment. It includes time spent retrying fragments. `sender_elapsed_ms` is the edge's separate elapsed measurement from first transmission until the final fragment ACK. Clocks are not synchronized, so keep these measurements distinct. `compression_ratio` is uncompressed RGB565 size divided by transmitted body size (RAW is `1.0`).

`data_retries` counts additional data-fragment send attempts; `data_ack_timeouts`
counts completed data transmissions whose ACK wait expired. A failed radio send
can cause a retry without an ACK timeout. Metadata/control retries are excluded
because these happen outside the image timing interval. `ack_timeout_ms` is the
edge's configured per-attempt ACK deadline. `expected_retry_delay_ms` equals
`data_ack_timeouts * ack_timeout_ms`: a nominal timeout contribution, not a
measured total retry penalty or a correction to transfer duration. Additional
airtime, driver delays, duty pacing, and successful ACK turnaround also affect
elapsed time.

All four retry fields must be present together with nonnegative integer counts,
`data_ack_timeouts <= data_retries <= 65535`, and a positive uint32 ACK timeout.
Reject inconsistent products and partial/invalid retry metrics. Legacy records
without any retry fields remain accepted with a warning; their database columns
remain SQL NULL, not zero. New retry-free images explicitly report zero counts.
The laptop migrates `raw_images` with four matching nullable columns and preserves
the JSON in `processed_data.transmission_metadata`. Historical rows are not
backfilled from inferred timing.

LoRa image metadata now supports an 18-byte payload: the original 10 bytes
(size uint32, format uint8, quality uint8, sender elapsed uint32), followed by
data retries uint16, data ACK timeouts uint16, and ACK timeout uint32.
The updated receiver also accepts the legacy 10-byte payload.
The UART JSON maximum is 512 bytes; both firmware endpoints and the laptop must
be updated together before collecting new retry-aware experiments.

The shared firmware helper `message_format_image_measurements` formats RAW and
JPEG measurements consistently and enforces the JSON buffer limit. Its native
protocol tests cover exact JSON output, legacy omission of unknown retry fields,
truncation, and maximum-width counters. Keep the laptop's 512-byte limit aligned
with `MESSAGE_MAX_METADATA_SIZE` in the shared message header.

The edge sends one RAW image and JPEG images at quality `100` (no additional compression), `90, 80, 70, 60, 50, 40, 30, 20, 10, 8, 6, 4, 2` for each captured frame. Each transmission has a unique image number.

## Validation and Throughput

Reject malformed headers, unsupported protocol versions or image formats, unexpected dimensions/body sizes, invalid metadata JSON, mismatched metadata, and incomplete serial reads. Read the image body and metadata incrementally.

At 115200 baud, a full RAW image plus header and JSON takes about 8.8 seconds, excluding USB buffering overhead. Use a serial timeout comfortably above that value (and allow for JPEG records up to the maximum body size). Both firmware endpoints and the laptop must be updated together; the current parser rejects the former 320x240 records. Previously stored database rows keep their original dimensions and measurements.

## Laptop-Triggered Experiments

The edge boots into idle and does not capture automatically. Each START captures one frame, sends the inference result and all 15 RAW/JPEG variants at 224x224, sends a terminal status, and returns to idle.

Run from the laptop directory:

```powershell
.\start-windows.ps1 -SerialPort COM8 -StartExperiment -LogFile experiment.log
```

Use the receiver's **data** CDC COM port (interface 1), not its console port. If PostgreSQL is already running, add `-SkipDocker`. With a configured Python environment and `SERIAL_PORT`/`DB_*` variables, the equivalent command is `python -m src.receiver --start`.

Without `-StartExperiment` / `--start`, the laptop only listens; it does not trigger a capture. Only one process may open the data COM port at a time. The launcher checks database connectivity before sending START. Success requires a COMPLETE status and all 15 distinct variants successfully processed and committed. Failure returns a nonzero exit code; already stored records are retained.

The default experiment timeout is 43200 seconds (12 hours, `-ExperimentTimeout` or `--experiment-timeout`) to allow SF12 duty-cycle pacing. Timeout or Ctrl+C stops the laptop listener, **not** the edge experiment. Allow the edge to finish before attempting another run. The prepared firmware uses 433.92 MHz, BW500, CR4/5, preamble8, configured PA_BOOST 2 dBm and conservative 9% per-device duty pacing under Denmark's 10% ceiling. Antenna gain/ERP verification is required before RF tests; see [the firmware SRD profile](../firmware/edge/README.md#danish-srd-profile-hardware-verification-required). A fresh SF7 baseline must use these same settings except SF.

### Control Records

START uses the same 11-byte `LR` header as a result, with type `5`, a laptop-generated 16-bit command ID, fragment index `0`, fragment count `1`, and payload length `0`. The receiver parses partial USB writes and relays START over LoRa, retrying up to three times with a ten-second response wait after transmission. The driver may delay a transmission to satisfy its per-device duty budget.

Status uses an `LR` header with type `6`, the START command ID, fragment index `0`, fragment count `1`, and a one-byte payload:

| Code | Meaning |
| --- | --- |
| 1 | Accepted |
| 2 | Complete |
| 3 | Failed (one or more capture/inference/encoding/transmission steps failed) |
| 4 | Busy (another command is active) |
| 5 | Unreachable (receiver could not get a START response) |

The receiver acknowledges edge status packets over LoRa with ACK type `3`, the command ID, fragment index equal to the status code, and fragment count `65535`. This reserved count exceeds the maximum possible image fragment count, keeping these ACKs distinct from image fragment ACKs. The edge retries status delivery up to three times. Duplicate START commands with the most recent command ID return its existing status without capturing again; deduplication is in RAM and resets on reboot. New runs use new command IDs. Image numbers remain independent of command IDs.
