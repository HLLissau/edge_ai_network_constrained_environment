# Shared LoRa radio profile

## Purpose

[lora_profile.h](include/lora_profile.h) defines common radio settings for
the edge and receiver firmware. Matching radio settings are necessary, but
different application protocols are not interchangeable.

The default profile uses 433.92 MHz, 500 kHz bandwidth, SF7, coding rate 4/5,
sync word `0x12`, 2 dBm conducted TX power, explicit headers and payload CRC.
The image-transfer apps provide matching `sf7` and `sf12` presets for both
boards.

## Duty-cycle budget

Transmitters use the airtime budget in
[lora_duty_budget.h](include/lora_duty_budget.h). By default it starts full at
972 seconds (9% of a three-hour window) and refills by 5.4 seconds each minute.
A transmission waits when the available budget cannot cover its airtime.
Window and refill settings are in [Kconfig](Kconfig).

The budget limits the long-term average, but permits bursts that can exceed a
shorter or sliding-window limit. Conducted TX power is not radiated power.
Verify the complete radio and antenna setup against applicable local rules
before transmitting; these defaults do not guarantee compliance.

## Configuration and use

The image-transfer apps can override the spreading factor through
`CONFIG_LORA_EXPERIMENT_SF`; select the same setting on both boards. Other
radio settings are shared. See the [edge](../../edge/README.md) and
[receiver](../../receiver/README.md) guides for build and flash instructions.

## Host validation

From the repository root, run host tests and firmware builds:

```powershell
powershell -ExecutionPolicy Bypass -File firmware\tools\verify-firmware.ps1
```

Use `-SkipFirmware` for host tests only or `-Target` to select builds. Firmware
builds require ESP-IDF; the USB inference build also requires an exported model.
Hardware testing is separate.
