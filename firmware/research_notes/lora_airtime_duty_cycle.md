# LoRa Airtime and Duty Cycle Budget (433 MHz, Denmark)

Date: 2026-09-02

**Historical analysis:** The calculations below describe the former 434 MHz,
125 kHz, CRC-off baseline. They are not the current firmware configuration.
See [the shared radio profile](../common/lora_profile/README.md) for the current
433.92 MHz, 500 kHz, CRC-enabled settings and airtime.

## Regulatory basis

Denmark follows the CEPT/EU harmonised SRD rules (ERC REC 70-03, EU Decision 2017/1483),
enforced nationally by Energistyrelsen.

| Band | Allowed | Limit |
|---|---|---|
| 433.050-434.790 MHz | Yes (licence-exempt SRD) | 10 mW e.r.p. (10 dBm), duty cycle <= 10 %; only 1 mW e.r.p. if modulation bandwidth > 250 kHz |
| 863-870 MHz | Yes | 25 mW e.r.p., 0.1-1 % duty cycle (869.4-869.65 MHz: 500 mW, 10 %) |
| 902-928 MHz (US ISM) | No | not permitted in the EU |

The RFM96W is the 433/470 MHz variant of the SX1276, so the 868 MHz band is not
available without different hardware.

## Configured radio parameters

| Parameter | Value |
|---|---|
| Frequency | 434.0 MHz |
| Bandwidth | 125 kHz (kept <= 250 kHz to stay under the 10 mW allowance) |
| Spreading factor | 7 |
| Coding rate | 4/5 |
| Preamble | 8 symbols |
| Header / CRC | explicit header, CRC off |
| LDRO | forced on for all SF > 6 by the driver (register `0x26 = 0x0C`) |
| TX power | 10 dBm conducted (subtract antenna gain to stay <= 10 mW e.r.p.) |
| Duty cycle | 10 % |

## Airtime calculation

Semtech SX1276 formula:

$$T_{sym} = \frac{2^{SF}}{BW} = \frac{2^{7}}{125000} = 1.024\ \text{ms}$$

$$n_{payload} = 8 + \max\left(\left\lceil \frac{8 PL - 4 SF + 28 + 16 CRC - 20 IH}{4(SF - 2 DE)} \right\rceil (CR + 4),\ 0\right)$$

For a full 255-byte packet (11-byte protocol header + 244-byte payload), with
`CRC = 0`, `IH = 0`, `DE = 1`, `CR = 1`:

$$n_{payload} = 8 + \left\lceil \frac{2040}{20} \right\rceil \cdot 5 = 8 + 102 \cdot 5 = 518\ \text{symbols}$$

| Component | Time |
|---|---|
| Preamble (8 + 4.25 symbols) | 12.5 ms |
| Payload (518 symbols) | 530.4 ms |
| **Airtime per fragment** | **543 ms** |
| Off-time at 10 % duty cycle (9 x airtime) | 4 887 ms |
| ACK from receiver (11 bytes, 33 symbols) | ~46 ms |
| **Total per fragment** | **~5.48 s** |

## Whole-image transfer

Raw frame: 320 x 240 x 2 bytes (RGB565) = 153 600 bytes.
At 244 payload bytes per fragment: **630 fragments**.

$$630 \times 5.48\ \text{s} \approx 3450\ \text{s} \approx 58\ \text{minutes}$$

Without the duty cycle guard the same transfer took roughly 630 x 0.59 s ~ 6 minutes.
The 10x slowdown is the direct cost of the 10 % duty cycle limit.

## Observations and open items

- **Forced LDRO costs ~27 % airtime.** LowDataRateOptimize is only needed when
  $T_{sym} > 16$ ms (SF11/SF12 at 125 kHz). The driver enables it for every SF > 6,
  which raises the fragment airtime from 394 ms to 543 ms. Because the off-time
  scales with airtime, the full image goes from ~42 min to ~58 min. Writing
  `0x04` instead of `0x0C` to register `0x26` for SF <= 10 would recover this.
- **SF12 is unusable for images.** At SF12/125 kHz a 255-byte fragment is 9.0 s of
  airtime, so ~90 s per fragment and ~16 hours for a full image. The unused
  `CONFIG_LORA_SPREADING_FACTOR=12` default in `receiver/Kconfig.projbuild` should
  not be reintroduced for the image path.
- **Raw RGB565 is the real bottleneck.** JPEG at quality ~12 should bring a
  320x240 frame down to roughly 8-15 kB, i.e. 35-60 fragments and 3-6 minutes.
  The `espressif__esp_jpeg` managed component is already available in the edge project.
- **The original guard was stricter than the regulation.** It enforced an
  off-time after every packet (airtime x (100 - duty) / duty), whereas the rule is
  <= 10 % of any one-hour window. The firmware now uses an airtime budget instead:
  9 % of a configurable window (3 h by default, 972 s), full at boot and refilled
  every minute. This allows bursts but, with windows longer than 1 h, can exceed
  10 % within a single hour (see `common/lora_profile/README.md`).

## Where this lives in the firmware

- `lora_rfm96w_airtime_us()` in `common/lora/lora_rfm96w.c` implements the formula above,
  using the quantised bandwidth actually written to the register.
- `common/lora_profile/include/lora_duty_budget.h` implements the airtime budget.
- `lora_transmit()` in `common/lora/lora_handler.c` charges each transmission to the
  budget and refuses to send while the budget can't cover the packet, counting
  `duty_cycle_blocked`. The `lora_experiment` driver blocks in `transmit()` instead.
- `lora_duty_cycle_wait_ms(handler, length)` exposes the wait for a packet; `send_packet()` in
  `edge/apps/infer_only/main/edge_main.c` sleeps for it rather than failing the fragment.
