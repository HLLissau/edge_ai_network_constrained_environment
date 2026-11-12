#include "config.h"

#include <assert.h>
#include <stdio.h>

#ifndef EXPECTED_SF
#error "EXPECTED_SF must identify the experiment preset under test"
#endif

typedef struct {
    float frequency_mhz;
    float bandwidth_khz;
    uint8_t spreading_factor;
    uint8_t coding_rate;
    int8_t tx_power;
    uint8_t sync_word;
    uint16_t preamble_length;
} radio_settings_t;

static const radio_settings_t settings = { LORA_PROFILE_RADIO_FIELDS };

int main(void)
{
    assert(CONFIG_LORA_EXPERIMENT_SF == EXPECTED_SF);
    assert(settings.spreading_factor == EXPECTED_SF);
    assert(settings.frequency_mhz > 433.919f && settings.frequency_mhz < 433.921f);
    assert(settings.bandwidth_khz == 500.0f);
    assert(settings.coding_rate == 5);
    assert(settings.tx_power == 2);
    assert(settings.sync_word == 0x12);
    assert(settings.preamble_length == 8);
    printf("Experiment config SF%u passed\n", (unsigned)settings.spreading_factor);
    return 0;
}
