/**
 * Edge Device Firmware Main Application
 * ESP-IDF Version
 * 
 * DTU Masters Thesis Project: Embedded AI Edge Device with LoRa Communication
 * 
 * This firmware runs on the ESP32S3 Sense edge device.
 * It generates/senses data, performs AI inference (future), and transmits
 * JSON messages via LoRa (RFM96W 433MHz) to the receiver.
 * 
 * PoC Mode: Generates test messages for pipeline validation.
 * 
 * Message Types:
 * - results: {"timestamp": "ISO8601", "result": {"Name": "string", "accuracy": float}}
 * - rawData: {"timestamp": "ISO8601", "bitstring": "string", "sizeOfBitstring": int}
 */

#include <stdio.h>
#include <stdbool.h>
#include <stdint.h>
#include <string.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/semphr.h"
#include "esp_system.h"
#include "esp_chip_info.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "driver/gpio.h"

// Include our modules
#include "config.h"
#include "uart_handler.h"
#include "lora_handler.h"
#include "message.h"

// ============================================================================
// LOG TAG
// ============================================================================

static const char* TAG = TAG_MAIN;

// ============================================================================
// GLOBAL VARIABLES
// ============================================================================

// Statistics
static uint32_t g_messages_sent = 0;
static uint32_t g_messages_failed = 0;
static uint32_t g_last_activity_time = 0;

// ============================================================================
// LED FEEDBACK
// ============================================================================

#if LED_FEEDBACK_ENABLED

static void led_init(void) {
    gpio_reset_pin(LED_PIN);
    gpio_set_direction(LED_PIN, GPIO_MODE_OUTPUT);
    gpio_set_level(LED_PIN, 0);
}

static void led_set(bool state) {
    gpio_set_level(LED_PIN, state ? 1 : 0);
}

static void led_blink(int count, int duration_ms) {
    for (int i = 0; i < count; i++) {
        led_set(true);
        vTaskDelay(pdMS_TO_TICKS(duration_ms));
        led_set(false);
        vTaskDelay(pdMS_TO_TICKS(duration_ms));
    }
}

#else

static void led_init(void) {}
static void led_set(bool state) {}
static void led_blink(int count, int duration_ms) {}

#endif

// ============================================================================
// STATISTICS & MONITORING
// ============================================================================

/**
 * @brief Print statistics to log.
 */
static void print_statistics(void) {
    uint32_t uptime_ms = (uint32_t)(esp_timer_get_time() / 1000);
    uint32_t uptime_sec = uptime_ms / 1000;
    
    ESP_LOGI(TAG, "=== EDGE DEVICE STATISTICS ===");
    ESP_LOGI(TAG, "Uptime: %lu seconds", uptime_sec);
    ESP_LOGI(TAG, "Messages sent: %lu", g_messages_sent);
    ESP_LOGI(TAG, "Messages failed: %lu", g_messages_failed);
    
    if (g_messages_sent > 0) {
        float success_rate = (float)g_messages_sent / 
                              (g_messages_sent + g_messages_failed) * 100;
        ESP_LOGI(TAG, "Success rate: %.1f%%", success_rate);
    }
    
    ESP_LOGI(TAG, "============================");
}

// ============================================================================
// MAIN TASK
// ============================================================================

/**
 * @brief Main edge device task.
 * 
 * Generates test messages (PoC) or senses data (production)
 * and transmits them via LoRa.
 * 
 * @param pvParameters Task parameters (unused)
 */
static void edge_task(void* pvParameters) {
    (void)pvParameters;
    
    ESP_LOGI(TAG, "Edge device task started");
    
    while (1) {
        // Generate and transmit messages
        char* json = NULL;
        
        if (g_lora.in_test_mode) {
            // In PoC/test mode, generate test messages
            static uint32_t test_counter = 0;
            float accuracy = 0.85f + (test_counter % 3) * 0.05f;
            char name[64];
            snprintf(name, sizeof(name), "EdgeInference_%lu", test_counter / 2);
            if (test_counter % 2 == 0) {
                json = message_generate_test_results(name, accuracy);
            } else {
                char bitstring[MAX_BITSTRING_SIZE + 1];
                int length = 20 + (test_counter % 5) * 10;
                if (length > MAX_BITSTRING_SIZE) length = MAX_BITSTRING_SIZE;
                for (int i = 0; i < length; i++) {
                    bitstring[i] = (i % 2 == 0) ? '1' : '0';
                }
                bitstring[length] = '\0';
                json = message_generate_test_rawdata(bitstring);
            }
            test_counter++;
        } else {
            // In production mode, generate actual sensor data messages
            // TODO: Replace with real sensor/AI inference data
            // For now, still generate test messages for verification
            static uint32_t prod_counter = 0;
            float accuracy = 0.85f + (prod_counter % 3) * 0.05f;
            char name[64];
            snprintf(name, sizeof(name), "EdgeInference_%lu", prod_counter / 2);
            if (prod_counter % 2 == 0) {
                json = message_generate_test_results(name, accuracy);
            } else {
                char bitstring[MAX_BITSTRING_SIZE + 1];
                int length = 20 + (prod_counter % 5) * 10;
                if (length > MAX_BITSTRING_SIZE) length = MAX_BITSTRING_SIZE;
                for (int i = 0; i < length; i++) {
                    bitstring[i] = (i % 2 == 0) ? '1' : '0';
                }
                bitstring[length] = '\0';
                json = message_generate_test_rawdata(bitstring);
            }
            prod_counter++;
        }
        
        if (json) {
            size_t json_len = strlen(json);
            if (json_len <= MAX_MESSAGE_SIZE) {
                if (lora_transmit(&g_lora, json) == (int)json_len) {
                    g_messages_sent++;
                    led_blink(1, 50);
                } else {
                    g_messages_failed++;
                    ESP_LOGE(TAG, "LoRa transmit failed - check lora_handler logs for details");
                }
            } else {
                g_messages_failed++;
                ESP_LOGE(TAG, "Message too large");
            }
            message_free(json);
        } else {
            g_messages_failed++;
            ESP_LOGE(TAG, "Failed to generate message");
        }
        
        // Delay between messages (configurable via TEST_MESSAGE_INTERVAL_MS in config.h)
        vTaskDelay(pdMS_TO_TICKS(TEST_MESSAGE_INTERVAL_MS));
    }
}

