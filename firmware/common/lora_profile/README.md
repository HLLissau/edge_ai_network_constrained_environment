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
| TX duty-cycle limit | 9% |

Frequency and bandwidth are defined in integer Hz. Derived MHz/kHz constants
allow use in the existing drivers' static configuration initializers. GPIO
wiring, SPI settings, and device-version checks do not belong in this profile.
Low-data-rate optimization must be derived from the effective SF and bandwidth,
as in the experiment driver, rather than forced on for every SF.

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
devices. Select matching presets on edge and bridge: separately built firmware
cannot enforce that the other radio has the same settings. Other profile
parameters are fixed for all builds.

Applications use `LORA_PROFILE_RADIO_FIELDS` for static radio initialization;
board-specific SPI, pins and version checks stay local. Radio settings are not
configured through the receiver's `sdkconfig.defaults` or its menuconfig,
except for the image experiment's SF.

The switch to this profile changes the baseline and hello radio settings and
enables payload CRC. Flash matching updated firmware on both radios; old
firmware using the former 434 MHz / 125 kHz / CRC-off profile cannot be paired
with it. Shared RF settings do not make the baseline, image-experiment and
hello application protocols interchangeable.

## Image-transfer measurements

The profile matches the current experiment's RF settings and its airtime
calculator's explicit-header, CRC-enabled assumptions. For a full 255-byte
packet, calculated airtime is **99.904 ms at SF7** and **1927.168 ms at SF12**.
SF overrides therefore affect both airtime and the duty-cycle waiting time.

The firmware's `sender_elapsed_ms` measures from the first data transmission
until the final data ACK. It includes duty-cycle waits, ACK waits and retries;
it is not accumulated RF airtime. The firmware's image metadata currently does
not include SF, so retain the effective radio settings alongside experiment
results when comparing runs.

## Host validation

The repeatable check is [verify-firmware.ps1](../../tools/verify-firmware.ps1). From the
repository root it runs every host test below and builds all eight firmware variants:

```powershell
powershell -ExecutionPolicy Bypass -File firmware\tools\verify-firmware.ps1
```

Each variant builds in `firmware\build\verify\<variant>` with an sdkconfig regenerated from the
checked-in `sdkconfig.defaults*` files on every run, so tracked `sdkconfig` files and existing preset
build directories are not used or modified. Use `-Target bridge_v2_sf7,lora_experiment_sf7` to limit the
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
effective SF, packet airtime, and compatibility with the current experiment's
duty-cycle scheduler and ACK/TX timeouts. Hardware validation is still required.

The baseline handler's duty-cycle and failed-transmit tests can be run with:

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
