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
 */

#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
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
#include "camera.h"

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
static uint32_t g_next_message_id = 1;

// Keep both payload paths available, but default to the simpler shared-fragment test message.
static bool g_send_simple_message = true;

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
// RESULT TRANSMIT HELPERS
// ============================================================================

static bool send_result_payload(void) {
    char name[256];
    snprintf(name, sizeof(name),
             "LoRa-result-%lu-%lu-%s",
             (unsigned long)(esp_timer_get_time() / 1000),
             (unsigned long)g_next_message_id,
             "fragment-test");

    results_message_t result_msg = {
        .timestamp = message_get_timestamp(),
        .name = name,
        .accuracy = 0.99f
    };

    char* json = message_generate_results(&result_msg);
    if (!json) {
        ESP_LOGE(TAG, "Failed to generate result JSON");
        g_messages_failed++;
        return false;
    }

    size_t json_len = strlen(json);
    ESP_LOGI(TAG, "Sending result message over LoRa (%zu bytes)", json_len);
    bool success = false;

    message_protocol_fragment_t* shared_fragments = NULL;
    size_t fragment_count = 0;
    uint32_t message_id = g_next_message_id++;

    if (message_protocol_split_lora(json,
                                  LORA_MAX_PAYLOAD_SIZE,
                                  message_id,
                                  &shared_fragments,
                                  &fragment_count)) {
        success = true;
        for (size_t i = 0; i < fragment_count; ++i) {
            int written = lora_transmit(&g_lora, shared_fragments[i].packet);
            if (written != (int)strlen(shared_fragments[i].packet)) {
                success = false;
                ESP_LOGE(TAG, "LoRa fragment %zu/%zu transmit failed: wrote %d bytes, expected %zu",
                         i + 1, fragment_count, written, strlen(shared_fragments[i].packet));
                break;
            }
        }

        message_protocol_free_fragment_packets(shared_fragments, fragment_count);
        free(shared_fragments);
    } else {
        ESP_LOGE(TAG, "Failed to split result payload into LoRa fragments");
    }

    if (success) {
        g_messages_sent++;
        g_last_activity_time = (uint32_t)(esp_timer_get_time() / 1000);
        led_blink(1, 50);
    } else {
        g_messages_failed++;
        ESP_LOGE(TAG, "Result transmit failed");
    }

    message_free(json);
    return success;
}

static bool send_image_payload(void) {
    uint8_t* frame = malloc(FRAME_W * FRAME_H * FRAME_C);
    if (!frame) {
        ESP_LOGE(TAG, "Failed to allocate image buffer");
        g_messages_failed++;
        return false;
    }

    if (!camera_init()) {
        ESP_LOGE(TAG, "Failed to initialize camera for image capture");
        free(frame);
        g_messages_failed++;
        return false;
    }

    if (!camera_capture_frame(frame)) {
        ESP_LOGE(TAG, "Failed to capture camera frame");
        camera_deinit();
        free(frame);
        g_messages_failed++;
        return false;
    }

    image_message_t image_msg = {
        .timestamp = message_get_timestamp(),
        .width = FRAME_W,
        .height = FRAME_H,
        .encoding = "rgb565",
        .data = frame,
        .data_len = (size_t)FRAME_W * FRAME_H * FRAME_C
    };

    char* json = message_generate_image(&image_msg);
    camera_deinit();
    free(frame);

    if (!json) {
        ESP_LOGE(TAG, "Failed to generate image JSON");
        g_messages_failed++;
        return false;
    }

    size_t json_len = strlen(json);
    ESP_LOGI(TAG, "Sending image over LoRa (%zu bytes)", json_len);
    bool success = false;

    message_protocol_fragment_t* shared_fragments = NULL;
    size_t fragment_count = 0;
    uint32_t message_id = g_next_message_id++;

    if (message_protocol_split_lora(json,
                                  LORA_MAX_PAYLOAD_SIZE,
                                  message_id,
                                  &shared_fragments,
                                  &fragment_count)) {
        success = true;
        for (size_t i = 0; i < fragment_count; ++i) {
            int written = lora_transmit(&g_lora, shared_fragments[i].packet);
            if (written != (int)strlen(shared_fragments[i].packet)) {
                success = false;
                ESP_LOGE(TAG, "LoRa image fragment %zu/%zu transmit failed: wrote %d bytes, expected %zu",
                         i + 1, fragment_count, written, strlen(shared_fragments[i].packet));
                break;
            }
        }

        message_protocol_free_fragment_packets(shared_fragments, fragment_count);
        free(shared_fragments);
    } else {
        ESP_LOGE(TAG, "Failed to split image payload into LoRa fragments");
    }

    if (success) {
        g_messages_sent++;
        g_last_activity_time = (uint32_t)(esp_timer_get_time() / 1000);
        led_blink(1, 50);
    } else {
        g_messages_failed++;
        ESP_LOGE(TAG, "Image transmit failed");
    }

    message_free(json);
    return success;
}

// ============================================================================
// MAIN TASK
// ============================================================================

/**
 * @brief Main edge device task.
 * 
 * Captures a camera frame and sends it as a JSON image payload over LoRa.
 * 
 * @param pvParameters Task parameters (unused)
 */
static void edge_task(void* pvParameters) {
    (void)pvParameters;
    
    ESP_LOGI(TAG, "Edge device task started");

    while (1) {
        bool success = g_send_simple_message ? send_result_payload() : send_image_payload();
        if (!success) {
            ESP_LOGW(TAG, "%s send attempt failed; retrying after delay",
                     g_send_simple_message ? "Result" : "Image");
        }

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
    BaseType_t edge_task_status = xTaskCreatePinnedToCore(
        edge_task,           // Task function
        "edge_task",         // Name
        8192,               // Stack size (bytes)
        NULL,               // Parameters
        5,                  // Priority (0-25, higher = more important)
        NULL,               // Task handle
        0                  // Core 0 (PRO CPU)
    );
    
    // Statistics task (low priority)
    BaseType_t stats_task_status = xTaskCreatePinnedToCore(
        stats_task,         // Task function
        "stats_task",       // Name
        4096,               // Stack size (bytes)
        NULL,               // Parameters
        1,                  // Priority
        NULL,               // Task handle
        0                  // Core 0 (PRO CPU)
    );
    
    if (edge_task_status != pdPASS || stats_task_status != pdPASS) {
        ESP_LOGE(TAG, "Failed to create application tasks");
        while (1) {
            led_blink(5, 100);
            vTaskDelay(pdMS_TO_TICKS(1000));
        }
    }

    ESP_LOGI(TAG, "Tasks created successfully");
}
