#include "lora_profile.h"
#include "lora_airtime.h"

#include <assert.h>
#include <stdio.h>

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

static int64_t profile_airtime_us(size_t payload_bytes)
{
    return lora_airtime_us(LORA_PROFILE_SPREADING_FACTOR, LORA_PROFILE_BANDWIDTH_HZ,
                           LORA_PROFILE_CODING_RATE, LORA_PROFILE_PREAMBLE_LENGTH,
                           payload_bytes);
}

int main(void)
{
    assert(LORA_PROFILE_FREQUENCY_HZ == 433920000);
    assert(LORA_PROFILE_BANDWIDTH_HZ == 500000);
    assert(LORA_PROFILE_FREQUENCY_MHZ == 433.92f);
    assert(LORA_PROFILE_BANDWIDTH_KHZ == 500.0f);
    assert(LORA_PROFILE_DEFAULT_SPREADING_FACTOR == 7);
    assert(LORA_PROFILE_CODING_RATE == 5);
    assert(LORA_PROFILE_SYNC_WORD == 0x12);
    assert(LORA_PROFILE_TX_POWER_DBM == 2);
    assert(LORA_PROFILE_PREAMBLE_LENGTH == 8);
    assert(LORA_PROFILE_DUTY_CYCLE_PERCENT == 9);
    assert(LORA_PROFILE_PAYLOAD_CRC_ENABLED);
    assert(!LORA_PROFILE_IMPLICIT_HEADER);
    assert(settings.frequency_mhz > 433.919f && settings.frequency_mhz < 433.921f);
    assert(settings.bandwidth_khz == LORA_PROFILE_BANDWIDTH_KHZ);
    assert(settings.spreading_factor == LORA_PROFILE_SPREADING_FACTOR);
    assert(settings.coding_rate == LORA_PROFILE_CODING_RATE);
    assert(settings.tx_power == LORA_PROFILE_TX_POWER_DBM);
    assert(settings.sync_word == LORA_PROFILE_SYNC_WORD);
    assert(settings.preamble_length == LORA_PROFILE_PREAMBLE_LENGTH);
    assert(lora_profile_bandwidth_code(LORA_PROFILE_BANDWIDTH_HZ) == 9);
    assert(lora_profile_bandwidth_code(125000) == 7);
    assert(!lora_profile_low_data_rate(7, 500000));
    assert(!lora_profile_low_data_rate(12, 500000));
    assert(lora_profile_low_data_rate(12, 125000));

#ifdef LORA_PROFILE_EXPERIMENT_SF
    assert(LORA_PROFILE_SPREADING_FACTOR == LORA_PROFILE_EXPERIMENT_SF);
#else
    assert(LORA_PROFILE_SPREADING_FACTOR == 7);
#endif

    uint8_t pa_config = 0;
    assert(lora_pa_boost_register(LORA_PROFILE_TX_POWER_DBM, &pa_config));
    assert(pa_config == 0x80);
    assert(lora_next_tx_us(1000000, 90000) == 1910000);

    // Semtech explicit-header, CRC-enabled airtimes at BW500, CR4/5, preamble8.
    static const int64_t full_packet_airtimes_us[] = {
        99904, 176768, 312576, 573952, 1045504, 1927168,
    };
    static const int64_t ack_airtimes_us[] = {
        10304, 20608, 36096, 72192, 123904, 247808,
    };
    const unsigned sf_index = LORA_PROFILE_SPREADING_FACTOR - 7;
    assert(profile_airtime_us(255) == full_packet_airtimes_us[sf_index]);
    assert(profile_airtime_us(11) == ack_airtimes_us[sf_index]);
    assert(profile_airtime_us(255) < LORA_TX_TIMEOUT_MS * 1000LL);
    assert(LORA_ACK_TIMEOUT_MS * 1000LL >
           lora_next_tx_us(0, profile_airtime_us(12)) +
           profile_airtime_us(11) + 30000);

    printf("Common LoRa profile SF%u tests passed\n",
           (unsigned)LORA_PROFILE_SPREADING_FACTOR);
    return 0;
}
