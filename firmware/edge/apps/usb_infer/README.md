# USB inference app

## Purpose

Run an int8 model on the ESP32-S3 using frames uploaded over USB. The app
returns class probabilities, logits and inference timings; it does not use
LoRa or the camera.

## Prerequisites

- An ESP32-S3 board, an active ESP-IDF environment and an exported int8
  TFLite model. The model must accept `[1, 3, 224, 224]` and produce
  `[1, 10]` int8 logits.
- A model at `ImageWoofTraining/gen/imagewoof_model.tflite`, or an absolute
  path to another model. The app uses PSRAM for its tensor arena.

## Build and flash

Find the board's flash port in Device Manager under **Ports (COM & LPT)** and
replace `EDGE_FLASH_PORT` below. From the repository root:

```powershell
Set-Location firmware\edge\apps\usb_infer
idf.py --preset usb_infer -p EDGE_FLASH_PORT build flash
```

To select another model, use its absolute path and rebuild before flashing:

```powershell
$model = (Resolve-Path 'PATH_TO_MODEL.tflite').Path
idf.py --preset usb_infer "-DUSB_INFER_MODEL=$model" -p EDGE_FLASH_PORT build flash
```

## Use and verification

CDC 0 is the log port; CDC 1 is the binary protocol port. Identify them after
the board restarts. [Experiment 3](../../../../experiments/3_Jpge_Edge_VS_Cloud_Accuracy/README.md)
uses CDC 1 to verify the flashed model and run inference.

The protocol sends 224 x 224 big-endian RGB565 frames. Requests and responses
are specified in [usb_infer_protocol.h](components/usb_infer_protocol/include/usb_infer_protocol.h);
the host client is [edge_device.py](../../../../experiments/3_Jpge_Edge_VS_Cloud_Accuracy/edge_device.py).
Send one request at a time; after an interrupted upload, wait over two seconds
before sending another request.

The tensor arena size can be changed through `idf.py menuconfig`. Host tests
are included in the [firmware verification script](../../../tools/verify-firmware.ps1).
