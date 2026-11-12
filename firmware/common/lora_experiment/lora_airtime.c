#include "lora_airtime.h"

int64_t lora_airtime_us(uint8_t spreading_factor, uint32_t bandwidth_hz,
                        uint8_t coding_rate, uint16_t preamble_symbols,
                        size_t payload_bytes)
{
    return lora_profile_airtime_us(spreading_factor, bandwidth_hz, coding_rate,
                                   preamble_symbols, payload_bytes);
}

int64_t lora_next_tx_us(int64_t tx_end_us, int64_t charged_airtime_us)
{
    return tx_end_us +
        (charged_airtime_us * (100 - LORA_PROFILE_DUTY_CYCLE_PERCENT) +
         LORA_PROFILE_DUTY_CYCLE_PERCENT - 1) / LORA_PROFILE_DUTY_CYCLE_PERCENT;
}

bool lora_pa_boost_register(int8_t power_dbm, uint8_t *value)
{
    if (power_dbm < 2 || power_dbm > 17 || value == NULL) {
        return false;
    }
    // Normal PA_BOOST mode: Pout = 2 + OutputPower; MaxPower is unused.
    *value = 0x80 | (uint8_t)(power_dbm - 2);
    return true;
}
