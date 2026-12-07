# Shared LoRa radio profile

[lora_profile.h](include/lora_profile.h) defines the common, hardware-independent
radio settings used by the baseline, hello, and image-experiment firmware.
Both radio drivers use the same CRC, header, low-data-rate optimization, and
airtime assumptions.

| Parameter | Default |
|---|---|
| Frequency | 433.92 MHz |
| Bandwidth | 500 kHz |
| Spreading factor | SF7 |
| Coding rate | 4/5 |
| Sync word | 0x12 |
| TX power | 2 dBm conducted, PA_BOOST |
| Preamble | 8 symbols |
| Payload CRC | Enabled |
| Header | Explicit |
| TX duty-cycle limit | 9%, as an airtime budget (see below) |

Frequency and bandwidth are defined in integer Hz, with derived MHz/kHz
constants. Derive low-data-rate optimization from the effective SF and bandwidth.

The TX power is conducted power, not effective radiated power. Verify the
complete antenna and feed-line setup against the applicable local limits before
transmitting; the existing regulatory notes identify a 1 mW e.r.p. limit for
this band at bandwidths over 250 kHz.

## Experiment overrides

SF7 is the default. Only the image experiment can override it, through its
`CONFIG_LORA_EXPERIMENT_SF` setting (integer 7 to 12). The experiment config
headers map that selection to `LORA_PROFILE_EXPERIMENT_SF` before including
the profile. Include the experiment's `config.h` before `lora_profile.h` or
`lora_handler.h`; the config header rejects the reverse order. The provided
`sf7` and `sf12` presets select the same SF on both
devices. Select matching presets on edge and bridge. Other profile parameters
are fixed for all builds.

Applications use `LORA_PROFILE_RADIO_FIELDS` for static radio initialization;
board-specific SPI, pins and version checks stay local.

Flash matching firmware on both radios; old
firmware using the former 434 MHz / 125 kHz / CRC-off profile cannot be paired
with it. Shared RF settings do not make the baseline, image-experiment and
hello application protocols interchangeable.

## Duty-cycle budget

Every LoRa transmitter enforces the duty cycle with the airtime budget in
[lora_duty_budget.h](include/lora_duty_budget.h). This covers both the `lora_experiment`
driver and the baseline `common/lora` handler.
- The budget holds 9% of the window: 972 s for the default 3-hour window.
- It is full at boot.
- Every transmission spends its airtime. A TX timeout spends its full duration, which
  can push the budget below zero.
- Once per refill period (default 60 s), `capacity * period / window` (5.4 s) is
  returned, capped at the capacity.
- A packet only waits when the budget can't cover its airtime. It then waits until
  the refill boundary that makes enough budget available.

Two settings in the `LoRa duty-cycle budget` menuconfig menu (from
[Kconfig](Kconfig)) control the budget:
- `CONFIG_LORA_DUTY_WINDOW_MIN`, default 180
- `CONFIG_LORA_DUTY_REFILL_PERIOD_S`, default 60

Host tests without Kconfig use `LORA_PROFILE_DUTY_WINDOW_S` and
`LORA_PROFILE_DUTY_REFILL_PERIOD_S`. A duty percentage of 0 disables the limit for
the baseline handler.

The long-term average stays at 9%, but bursts are allowed. With the 3-hour window a
fresh board can transmit 972 s within one hour, which is 27% of that hour. That is
more than the 10% per hour that the regulatory notes describe. Set the window to 60
minutes to cap the initial burst at one hour's allowance. Even then, refills right
after a full burst can give up to about twice the hourly allowance within one
sliding hour.

The bridge only spends budget on ACKs, about 13% of the edge's data airtime, so in
practice it never runs out. If it did, an ACK could be held until the next refill
boundary, beyond `LORA_ACK_TIMEOUT_MS`, and the edge would retransmit.

## Image-transfer measurements

For a full 255-byte packet, calculated airtime is **99.904 ms at SF7** and
**1927.168 ms at SF12**, with an explicit header and payload CRC.

The firmware's `sender_elapsed_ms` measures from the first data transmission
until the final data ACK. It includes duty-cycle waits, ACK waits and retries;
it is not accumulated RF airtime. Image metadata omits SF; record the effective
radio settings alongside each run.

The `lora_experiment` metadata also carries an edge timing block. The bridge adds
its own timings to the forwarded JSON:
- edge: `edge_encode_us`, `edge_initial_wait_ms`, `edge_airtime_ms`, `edge_tx_busy_ms`,
  `edge_duty_wait_ms` and `edge_ack_wait_ms`
- bridge: `receiver_metadata_wait_ms`, `receiver_ack_duty_wait_ms`,
  `receiver_ack_airtime_ms` and `duplicate_fragments`

`transfer_duration_ms` spans the first to the last received data fragment. After
forwarding an image, the bridge sends an LR forward report (type 7, payload
`forward_us`, `forwarded_bytes`, big-endian) on the same USB port. The radio driver
accumulates airtime, TX-busy and duty-wait counters for these measurements. TX completion is polled every 20 ms (two FreeRTOS ticks), so TX-busy exceeds the calculated
airtime. See
[Experiment 5](../../../experiments/5_LoRa_Transfer_Timing/README.md) for the exact
definitions and the laptop upload path.

## Host validation

The repeatable check is [verify-firmware.ps1](../../tools/verify-firmware.ps1). From the
repository root it runs every host test below and builds all eight firmware variants:

```powershell
powershell -ExecutionPolicy Bypass -File firmware\tools\verify-firmware.ps1
```

Each variant builds in `firmware\build\verify\<variant>` with an sdkconfig regenerated from the
checked-in `sdkconfig.defaults*` files on every run. Use `-Target bridge_v2_sf7,lora_experiment_sf7` to limit the
builds, `-Clean` for a full rebuild, `-SkipFirmware` for host tests only, and `-IdfPath` when ESP-IDF is
not at the default location. Build logs are written to `firmware\build\verify\<variant>.log`; the script
exits non-zero on any failure.

To run a single host test manually, from the repository root with GCC available:

```powershell
gcc -std=c11 -Wall -Wextra -Werror -pedantic `
    -Ifirmware\common\lora_profile\include `
    -Ifirmware\common\lora_experiment\include `
    firmware\common\lora_profile\tests\test_lora_profile.c `
    firmware\common\lora_experiment\lora_airtime.c `
    -o "$env:TEMP\test_lora_profile.exe"
if ($LASTEXITCODE -eq 0) { & "$env:TEMP\test_lora_profile.exe" }
```

Repeat with `-DLORA_PROFILE_EXPERIMENT_SF=7` through `12` to check overrides.
Values `6` and `13` must fail compilation. The tests check the fixed settings,
effective SF, packet airtime, and the ACK/TX timeouts. The duty budget is tested
separately by `common/lora_profile/tests/test_lora_duty_budget.c`, which only needs
`-Ifirmware\common\lora_profile\include`. Hardware validation is required.

The baseline handler's duty-budget and failed-transmit tests can be run with:

```powershell
gcc -std=c11 -Wall -Wextra -Werror -pedantic `
    -Ifirmware\common\lora\tests\host_stubs `
    -Ifirmware\common\lora\include `
    -Ifirmware\common\lora_profile\include `
    firmware\common\lora\tests\test_lora_handler.c `
    firmware\common\lora\lora_handler.c `
    -o "$env:TEMP\test_lora_handler.exe"
if ($LASTEXITCODE -eq 0) { & "$env:TEMP\test_lora_handler.exe" }
```
