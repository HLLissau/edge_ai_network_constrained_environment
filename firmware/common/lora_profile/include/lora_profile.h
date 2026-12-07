#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define LORA_PROFILE_FREQUENCY_HZ UINT32_C(433920000)
#define LORA_PROFILE_BANDWIDTH_HZ UINT32_C(500000)
#define LORA_PROFILE_FREQUENCY_MHZ (LORA_PROFILE_FREQUENCY_HZ / 1000000.0f)
#define LORA_PROFILE_BANDWIDTH_KHZ (LORA_PROFILE_BANDWIDTH_HZ / 1000.0f)
#define LORA_PROFILE_DEFAULT_SPREADING_FACTOR 7
#define LORA_PROFILE_CODING_RATE 5
#define LORA_PROFILE_SYNC_WORD 0x12
#define LORA_PROFILE_TX_POWER_DBM 2
#define LORA_PROFILE_PREAMBLE_LENGTH 8
#define LORA_PROFILE_DUTY_CYCLE_PERCENT 9
// Defaults of the airtime budget in lora_duty_budget.h; Kconfig can override them.
#define LORA_PROFILE_DUTY_WINDOW_S 10800
#define LORA_PROFILE_DUTY_REFILL_PERIOD_S 60
#define LORA_PROFILE_PAYLOAD_CRC_ENABLED true
#define LORA_PROFILE_IMPLICIT_HEADER false

// The experiment config header must define this before including the profile.
#ifdef LORA_PROFILE_EXPERIMENT_SF
#if (LORA_PROFILE_EXPERIMENT_SF) < 7 || (LORA_PROFILE_EXPERIMENT_SF) > 12
#error "LORA_PROFILE_EXPERIMENT_SF must be an integer from 7 to 12"
#endif
#define LORA_PROFILE_SPREADING_FACTOR (LORA_PROFILE_EXPERIMENT_SF)
#else
#define LORA_PROFILE_SPREADING_FACTOR LORA_PROFILE_DEFAULT_SPREADING_FACTOR
#endif

#define LORA_PROFILE_RADIO_FIELDS \
    .frequency_mhz = LORA_PROFILE_FREQUENCY_MHZ, \
    .bandwidth_khz = LORA_PROFILE_BANDWIDTH_KHZ, \
    .spreading_factor = LORA_PROFILE_SPREADING_FACTOR, \
    .coding_rate = LORA_PROFILE_CODING_RATE, \
    .tx_power = LORA_PROFILE_TX_POWER_DBM, \
    .sync_word = LORA_PROFILE_SYNC_WORD, \
    .preamble_length = LORA_PROFILE_PREAMBLE_LENGTH

static inline uint8_t lora_profile_bandwidth_code(uint32_t bandwidth_hz)
{
    return bandwidth_hz <= 7800 ? 0 : bandwidth_hz <= 10400 ? 1 :
           bandwidth_hz <= 15600 ? 2 : bandwidth_hz <= 20800 ? 3 :
           bandwidth_hz <= 31250 ? 4 : bandwidth_hz <= 41700 ? 5 :
           bandwidth_hz <= 62500 ? 6 : bandwidth_hz <= 125000 ? 7 :
           bandwidth_hz <= 250000 ? 8 : 9;
}

static inline bool lora_profile_low_data_rate(uint8_t spreading_factor, uint32_t bandwidth_hz)
{
    return (1LL << spreading_factor) * 1000000 >= (int64_t)bandwidth_hz * 16000;
}

static inline int64_t lora_profile_airtime_us(uint8_t spreading_factor, uint32_t bandwidth_hz,
                                              uint8_t coding_rate, uint16_t preamble_symbols,
                                              size_t payload_bytes)
{
    if (spreading_factor < 7 || spreading_factor > 12 || bandwidth_hz == 0 ||
        coding_rate < 5 || coding_rate > 8 || preamble_symbols < 6 ||
        payload_bytes == 0 || payload_bytes > 255) {
        return -1;
    }
    const int64_t symbol_numerator = (1LL << spreading_factor) * 1000000;
    const int low_rate = lora_profile_low_data_rate(spreading_factor, bandwidth_hz);
    const int numerator = 8 * (int)payload_bytes - 4 * spreading_factor + 28 +
                          (LORA_PROFILE_PAYLOAD_CRC_ENABLED ? 16 : 0) -
                          (LORA_PROFILE_IMPLICIT_HEADER ? 20 : 0);
    const int denominator = 4 * (spreading_factor - 2 * low_rate);
    const int coded_symbols = numerator > 0 ?
        ((numerator + denominator - 1) / denominator) * coding_rate : 0;
    const int64_t quarter_symbols = 4LL * (preamble_symbols + 8 + coded_symbols) + 17;
    const int64_t divisor = 4LL * bandwidth_hz;
    return (quarter_symbols * symbol_numerator + divisor - 1) / divisor;
}
