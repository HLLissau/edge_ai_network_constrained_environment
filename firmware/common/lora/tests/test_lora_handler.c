#include "lora_handler.h"
#include "lora_profile.h"

#include <assert.h>
#include <stdio.h>

static int64_t now_us;
static int64_t transmission_duration_us;
static bool transmission_succeeds;
static unsigned transmission_calls;

int64_t esp_timer_get_time(void)
{
    return now_us;
}

bool lora_rfm96w_init(lora_rfm96w_t *radio, const lora_rfm96w_config_t *config)
{
    (void)radio;
    (void)config;
    return true;
}

void lora_rfm96w_deinit(lora_rfm96w_t *radio)
{
    (void)radio;
}

bool lora_rfm96w_transmit(lora_rfm96w_t *radio, const uint8_t *data, size_t length)
{
    (void)radio;
    (void)data;
    (void)length;
    ++transmission_calls;
    now_us += transmission_duration_us;
    return transmission_succeeds;
}

uint32_t lora_rfm96w_airtime_us(const lora_rfm96w_t *radio, size_t length)
{
    (void)radio;
    return (uint32_t)lora_profile_airtime_us(LORA_PROFILE_DEFAULT_SPREADING_FACTOR,
        LORA_PROFILE_BANDWIDTH_HZ, LORA_PROFILE_CODING_RATE, LORA_PROFILE_PREAMBLE_LENGTH, length);
}

bool lora_rfm96w_packet_available(lora_rfm96w_t *radio)
{
    (void)radio;
    return false;
}

bool lora_rfm96w_receive(lora_rfm96w_t *radio, uint8_t *buffer, size_t *length)
{
    (void)radio;
    (void)buffer;
    (void)length;
    return false;
}

int main(void)
{
    const lora_rfm96w_config_t config = {
        LORA_PROFILE_RADIO_FIELDS,
        .duty_cycle_percent = LORA_PROFILE_DUTY_CYCLE_PERCENT,
    };
    lora_handler_t handler;
    uint8_t packet[255] = {0};
    now_us = 0;
    assert(lora_init(&handler, &config));
    assert(handler.duty.capacity_us == 972000000);

    // Back-to-back transmissions spend the budget without an off-time.
    now_us = 1000000;
    transmission_duration_us = 99904;
    transmission_succeeds = true;
    assert(lora_transmit(&handler, packet, sizeof(packet)) == (int)sizeof(packet));
    assert(handler.last_airtime_us == 99904);
    assert(handler.duty.budget_us == 972000000 - 99904);
    assert(lora_duty_cycle_wait_ms(&handler, sizeof(packet)) == 0);
    assert(handler.messages_sent == 1 && transmission_calls == 1);

    // Too little budget for a full packet blocks until the next minute's refill.
    handler.duty.budget_us = 99903;
    now_us = 30000000;
    assert(lora_duty_cycle_wait_ms(&handler, sizeof(packet)) == 30000);
    assert(lora_duty_cycle_wait_ms(&handler, 11) == 0);
    assert(lora_transmit(&handler, packet, sizeof(packet)) == 0);
    assert(handler.duty_cycle_blocked == 1 && transmission_calls == 1);

    // A timed-out transmission is charged its full duration and overdraws the budget.
    now_us = 60000000;
    transmission_duration_us = 12000000;
    transmission_succeeds = false;
    assert(lora_transmit(&handler, packet, sizeof(packet)) == 0);
    assert(handler.send_errors == 1 && transmission_calls == 2);
    assert(handler.duty.budget_us == 99903 + 5400000 - 12000000);
    assert(lora_duty_cycle_wait_ms(&handler, sizeof(packet)) == 108000);

    puts("LoRa handler duty-cycle budget and failed-transmit tests passed");
    return 0;
}
