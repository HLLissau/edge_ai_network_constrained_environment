# Edge firmware

## Purpose

ESP-IDF applications for the ESP32-S3 edge device, including on-device image
classification and LoRa transmission.

## Prerequisites

- An ESP32-S3 edge board and an active
  [ESP-IDF environment](https://docs.espressif.com/projects/esp-idf/en/latest/esp32s3/get-started/index.html).
- A model exported through [ImageWoofTraining](../../ImageWoofTraining/README.md)
  where required by the selected application.
- An RFM96W radio and a compatible receiver for LoRa applications. See the
  [wiring guide](docs/HARDWARE_SETUP.md) and
  [shared radio profile](../common/lora_profile/README.md).

## Build and flash

Find the board's flash port in Device Manager under **Ports (COM & LPT)** and
replace `EDGE_FLASH_PORT` below. From the repository root, build the baseline:

If needed, enter boot mode by holding BOOT while pressing RESET or reconnecting USB, then release BOOT and recheck the port.

```powershell
Set-Location firmware\edge
idf.py --preset infer_only -p EDGE_FLASH_PORT build flash
```

For the image-transfer experiment, use the standalone project and match its
`sf7` or `sf12` preset on the receiver:

```powershell
Set-Location firmware\edge\apps\lora_experiment
idf.py --preset sf7 -p EDGE_FLASH_PORT build flash
```

Run each example from the repository root. See the
[USB inference guide](apps/usb_infer/README.md) for the separate device
accuracy app and model selection.

## Use and verification

For the image-transfer and USB-inference apps, CDC 0 carries logs and CDC 1
carries protocol data; identify the ports after flashing. Run
`idf.py --preset PRESET -p LOG_PORT monitor` from the relevant project
directory to view logs.

See [Experiment 1](../../experiments/1_LoRa_Transfer_Timing/README.md) for
LoRa timing and [Experiment 3](../../experiments/3_Jpge_Edge_VS_Cloud_Accuracy/README.md)
for USB inference. The [firmware verification guide](../common/lora_profile/README.md#host-validation)
covers host tests and builds.
