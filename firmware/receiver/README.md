# Receiver firmware

## Purpose

ESP-IDF applications for the ESP32-S3 receiver. They receive LoRa traffic
from the edge and forward it to the laptop over USB.

## Prerequisites

- An ESP32-S3 receiver, RFM96W radio and USB connection. See the
  [wiring guide](docs/HARDWARE_SETUP.md).
- An active
  [ESP-IDF environment](https://docs.espressif.com/projects/esp-idf/en/latest/esp32s3/get-started/index.html).
- Compatible edge firmware using the same
  [LoRa profile](../common/lora_profile/README.md); matching radio settings do
  not make the baseline and image-transfer protocols interchangeable.

## Build and flash

Find the board's flash port in Device Manager under **Ports (COM & LPT)** and
replace `BRIDGE_FLASH_PORT` below. From the repository root, build the baseline:

If needed, enter boot mode by holding BOOT while pressing RESET or reconnecting USB, then release BOOT and recheck the port.

```powershell
Set-Location firmware\receiver
idf.py --preset bridge_v1 -p BRIDGE_FLASH_PORT build flash
```

For the image-transfer experiment, use the standalone project and match its
`sf7` or `sf12` preset on the edge:

```powershell
Set-Location firmware\receiver\apps\bridge_v2
idf.py --preset sf7 -p BRIDGE_FLASH_PORT build flash
```

Run each example from the repository root. Receiver configuration is set
through the project's `sdkconfig.defaults` and `idf.py menuconfig`.

## Use and verification

After flashing the image-transfer bridge, CDC 0 carries logs and CDC 1
forwards protocol data. Identify the ports after the board restarts; use
`idf.py --preset PRESET -p LOG_PORT monitor` for logs.

See [Experiment 1](../../experiments/1_LoRa_Transfer_Timing/README.md) for the
measurement workflow and the
[firmware verification guide](../common/lora_profile/README.md#host-validation)
for host tests and builds.