// ============================================================================
// STATISTICS TASK
// ============================================================================

/**
 * @brief Statistics reporting task.
 * 
 * Periodically prints statistics and performs heartbeat LED blink.
 * 
 * @param pvParameters Task parameters (unused)
 */
static void stats_task(void* pvParameters) {
    (void)pvParameters;
    
    ESP_LOGI(TAG, "Statistics task started");
    
    TickType_t last_stats_time = xTaskGetTickCount();
    TickType_t last_heartbeat_time = xTaskGetTickCount();
    
    while (1) {
        vTaskDelay(pdMS_TO_TICKS(100));
        
        TickType_t current_time = xTaskGetTickCount();
        
        // Print statistics every 10 seconds
        if (pdTICKS_TO_MS(current_time - last_stats_time) >= 10000) {
            print_statistics();
            lora_print_stats(&g_lora);
            last_stats_time = current_time;
        }
        
        // Heartbeat LED every 5 seconds (if no activity)
        uint32_t current_time_ms = (uint32_t)(esp_timer_get_time() / 1000);
        if (current_time_ms - g_last_activity_time >= 5000 &&
            pdTICKS_TO_MS(current_time - last_heartbeat_time) >= 5000) {
            led_blink(1, 200);
            last_heartbeat_time = current_time;
        }
    }
}

// ============================================================================
// MAIN APPLICATION ENTRY
// ============================================================================

void app_main(void) {
    // ================================================================
    // INITIALIZE ESP32S3
    // ================================================================
    
    ESP_LOGI(TAG, "========================================");
    ESP_LOGI(TAG, "EDGE DEVICE FIRMWARE - DTU EMBEDDED AI");
    ESP_LOGI(TAG, "ESP-IDF Version: %s", esp_get_idf_version());
    ESP_LOGI(TAG, "========================================");
    ESP_LOGI(TAG, "");
    
    // Print chip information
    esp_chip_info_t chip_info;
    esp_chip_info(&chip_info);
    ESP_LOGI(TAG, "Chip: %s, Cores: %d, Revision: %d",
             CONFIG_IDF_TARGET, chip_info.cores, chip_info.revision);
    
    ESP_LOGI(TAG, "");
    
    // ================================================================
    // INITIALIZE SUBSYSTEMS
    // ================================================================
    
    // Initialize LED
    led_init();
    
    // Initialize UART (for debugging)
    if (!uart_init(&g_uart_debug, UART_NUM_0, UART_TXD, UART_RXD, SERIAL_BAUD_RATE)) {
        ESP_LOGE(TAG, "Failed to initialize UART");
        // Continue anyway - UART is just for debugging
    }
    
    // Initialize LoRa handler
    if (!lora_init(&g_lora)) {
        ESP_LOGE(TAG, "Failed to initialize LoRa handler");
        while (1) {
            led_blink(3, 200);
            vTaskDelay(pdMS_TO_TICKS(1000));
        }
    }
    
    ESP_LOGI(TAG, "All subsystems initialized");
    ESP_LOGI(TAG, "Starting message transmission...");
    ESP_LOGI(TAG, "");
    
    // Signal ready with LED
    led_blink(3, 100);
    
    // ================================================================
    // CREATE TASKS
    // ================================================================
    
    // Main edge task (high priority)
    xTaskCreatePinnedToCore(
        edge_task,           // Task function
        "edge_task",         // Name
        8192,               // Stack size (bytes)
        NULL,               // Parameters
        5,                  // Priority (0-25, higher = more important)
        NULL,               // Task handle
        0                  // Core 0 (PRO CPU)
    );
    
    // Statistics task (low priority)
    xTaskCreatePinnedToCore(
        stats_task,         // Task function
        "stats_task",       // Name
        4096,               // Stack size (bytes)
        NULL,               // Parameters
        1,                  // Priority
        NULL,               // Task handle
        0                  // Core 0 (PRO CPU)
    );
    
    ESP_LOGI(TAG, "Tasks created successfully");
}
