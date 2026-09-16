#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "driver/gpio.h"
#include "driver/spi_master.h"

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
    uint8_t duty_cycle_percent;  // regulatory TX duty cycle limit, 0 disables the guard
    bool verify_version;
} lora_rfm96w_config_t;

typedef struct {
    spi_device_handle_t spi_handle;
    spi_host_device_t spi_host;
    gpio_num_t rst_pin;
    bool bus_initialized;
    int8_t last_rssi_dbm;
    uint8_t last_rssi_raw;
    float bandwidth_khz;
    uint8_t spreading_factor;
    uint8_t coding_rate;
    uint16_t preamble_length;
} lora_rfm96w_t;

bool lora_rfm96w_init(lora_rfm96w_t *radio, const lora_rfm96w_config_t *config);
void lora_rfm96w_deinit(lora_rfm96w_t *radio);
// Diagnostics only: raw register read, exposed for debugging RF link issues.
uint8_t lora_rfm96w_read_register(lora_rfm96w_t *radio, uint8_t reg);
bool lora_rfm96w_transmit(lora_rfm96w_t *radio, const uint8_t *data, size_t length);
bool lora_rfm96w_packet_available(lora_rfm96w_t *radio);
bool lora_rfm96w_receive(lora_rfm96w_t *radio, uint8_t *buffer, size_t *length);
int8_t lora_rfm96w_last_rssi_dbm(const lora_rfm96w_t *radio);
uint8_t lora_rfm96w_last_rssi_raw(const lora_rfm96w_t *radio);
uint32_t lora_rfm96w_airtime_us(const lora_rfm96w_t *radio, size_t payload_length);