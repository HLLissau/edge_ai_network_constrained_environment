# UART Protocol From Firmware

Use these instructions when changing the laptop UART receiver or image parser.

## Transport

- UART is binary, not JSON and not line-delimited.
- Read from the serial port as a byte stream. Do not decode the stream as UTF-8.
- All multi-byte integer fields are unsigned big-endian.
- The receiver forwards inference results immediately.
- The receiver buffers raw-image LoRa fragments and emits one complete image package only after all fragments have arrived and been acknowledged.

## UART Records

Two record magics identify records in the byte stream.

### Inference Result Record

The receiver forwards the original LoRa result packet unchanged.

Header, 11 bytes:

| Offset | Size | Value |
| --- | --- | --- |
| 0 | 2 | `LR` (`0x4C 0x52`) |
| 2 | 1 | Protocol version: `1` |
| 3 | 1 | Type: `1` (result) |
| 4 | 2 | Result message ID |
| 6 | 2 | Fragment index: `0` |
| 8 | 2 | Fragment count: `1` |
| 10 | 1 | Payload length |

Result payload:

| Offset | Size | Value |
| --- | --- | --- |
| 0 | 1 | UTF-8 label length |
| 1 | N | UTF-8 inference label |
| 1 + N | 2 | Confidence in per-mille, range `0..1000` |

The complete result record length is `11 + payload_length`.

### Compact Inference Result Batch

The legacy LR v1 path also forwards type `8` packets unchanged. The packet must be
unfragmented (`fragment_index=0`, `fragment_count=1`). Its payload is:

| Offset | Size | Value |
| --- | --- | --- |
| 0 | 1 | Record count, range `1..34` |
| 1 + 7N | 4 | Image ID, unsigned big-endian |
| 5 + 7N | 1 | ImageWoof class index (`0..9`) |
| 6 + 7N | 2 | Confidence per-mille, unsigned big-endian (`0..1000`) |

Class indices follow the model output order: Shih-Tzu, Rhodesian Ridgeback, Beagle,
English Foxhound, Border Terrier, Australian Terrier, Golden Retriever, Old English
Sheepdog, Samoyed, Dingo. Each record is 7 bytes; the maximum payload is 239 bytes
(250 bytes including the LR header).

### Complete Raw Image Record

The receiver writes this 16-byte header followed immediately by the complete image body.

| Offset | Size | Value |
| --- | --- | --- |
| 0 | 2 | `LU` (`0x4C 0x55`) |
| 2 | 1 | Protocol version: `1` |
| 3 | 1 | Type: `2` (raw image) |
| 4 | 2 | Image message ID |
| 6 | 2 | Width: `320` |
| 8 | 2 | Height: `240` |
| 10 | 1 | Pixel format: `1` (RGB565) |
| 11 | 1 | Reserved, currently `0` |
| 12 | 4 | Image body length: `153600` |
| 16 | body length | Raw RGB565 image bytes |

RGB565 pixels are two bytes per pixel. The body has `320 * 240 * 2 = 153600` bytes. Preserve raw bytes exactly; do not assume a text encoding.

## LoRa Reliability

The edge sends the image as 630 LoRa fragments, each with up to 244 image bytes. The receiver sends an ACK for each accepted fragment. The edge retries a fragment up to three times if its ACK is missing. Only a fully reassembled image is emitted on UART.

The laptop does not receive ACK records or individual image fragments. It should still reject malformed headers, unsupported protocol versions, unexpected image lengths, and incomplete serial reads.

## Expected Throughput

At 115200 baud, a 153616-byte image record takes roughly 13.3 seconds to arrive over UART, excluding serial buffering overhead. Use a read timeout comfortably above this value and parse incrementally.
