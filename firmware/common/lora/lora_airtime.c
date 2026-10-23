#include "lora_airtime.h"

int64_t lora_airtime_us(uint8_t spreading_factor, uint32_t bandwidth_hz,
                        uint8_t coding_rate, uint16_t preamble_symbols,
                        size_t payload_bytes)
{
    if (spreading_factor < 7 || spreading_factor > 12 || bandwidth_hz == 0 ||
        coding_rate < 5 || coding_rate > 8 || preamble_symbols < 6 ||
        payload_bytes == 0 || payload_bytes > 255) {
        return -1;
    }
    const int64_t symbol_numerator = (1LL << spreading_factor) * 1000000;
    const int low_rate = symbol_numerator >= (int64_t)bandwidth_hz * 16000;
    // Explicit header with payload CRC: these match configure_radio().
    const int numerator = 8 * (int)payload_bytes - 4 * spreading_factor + 28 + 16;
    const int denominator = 4 * (spreading_factor - 2 * low_rate);
    const int coded_symbols = numerator > 0 ?
        ((numerator + denominator - 1) / denominator) * coding_rate : 0;
    const int64_t quarter_symbols = 4LL * (preamble_symbols + 8 + coded_symbols) + 17;
    const int64_t divisor = 4LL * bandwidth_hz;
    return (quarter_symbols * symbol_numerator + divisor - 1) / divisor;
}

int64_t lora_next_tx_us(int64_t tx_end_us, int64_t charged_airtime_us)
{
    return tx_end_us +
        (charged_airtime_us * (100 - LORA_DUTY_PERCENT) + LORA_DUTY_PERCENT - 1) /
        LORA_DUTY_PERCENT;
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
