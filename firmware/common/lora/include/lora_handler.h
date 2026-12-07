#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "sdkconfig.h"
#include "lora_duty_budget.h"
#include "lora_rfm96w.h"

typedef struct {
    lora_rfm96w_t radio;
    bool initialized;
    lora_duty_budget_t duty;
    uint32_t last_airtime_us;
    uint32_t duty_cycle_blocked;
    uint32_t messages_sent;
    uint32_t send_errors;
    uint32_t messages_received;
    uint32_t receive_errors;
} lora_handler_t;

bool lora_init(lora_handler_t *handler, const lora_rfm96w_config_t *config);
void lora_deinit(lora_handler_t *handler);
bool lora_ready(const lora_handler_t *handler);
bool lora_available(lora_handler_t *handler);
int lora_transmit(lora_handler_t *handler, const uint8_t *data, size_t length);
int lora_receive(lora_handler_t *handler, uint8_t *buffer, size_t buffer_size);
// Time until a packet of this length may be sent under the duty-cycle budget; 0 if now.
uint32_t lora_duty_cycle_wait_ms(const lora_handler_t *handler, size_t length);