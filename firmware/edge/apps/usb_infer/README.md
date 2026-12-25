# USB inference app

Standalone ESP-IDF project for the XIAO ESP32-S3 Sense. The laptop uploads one 224x224
RGB565 frame over USB, the board runs an embedded int8 ImageWoof model with
TFLite-Micro and returns the class scores and timings over the same USB link.
Experiment 3 (`experiments/3_Jpge_Edge_VS_Cloud_Accuracy`) uses it to run inference on the
real device instead of emulating it on the laptop.

There is no LoRa, camera or JPEG code in this app.

## USB ports

The board enumerates two CDC ports on one USB-C cable (on Windows typically two
consecutive COM ports; port 0 prints the boot banner).

| CDC port | Use |
| --- | --- |
| 0 | Console / `ESP_LOG`. Open it to see the model CRC, the tensor arena use and one line per request. |
| 1 | Binary request/response protocol below. Do not open it with a terminal. |

## Protocol (CDC port 1)

All integers are little-endian. The frame is 224x224 pixels, RGB565 big-endian
(high byte first), 100352 bytes. `payload_crc32` and `model_crc32` are the standard
zlib CRC-32 (`zlib.crc32` in Python); `crc32("123456789") == 0xCBF43926`.

Requests (host to device), each starting with a 4-byte ASCII magic:

| Request | Layout | Size |
| --- | --- | --- |
| `IMG1` | `magic[4] \| seq u32 \| payload_len u32 \| payload_crc32 u32`, then `payload_len` bytes | 16 + payload |
| `IMG2` | Same as `IMG1`, requesting probabilities and logits | 16 + payload |
| `INF1` | `magic[4] \| seq u32` | 8 |

Responses (device to host); `seq` echoes the request:

| Response | Layout | Size |
| --- | --- | --- |
| `RES1` | `magic[4] \| seq u32 \| status u8 \| top_class u8 \| reserved u16 (=0) \| preprocess_us u32 \| invoke_us u32 \| scores float32[10]` | 60 |
| `RES2` | `RES1` fields with magic `RES2`, followed by `logits float32[10]` | 100 |
| `NFO1` | `magic[4] \| seq u32 \| frame_bytes u32 (=100352) \| model_bytes u32 \| model_crc32 u32 \| num_classes u8 \| features u8 \| reserved u8[2] (=0)` | 24 |

`IMG1` receives `RES1`; `IMG2` receives `RES2`. Status: 0 OK, 1 BAD_LENGTH (`payload_len != 100352`), 2 BAD_CRC,
3 INFERENCE_FAILED. For any non-OK status every field after `seq` is zero.
`scores` are the softmax probabilities, `top_class` is the argmax (the first index wins
ties), `preprocess_us` is the RGB565 to int8 conversion and `invoke_us` the TFLite-Micro
`Invoke()`, both measured on the device. `logits` are the dequantized model outputs:
`(int8_value - output_zero_point) * output_scale`, before softmax.

`INF1` returns the size and CRC-32 of the exact `.tflite` bytes embedded in the
firmware, so the host can check which model it is talking to. Feature bit 0 indicates
support for `IMG2`/`RES2`; older firmware reports zero in this reserved byte.

Behaviour the host can rely on:

- Exactly one response per recognised request.
- The parser scans for the next magic byte by byte, so garbage and aborted uploads are
  skipped. A request with a wrong `payload_len` is answered with BAD_LENGTH without
  buffering the payload, and the parser resynchronises on the following bytes.
- A partial request is abandoned after 2 s without new bytes. After interrupting an
  upload, wait more than 2 s before sending the next request; otherwise the new bytes
  are consumed as the rest of the old payload and answered with BAD_CRC.
- Send the next request only after the response to the previous one has arrived, and
  match responses by `seq`. The RX buffer cannot hold a second frame during inference.

Golden vectors and the parser are covered by the host test
`components/usb_infer_protocol/tests/test_usb_infer_protocol.c`
(`firmware/tools/verify-firmware.ps1 -SkipFirmware`).

## Build

The model is not stored in the project. Pass the int8 `.tflite` with `USB_INFER_MODEL`
(default: `ImageWoofTraining/gen/imagewoof_model.tflite`, which is the `mnv2_050` model).
Use an absolute path (in PowerShell, quote the `-D` argument as shown, otherwise it is split at the
drive colon); the configure step fails if the file does not exist. The model is
converted to `models_generated.c` in the build directory and is regenerated whenever the
`.tflite` changes.

```powershell
cd firmware\edge\apps\usb_infer
idf.py --preset usb_infer build
# another model, for example MobileNetV4 small:
$repoRoot = (git rev-parse --show-toplevel).Trim()
$model = Join-Path $repoRoot 'ImageWoofTraining\gen\mnv4_small\imagewoof_model.tflite'
idf.py --preset usb_infer "-DUSB_INFER_MODEL=$model" build
```

Models must take an int8 `[1,3,224,224]` input and return int8 `[1,10]` logits. The
operator set covers the three Experiment 3 models (`mnv2_050`, `mnv4_small` and the custom
CNN): TRANSPOSE, CONV_2D, MAX_POOL_2D, DEPTHWISE_CONV_2D, SUM, RESHAPE, MUL,
FULLY_CONNECTED, PAD, ADD, QUANTIZE and DEQUANTIZE. Use a separate build directory
(`-B`) per model to keep the builds side by side.

The tensor arena lives in PSRAM; its size is set in `idf.py menuconfig` under
"USB inference app" (default 4 MiB). The bytes actually used are logged on CDC port 0 at
boot and on every `INF1` request. The app partition is 6 MB (`partitions.csv`), enough
for the 2.9 MB `mnv4_small` model.

## Flash

Flash over the board's USB port with the usual ESP-IDF workflow (hold BOOT while
plugging in if the board does not enter download mode):

```powershell
idf.py --preset usb_infer -p COM7 flash
```

After the reset both CDC ports enumerate; use port 0 for `idf.py monitor` and port 1 for
the protocol.

## Use from Experiment 3

The host opens CDC port 1 and sends `INF1` to confirm the model CRC and `IMG2` support.
For each image it sends the 100352-byte RGB565 frame in an `IMG2` request and reads
the 100-byte `RES2`. Rebuild and flash this firmware before using the updated runner;
older firmware cannot provide logits. Legacy `IMG1`/`RES1` clients remain supported.
