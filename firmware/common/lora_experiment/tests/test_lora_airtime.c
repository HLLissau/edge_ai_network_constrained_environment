#include "lora_airtime.h"

#include <assert.h>
#include <stdio.h>

int main(void)
{
    uint8_t value = 0;
    assert(lora_pa_boost_register(2, &value) && value == 0x80);
    assert(lora_pa_boost_register(10, &value) && value == 0x88);
    assert(lora_pa_boost_register(17, &value) && value == 0x8f);
    assert(!lora_pa_boost_register(1, &value));
    assert(!lora_pa_boost_register(20, &value));
    assert(!lora_pa_boost_register(2, NULL));

    // Semtech explicit-header, payload-CRC formula: SF7/BW500, CR4/5, preamble8.
    assert(lora_airtime_us(7, 500000, 5, 8, 11) == 10304);
    assert(lora_airtime_us(7, 500000, 5, 8, 255) == 99904);
    // SF12/BW500 has 8.192 ms symbols, so low-data-rate optimization is off.
    assert(lora_airtime_us(12, 500000, 5, 8, 11) == 247808);
    assert(lora_airtime_us(12, 500000, 5, 8, 255) == 1927168);
    // SF12/BW125 requires low-data-rate optimization.
    assert(lora_airtime_us(12, 125000, 5, 8, 11) == 1155072);
    assert(lora_airtime_us(12, 125000, 5, 8, 255) == 9019392);
    assert(lora_airtime_us(13, 500000, 5, 8, 11) == -1);
    assert(lora_airtime_us(6, 500000, 5, 8, 11) == -1);
    assert(lora_airtime_us(12, 0, 5, 8, 11) == -1);
    assert(lora_airtime_us(12, 500000, 4, 8, 11) == -1);
    assert(lora_airtime_us(12, 500000, 5, 5, 11) == -1);
    assert(lora_airtime_us(12, 500000, 5, 8, 0) == -1);
    assert(lora_airtime_us(12, 500000, 5, 8, 256) == -1);

    assert(lora_next_tx_us(1000000, 90000) == 1910000);
    assert(lora_next_tx_us(1000000, 1) == 1000011);
    const int64_t hour_us = 3600LL * 1000000;
    for (int sf = 7; sf <= 12; ++sf) {
        int64_t start = 0;
        int64_t total_airtime = 0;
        unsigned attempt = 0;
        while (start < hour_us) {
            // Include short ACKs, full data packets, retries, and TX timeouts.
            int64_t airtime = lora_airtime_us(sf, 500000, 5, 8,
                                             attempt % 3 == 0 ? 11 : 255);
            if (attempt % 19 == 0) {
                airtime = LORA_TX_TIMEOUT_MS * 1000LL + 20000;
            }
            const int64_t end = start + airtime;
            total_airtime += end < hour_us ? airtime : hour_us - start;
            start = lora_next_tx_us(end, airtime);
            ++attempt;
        }
        assert(total_airtime <= hour_us / 10);
        // Even a window crossing a packet boundary has <= one extra bounded TX.
        assert(hour_us * LORA_PROFILE_DUTY_CYCLE_PERCENT / 100 +
               LORA_TX_TIMEOUT_MS * 1000LL + 20000 < hour_us / 10);
    }
    assert(LORA_ACK_TIMEOUT_MS * 1000LL >
           lora_next_tx_us(0, lora_airtime_us(12, 500000, 5, 8, 12)) +
           lora_airtime_us(12, 500000, 5, 8, 11) + 30000);
    puts("LoRa airtime, PA_BOOST power, and duty scheduler tests passed");
    return 0;
}
