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

    handler->duty_cycle_percent = config->duty_cycle_percent;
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

uint32_t lora_duty_cycle_wait_ms(const lora_handler_t *handler)
{
    if (handler == NULL) {
        return 0;
    }

    int64_t remaining_us = handler->next_tx_allowed_us - esp_timer_get_time();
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

    if (lora_duty_cycle_wait_ms(handler) > 0) {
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
    if (handler->duty_cycle_percent > 0 && handler->duty_cycle_percent < 100) {
        // Off time so that airtime / (airtime + off time) equals the duty cycle limit.
        int64_t off_time_us = (charged_airtime_us *
                               (100 - handler->duty_cycle_percent) +
                               handler->duty_cycle_percent - 1) / handler->duty_cycle_percent;
        handler->next_tx_allowed_us = finished_us + off_time_us;
    }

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