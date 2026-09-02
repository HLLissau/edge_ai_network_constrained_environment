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

#include <stdbool.h>
#include <stdint.h>
#include <string.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "esp_system.h"
#include "esp_chip_info.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "driver/gpio.h"

// Include our modules
#include "config.h"
#include "lora_handler.h"
#include "message.h"
#include "inference_wrapper.h"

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
static lora_handler_t g_lora = {0};

static const lora_rfm96w_config_t g_lora_config = {
    .spi_host = LORA_SPI_HOST,
    .sck_pin = LORA_SCK_PIN,
    .miso_pin = LORA_MISO_PIN,
    .mosi_pin = LORA_MOSI_PIN,
    .cs_pin = LORA_CS_PIN,
    .rst_pin = LORA_RST_PIN,
    .irq_pin = LORA_IRQ_PIN,
    .clock_speed_hz = 1000000,
    .frequency_mhz = LORA_FREQUENCY,
    .bandwidth_khz = LORA_BANDWIDTH,
    .spreading_factor = LORA_SPREADING_FACTOR,
    .coding_rate = LORA_CODING_RATE,
    .tx_power = LORA_TX_POWER,
    .sync_word = LORA_SYNC_WORD,
    .preamble_length = LORA_PREAMBLE_LENGTH,
    .verify_version = true,
};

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

static void build_full_payload_test_message(char message[LORA_MAX_PAYLOAD_SIZE + 1]) {
    static const char prefix[] = "{\"test\":\"";
    static const char suffix[] = "\"}";
    const size_t prefix_length = sizeof(prefix) - 1;
    const size_t suffix_length = sizeof(suffix) - 1;

    memcpy(message, prefix, prefix_length);
    memset(message + prefix_length, 'A', LORA_MAX_PAYLOAD_SIZE - prefix_length - suffix_length);
    memcpy(message + LORA_MAX_PAYLOAD_SIZE - suffix_length, suffix, suffix_length);
    message[LORA_MAX_PAYLOAD_SIZE] = '\0';
}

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

#if LORA_FULL_PAYLOAD_TEST_ENABLED
    char full_payload_test_message[LORA_MAX_PAYLOAD_SIZE + 1];
    build_full_payload_test_message(full_payload_test_message);
#else
    // Initialize inference wrapper
    if (!inference_wrapper_init()) {
        ESP_LOGE(TAG, "Failed to initialize inference wrapper");
        // Continue without inference - will use fallback
    }
#endif
    
    while (1) {
#if LORA_FULL_PAYLOAD_TEST_ENABLED
        char* json = full_payload_test_message;
#else
        // Run AI inference
        inference_result_t inference_result = {0};
        bool inference_success = inference_wrapper_run(&inference_result);
        
        char* json = NULL;
        
        if (inference_success && inference_result.class_name != NULL) {
            // Create a results message from inference output
            results_message_t msg = {
                .timestamp = message_get_timestamp(),
                .name = inference_result.class_name,
                .accuracy = inference_result.accuracy
            };
            json = message_generate_results(&msg);
        } else {
            // Fallback: generate a test message if inference failed
            ESP_LOGW(TAG, "Inference failed, using fallback message");
            results_message_t msg = {
                .timestamp = message_get_timestamp(),
                .name = "InferenceError",
                .accuracy = 0.0f
            };
            json = message_generate_results(&msg);
        }
#endif
        
        if (json) {
            size_t json_len = strlen(json);
            ESP_LOGI(TAG, "Sending %u-byte LoRa message", json_len);
            if (json_len <= LORA_MAX_PAYLOAD_SIZE) {
                if (lora_transmit(&g_lora, json) == (int)json_len) {
                    g_messages_sent++;
                    g_last_activity_time = (uint32_t)(esp_timer_get_time() / 1000);
                    led_blink(1, 50);
                } else {
                    g_messages_failed++;
                    ESP_LOGE(TAG, "LoRa transmit failed - check lora_handler logs for details");
                }
            } else {
                g_messages_failed++;
                ESP_LOGE(TAG, "Message too large: %u bytes (maximum %u)",
                         json_len, LORA_MAX_PAYLOAD_SIZE);
            }
#if !LORA_FULL_PAYLOAD_TEST_ENABLED
            message_free(json);
#endif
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
    
    // Initialize LoRa handler
    if (!lora_init(&g_lora, &g_lora_config)) {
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
