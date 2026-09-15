/**
 * Minimal edge-side "Hello" LoRa test.
 * Sends a text message every 5 seconds and logs anything received back.
 */

#include <string.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "esp_log.h"
#include "lora_handler.h"

static const char *TAG = "HELLO_EDGE";

// Physical wiring matches firmware/receiver/components/config/include/config.h (boards swapped)
static const lora_rfm96w_config_t s_lora_config = {
    .spi_host = SPI2_HOST,
    .sck_pin = 11,
    .miso_pin = 12,
    .mosi_pin = 13,
    .cs_pin = 8,
    .rst_pin = 9,
    .irq_pin = 10,
    .clock_speed_hz = 1000000,
    .frequency_mhz = 434.0f,
    .bandwidth_khz = 125.0f,
    .spreading_factor = 7,
    .coding_rate = 5,
    .tx_power = 10,
    .sync_word = 0x12,
    .preamble_length = 8,
    .duty_cycle_percent = 10,
    .verify_version = true,
};

void app_main(void)
{
    lora_handler_t lora = {0};

    ESP_LOGI(TAG, "Initializing LoRa radio...");
    if (!lora_init(&lora, &s_lora_config)) {
        ESP_LOGE(TAG, "LoRa init failed - check wiring");
        return;
    }
    ESP_LOGI(TAG, "LoRa ready, sending Hello every 5s");

    uint32_t counter = 0;
    uint8_t rx_buffer[64];

    while (1) {
        char message[32];
        int message_length = snprintf(message, sizeof(message), "Hello #%lu", (unsigned long)counter++);

        if (lora_transmit(&lora, (const uint8_t *)message, (size_t)message_length) == message_length) {
            ESP_LOGI(TAG, "Sent: %s", message);
        } else {
            ESP_LOGE(TAG, "Send failed");
        }

        if (lora_available(&lora)) {
            int received_length = lora_receive(&lora, rx_buffer, sizeof(rx_buffer) - 1);
            if (received_length > 0) {
                rx_buffer[received_length] = '\0';
                ESP_LOGI(TAG, "Received: %s", (const char *)rx_buffer);
            }
        }

        vTaskDelay(pdMS_TO_TICKS(5000));
    }
}
