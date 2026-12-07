#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "driver/gpio.h"
#include "driver/spi_master.h"
#include "sdkconfig.h"
#include "lora_airtime.h"
#include "lora_duty_budget.h"

typedef struct {
    spi_host_device_t spi_host;
    gpio_num_t sck_pin;
    gpio_num_t miso_pin;
    gpio_num_t mosi_pin;
    gpio_num_t cs_pin;
    gpio_num_t rst_pin;
    gpio_num_t irq_pin;
    int clock_speed_hz;
    float frequency_mhz;
    float bandwidth_khz;
    uint8_t spreading_factor;
    uint8_t coding_rate;
    int8_t tx_power;
    uint8_t sync_word;
    uint16_t preamble_length;
    bool verify_version;
} lora_rfm96w_config_t;

typedef struct {
    spi_device_handle_t spi_handle;
    spi_host_device_t spi_host;
    gpio_num_t rst_pin;
    bool bus_initialized;
    lora_rfm96w_config_t config;
    lora_duty_budget_t duty;
    int64_t last_tx_started_us;
    // Running totals since init; callers take differences around a transfer.
    int64_t duty_wait_us_total;  // blocked in transmit() waiting for duty budget
    int64_t airtime_us_total;    // calculated time on air of every attempted transmission
    int64_t tx_busy_us_total;    // TX start until TX_DONE was polled (2-tick granularity)
} lora_rfm96w_t;

bool lora_rfm96w_init(lora_rfm96w_t *radio, const lora_rfm96w_config_t *config);
void lora_rfm96w_deinit(lora_rfm96w_t *radio);
bool lora_rfm96w_transmit(lora_rfm96w_t *radio, const uint8_t *data, size_t length);
bool lora_rfm96w_packet_available(lora_rfm96w_t *radio);
bool lora_rfm96w_receive(lora_rfm96w_t *radio, uint8_t *buffer, size_t *length);