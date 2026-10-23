#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

// Conservative pacing below Denmark's 10% ceiling leaves rolling-window margin.
#define LORA_DUTY_PERCENT 9
#define LORA_ACK_TIMEOUT_MS 5000
#define LORA_START_RESPONSE_TIMEOUT_US 10000000LL
#define LORA_TX_TIMEOUT_MS 12000

int64_t lora_airtime_us(uint8_t spreading_factor, uint32_t bandwidth_hz,
                        uint8_t coding_rate, uint16_t preamble_symbols,
                        size_t payload_bytes);
int64_t lora_next_tx_us(int64_t tx_end_us, int64_t charged_airtime_us);
bool lora_pa_boost_register(int8_t power_dbm, uint8_t *value);
