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

    puts("LoRa airtime and PA_BOOST power tests passed");
    return 0;
}
