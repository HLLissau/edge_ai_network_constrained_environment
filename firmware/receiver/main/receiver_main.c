/**
 * Receiver - Minimal LoRa Hello World
 * Receives and prints all LoRa messages
 */

#include <stdio.h>
#include <string.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "esp_system.h"
#include "esp_log.h"
#include "config.h"
#include "lora_handler.h"

static const char* TAG = "MAIN";

void app_main(void) {
    ESP_LOGI(TAG, "========================");
    ESP_LOGI(TAG, "RECEIVER - LoRa RX");
    ESP_LOGI(TAG, "========================");
    
    if (!lora_init(&g_lora)) {
        ESP_LOGE(TAG, "Failed to initialize LoRa!");
        while(1) { vTaskDelay(pdMS_TO_TICKS(1000)); }
    }
    
    ESP_LOGI(TAG, "LoRa initialized. Waiting for messages...");
    
    char buffer[256];
    
    while(1) {
        if (lora_available(&g_lora)) {
            int len = lora_receive(&g_lora, buffer, sizeof(buffer));
            if (len > 0) {
                buffer[len] = '\0';
                ESP_LOGI(TAG, "Received: %s", buffer);
            }
        }
        vTaskDelay(pdMS_TO_TICKS(10));
    }
}
