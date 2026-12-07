/**
 * Minimal receiver-side "Hello" LoRa test.
 * Logs anything received and replies with an ack text message.
 */

#include <string.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "esp_log.h"
#include "lora_handler.h"
#include "lora_profile.h"

static const char *TAG = "HELLO_RECEIVER";

// Physical wiring matches firmware/edge/components/config/include/config.h (boards swapped)
static const lora_rfm96w_config_t s_lora_config = {
    .spi_host = SPI2_HOST,
    .sck_pin = 7,   // D8
    .miso_pin = 6,  // D5
    .mosi_pin = 5,  // D4
    .cs_pin = 4,    // D3
    .rst_pin = 3,   // D2
    .irq_pin = 1,   // D0
    .clock_speed_hz = 1000000,
    LORA_PROFILE_RADIO_FIELDS,
    .duty_cycle_percent = LORA_PROFILE_DUTY_CYCLE_PERCENT,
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
    ESP_LOGI(TAG, "LoRa ready, waiting for messages");

    uint8_t rx_buffer[64];
    TickType_t last_status_log = xTaskGetTickCount();

    while (1) {
        // Diagnostics: RegRssiValue (0x1B), RegIrqFlags (0x12), RegModemStat (0x18).
        if (pdTICKS_TO_MS(xTaskGetTickCount() - last_status_log) >= 2000) {
            uint8_t rssi_raw = lora_rfm96w_read_register(&lora.radio, 0x1B);
            uint8_t irq_flags = lora_rfm96w_read_register(&lora.radio, 0x12);
            uint8_t modem_stat = lora_rfm96w_read_register(&lora.radio, 0x18);
            // RSSI dBm = -157 + rssi_raw (HF port, per SX1276 datasheet).
            ESP_LOGI(TAG, "Status: rssi=%ddBm irq_flags=0x%02X modem_stat=0x%02X", rssi_raw - 157, irq_flags,
                     modem_stat);
            last_status_log = xTaskGetTickCount();
        }

        if (lora_available(&lora)) {
            int received_length = lora_receive(&lora, rx_buffer, sizeof(rx_buffer) - 1);
            if (received_length > 0) {
                rx_buffer[received_length] = '\0';
                ESP_LOGI(TAG, "Received: %s", (const char *)rx_buffer);

                static const char ack[] = "ACK from receiver";
                vTaskDelay(3);
                uint32_t wait_ms = lora_duty_cycle_wait_ms(&lora, sizeof(ack) - 1);
                if (wait_ms > 0) {
                    vTaskDelay(pdMS_TO_TICKS(wait_ms) + 1);
                }
                if (lora_transmit(&lora, (const uint8_t *)ack, sizeof(ack) - 1) == (int)(sizeof(ack) - 1)) {
                    ESP_LOGI(TAG, "Sent: %s", ack);
                } else {
                    ESP_LOGE(TAG, "Ack send failed");
                }
            }
        }

        vTaskDelay(pdMS_TO_TICKS(10));
    }
}
