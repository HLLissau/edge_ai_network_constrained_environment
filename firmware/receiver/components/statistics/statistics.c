/**
 * Statistics Module Implementation
 * ESP-IDF Version
 */

#include "statistics.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

// ============================================================================
// STATIC VARIABLES
// ============================================================================

static const char* TAG = TAG_STATS;

// Global statistics structure
static statistics_t g_stats = {0};

// Mutex for thread-safe access
static SemaphoreHandle_t g_stats_mutex = NULL;

// ============================================================================
// STATIC HELPER FUNCTIONS
// ============================================================================

/**
 * @brief Calculate success rate.
 */
static float _calculate_success_rate(void) {
    uint32_t total = g_stats.messages_forwarded + g_stats.messages_failed;
    if (total == 0) {
        return 0.0f;
    }
    return (float)g_stats.messages_forwarded / total * 100.0f;
}

/**
 * @brief Lock statistics mutex.
 */
static void _lock(void) {
    if (g_stats_mutex) {
        xSemaphoreTake(g_stats_mutex, portMAX_DELAY);
    }
}

/**
 * @brief Unlock statistics mutex.
 */
static void _unlock(void) {
    if (g_stats_mutex) {
        xSemaphoreGive(g_stats_mutex);
    }
}

// ============================================================================
// PUBLIC FUNCTIONS
// ============================================================================

void statistics_init(void) {
    // Create mutex for thread-safe access
    g_stats_mutex = xSemaphoreCreateMutex();
    
    if (g_stats_mutex == NULL) {
        ESP_LOGE(TAG, "Failed to create statistics mutex");
    }
    
    statistics_reset();
    ESP_LOGI(TAG, "Statistics module initialized");
}

void statistics_message_forwarded(void) {
    _lock();
    g_stats.messages_forwarded++;
    g_stats.last_activity_time = (uint32_t)(esp_timer_get_time() / 1000);
    _unlock();
}

void statistics_message_failed(void) {
    _lock();
    g_stats.messages_failed++;
    _unlock();
}

void statistics_uart_success(void) {
    _lock();
    g_stats.uart_send_success++;
    _unlock();
}

void statistics_uart_failure(void) {
    _lock();
    g_stats.uart_send_failures++;
    _unlock();
}

void statistics_lora_success(void) {
    _lock();
    g_stats.lora_receive_success++;
    g_stats.messages_received++;
    _unlock();
}

void statistics_lora_failure(void) {
    _lock();
    g_stats.lora_receive_failures++;
    _unlock();
}

void statistics_validation_error(void) {
    _lock();
    g_stats.validation_errors++;
    _unlock();
}

void statistics_json_parse_error(void) {
    _lock();
    g_stats.json_parse_errors++;
    _unlock();
}

void statistics_update_activity(void) {
    _lock();
    g_stats.last_activity_time = (uint32_t)(esp_timer_get_time() / 1000);
    _unlock();
}

void statistics_get(statistics_t* stats) {
    if (!stats) return;
    
    _lock();
    memcpy(stats, &g_stats, sizeof(statistics_t));
    
    // Calculate dynamic values
    stats->uptime_seconds = (uint32_t)(esp_timer_get_time() / 1000000); // Convert us to seconds
    stats->success_rate = _calculate_success_rate();
    _unlock();
}

void statistics_print(void) {
    statistics_t stats;
    statistics_get(&stats);
    
    ESP_LOGI(TAG, "=== RECEIVER STATISTICS ===");
    ESP_LOGI(TAG, "Uptime: %lu seconds", stats.uptime_seconds);
    ESP_LOGI(TAG, "Messages received: %lu", stats.messages_received);
    ESP_LOGI(TAG, "Messages forwarded: %lu", stats.messages_forwarded);
    ESP_LOGI(TAG, "Messages failed: %lu", stats.messages_failed);
    ESP_LOGI(TAG, "UART success: %lu", stats.uart_send_success);
    ESP_LOGI(TAG, "UART failures: %lu", stats.uart_send_failures);
    ESP_LOGI(TAG, "LoRa success: %lu", stats.lora_receive_success);
    ESP_LOGI(TAG, "LoRa failures: %lu", stats.lora_receive_failures);
    ESP_LOGI(TAG, "Validation errors: %lu", stats.validation_errors);
    ESP_LOGI(TAG, "JSON parse errors: %lu", stats.json_parse_errors);
    ESP_LOGI(TAG, "Success rate: %.1f%%", stats.success_rate);
    ESP_LOGI(TAG, "==========================");
}

void statistics_reset(void) {
    _lock();
    memset(&g_stats, 0, sizeof(g_stats));
    _unlock();
    ESP_LOGI(TAG, "Statistics reset");
}
