#include "lora_handler.h"

#include <string.h>

#include "esp_timer.h"

bool lora_init(lora_handler_t *handler, const lora_rfm96w_config_t *config)
{
    if (handler == NULL || config == NULL) {
        return false;
    }

    memset(handler, 0, sizeof(*handler));
    if (!lora_rfm96w_init(&handler->radio, config)) {
        return false;
    }

    lora_duty_budget_init(&handler->duty, config->duty_cycle_percent, LORA_DUTY_WINDOW_S,
                          LORA_DUTY_REFILL_PERIOD_S, esp_timer_get_time());
    handler->initialized = true;
    return true;
}

void lora_deinit(lora_handler_t *handler)
{
    if (handler == NULL) {
        return;
    }

    lora_rfm96w_deinit(&handler->radio);
    handler->initialized = false;
}

bool lora_ready(const lora_handler_t *handler)
{
    return handler != NULL && handler->initialized;
}

bool lora_available(lora_handler_t *handler)
{
    return lora_ready(handler) && lora_rfm96w_packet_available(&handler->radio);
}

uint32_t lora_duty_cycle_wait_ms(const lora_handler_t *handler, size_t length)
{
    if (handler == NULL) {
        return 0;
    }

    const int64_t remaining_us = lora_duty_budget_wait_us(
        &handler->duty, lora_rfm96w_airtime_us(&handler->radio, length), esp_timer_get_time());
    return remaining_us > 0 ? (uint32_t)((remaining_us + 999) / 1000) : 0;
}

int lora_transmit(lora_handler_t *handler, const uint8_t *data, size_t length)
{
    if (!lora_ready(handler) || data == NULL || length == 0) {
        if (handler != NULL) {
            handler->send_errors++;
        }
        return 0;
    }

    if (lora_duty_cycle_wait_ms(handler, length) > 0) {
        handler->duty_cycle_blocked++;
        return 0;
    }

    handler->last_airtime_us = lora_rfm96w_airtime_us(&handler->radio, length);
    int64_t started_us = esp_timer_get_time();
    bool transmitted = lora_rfm96w_transmit(&handler->radio, data, length);
    int64_t finished_us = esp_timer_get_time();
    int64_t charged_airtime_us = handler->last_airtime_us;
    if (!transmitted && finished_us - started_us > charged_airtime_us) {
        charged_airtime_us = finished_us - started_us;
    }
    lora_duty_budget_charge(&handler->duty, charged_airtime_us, finished_us);

    if (!transmitted) {
        handler->send_errors++;
        return 0;
    }

    handler->messages_sent++;
    return (int)length;
}

int lora_receive(lora_handler_t *handler, uint8_t *buffer, size_t buffer_size)
{
    if (!lora_ready(handler) || buffer == NULL || buffer_size == 0) {
        if (handler != NULL) {
            handler->receive_errors++;
        }
        return 0;
    }

    size_t received_length = buffer_size;
    if (!lora_rfm96w_packet_available(&handler->radio) ||
        !lora_rfm96w_receive(&handler->radio, buffer, &received_length)) {
        return 0;
    }

    handler->messages_received++;
    return (int)received_length;
}