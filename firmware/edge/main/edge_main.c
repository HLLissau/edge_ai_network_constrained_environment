/**
 * Edge Device - Minimal LoRa Hello World
 * Transmits "hello" every 2 seconds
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



void loop() {
        int counter = 0;
    char msg[32];
    
    // This function is intentionally left empty as the main loop is handled in app_main.
    while(1) {
        snprintf(msg, sizeof(msg), "hello %d", counter++);
        
        int result = lora_transmit(&g_lora, msg);
        
        if (result > 0) {
            ESP_LOGI(TAG, "Sent: %s", msg);
        } else {
            ESP_LOGE(TAG, "Failed to send message");
        }
        
        vTaskDelay(pdMS_TO_TICKS(2000));
    }
}
void app_main(void) {
    ESP_LOGI(TAG, "========================");
    ESP_LOGI(TAG, "EDGE DEVICE - LoRa TX");
    ESP_LOGI(TAG, "========================");
    
    if (!lora_init(&g_lora)) {
        ESP_LOGE(TAG, "Failed to initialize LoRa!");
        while(1) { vTaskDelay(pdMS_TO_TICKS(1000)); }
    }
    
    ESP_LOGI(TAG, "LoRa initialized. Sending hello messages...");
    

    loop();
}
