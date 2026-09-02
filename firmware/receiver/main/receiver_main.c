/**
 * Receiver Firmware Main Application
 * ESP-IDF Version
 * 
 * DTU Masters Thesis Project: Embedded AI Edge Device with LoRa Communication
 * 
 * This firmware runs on the ESP32S3 receiver device.
 * It receives JSON messages from the edge device via LoRa (RFM96W 433MHz)
 * and forwards them to the laptop via UART-over-USB.
 * 
 * PoC Mode: When TEST_MODE is enabled, this firmware generates test messages
 * instead of receiving from LoRa, allowing pipeline validation.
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
#include "freertos/queue.h"
#include "esp_system.h"
#include "esp_chip_info.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "driver/gpio.h"
#include "driver/uart.h"

// Include our modules
#include "config.h"
#include "uart_handler.h"
#include "lora_handler.h"
#include "message.h"
#include "statistics.h"

// ============================================================================
// LOG TAG
// ============================================================================

static const char* TAG = TAG_MAIN;

// ============================================================================
// GLOBAL VARIABLES
// ============================================================================

// Message buffer
static char message_buffer[MAX_MESSAGE_SIZE + 1]; // +1 for null terminator

// Message queue for decoupling receiver and forwarder tasks
static QueueHandle_t g_message_queue = NULL;

// Statistics are now handled by the statistics module
// Legacy variables kept for backward compatibility if needed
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
    .clock_speed_hz = LORA_SPI_CLOCK_SPEED,
    .frequency_mhz = LORA_FREQUENCY,
    .bandwidth_khz = LORA_BANDWIDTH,
    .spreading_factor = LORA_SPREADING_FACTOR,
    .coding_rate = LORA_CODING_RATE,
    .tx_power = LORA_TX_POWER,
    .sync_word = LORA_SYNC_WORD,
    .preamble_length = LORA_PREAMBLE_LENGTH,
    .verify_version = false,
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
// MESSAGE FORWARDING
// ============================================================================

/**
 * @brief Forward a message from LoRa to UART.
 * 
 * Uses single-parse validation with message_validate_and_detect() for efficiency.
 * Updates statistics module automatically.
 * 
 * @param message The message to forward
 * @return true if successful
 */
static bool forward_message(const char* message) {
    if (!message || strlen(message) == 0) {
        ESP_LOGW(TAG, "Empty message");
        statistics_message_failed();
        return false;
    }
    
    // Validate and detect message type in a single JSON parse
    message_validation_result_t validation = message_validate_and_detect(message);
    
    if (!validation.is_json_valid) {
        ESP_LOGW(TAG, "Invalid JSON, forwarding anyway");
        statistics_json_parse_error();
    } else if (!validation.is_valid) {
        ESP_LOGW(TAG, "Invalid message structure, forwarding anyway");
        statistics_validation_error();
    }
    
    // Send message to UART with newline
    bool success = uart_send_ln(&g_uart_laptop, message);
    
    if (success) {
        statistics_message_forwarded();
        statistics_uart_success();
        g_last_activity_time = (uint32_t)(esp_timer_get_time() / 1000); // ms
        ESP_LOGI(TAG, "Forwarded message: %s", message);
        led_blink(1, 50);
        return true;
    } else {
        statistics_message_failed();
        statistics_uart_failure();
        ESP_LOGE(TAG, "Failed to forward message");
        return false;
    }
}

// ============================================================================
// STATISTICS & MONITORING
// ============================================================================

/**
 * @brief Print statistics to log.
 * 
 * Delegates to the statistics module for centralized statistics printing.
 */
static void print_statistics(void) {
    statistics_print();
}

// ============================================================================
// MAIN TASK
// ============================================================================

/**
 * @brief Main receiver task.
 * 
 * Receives messages from LoRa (or generates test messages in PoC mode)
 * and sends them to the forwarder task via message queue.
 * 
 * @param pvParameters Task parameters (unused)
 */
static void receiver_task(void* pvParameters) {
    (void)pvParameters;
    
    ESP_LOGI(TAG, "Receiver task started");
    
    while (1) {
        // Check if LoRa has a message
        if (lora_available(&g_lora)) {
            int received_len = lora_receive(&g_lora, message_buffer, MAX_MESSAGE_SIZE);
            
            if (received_len > 0) {
                message_buffer[received_len] = '\0';
                
                // Update statistics
                statistics_lora_success();
                
                // Try to send to queue if available, otherwise forward directly
                if (g_message_queue) {
                    char* msg_copy = message_strdup(message_buffer);
                    if (msg_copy) {
                        if (xQueueSend(g_message_queue, &msg_copy, pdMS_TO_TICKS(100)) != pdTRUE) {
                            // Queue full, forward directly
                            forward_message(msg_copy);
                        }
                    } else {
                        // Allocation failed, forward directly
                        forward_message(message_buffer);
                    }
                } else {
                    // No queue, forward directly
                    forward_message(message_buffer);
                }
            } else {
                statistics_lora_failure();
            }
        }
        
        // Small delay to prevent CPU overload
        vTaskDelay(pdMS_TO_TICKS(10));
    }
}

// ============================================================================
// FORWARDER TASK
// ============================================================================

/**
 * @brief Forwarder task.
 * 
 * Receives messages from the queue and forwards them to UART.
 * This decouples receiving from forwarding for better modularity.
 * 
 * @param pvParameters Task parameters (unused)
 */
static void forwarder_task(void* pvParameters) {
    (void)pvParameters;
    
    ESP_LOGI(TAG, "Forwarder task started");
    
    while (1) {
        if (g_message_queue) {
            char* message = NULL;
            
            // Wait for message from queue
            if (xQueueReceive(g_message_queue, &message, portMAX_DELAY) == pdTRUE) {
                forward_message(message);
                message_free(message);
            }
        } else {
            // No queue available, sleep to avoid CPU usage
            vTaskDelay(pdMS_TO_TICKS(100));
        }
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
        
        // Print statistics every STATISTICS_INTERVAL_SEC seconds
        if (pdTICKS_TO_MS(current_time - last_stats_time) >= (STATISTICS_INTERVAL_SEC * 1000)) {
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
    ESP_LOGI(TAG, "RECEIVER FIRMWARE - DTU EMBEDDED AI");
    ESP_LOGI(TAG, "ESP-IDF Version: %s", esp_get_idf_version());
    ESP_LOGI(TAG, "========================================");
    ESP_LOGI(TAG, "");
    
    // Print chip information
    esp_chip_info_t chip_info;
    esp_chip_info(&chip_info);
    ESP_LOGI(TAG, "Chip: %s, Cores: %d, Revision: %d",
             CONFIG_IDF_TARGET, chip_info.cores, chip_info.revision);
    
    // Print mode
    ESP_LOGI(TAG, "Mode: %s", TEST_MODE ? "TEST (PoC)" : "PRODUCTION");
    ESP_LOGI(TAG, "");
    
    // ================================================================
    // INITIALIZE SUBSYSTEMS
    // ================================================================
    
    // Initialize LED
    led_init();
    
    // Initialize statistics module
    statistics_init();
    
    // Initialize UART (Receiver -> Laptop)
    // For ESP32S3, we use USB CDC which is on UART0
    if (!uart_init(&g_uart_laptop, UART_NUM, UART_TXD, UART_RXD, SERIAL_BAUD_RATE)) {
        ESP_LOGE(TAG, "Failed to initialize UART");
        while (1) {
            led_blink(3, 200);
            vTaskDelay(pdMS_TO_TICKS(1000));
        }
    }
    
    // Initialize LoRa handler
    if (!lora_init(&g_lora, &g_lora_config)) {
        ESP_LOGE(TAG, "Failed to initialize LoRa handler");
        // Not fatal in PoC mode
    }
    
    // Create message queue for decoupling receiver and forwarder
    g_message_queue = xQueueCreate(MESSAGE_QUEUE_LENGTH, MESSAGE_QUEUE_ITEM_SIZE);
    if (g_message_queue == NULL) {
        ESP_LOGE(TAG, "Failed to create message queue");
        // Continue without queue - will use direct forwarding
    } else {
        ESP_LOGI(TAG, "Message queue created");
    }
    
    ESP_LOGI(TAG, "All subsystems initialized");
    ESP_LOGI(TAG, "Waiting for messages...");
    ESP_LOGI(TAG, "");
    
    // Signal ready with LED
    led_blink(3, 100);
    
    // ================================================================
    // CREATE TASKS
    // ================================================================
    
    // Main receiver task (high priority)
    xTaskCreatePinnedToCore(
        receiver_task,        // Task function
        "receiver_task",       // Name
        8192,                  // Stack size (bytes)
        NULL,                  // Parameters
        5,                     // Priority (0-25, higher = more important)
        NULL,                  // Task handle
        0                     // Core 0 (PRO CPU)
    );
    
    // Forwarder task (medium priority)
    xTaskCreatePinnedToCore(
        forwarder_task,       // Task function
        "forwarder_task",     // Name
        4096,                  // Stack size (bytes)
        NULL,                  // Parameters
        3,                     // Priority
        NULL,                  // Task handle
        0                     // Core 0 (PRO CPU)
    );
    
    // Statistics task (low priority)
    xTaskCreatePinnedToCore(
        stats_task,            // Task function
        "stats_task",          // Name
        4096,                  // Stack size (bytes)
        NULL,                  // Parameters
        1,                     // Priority
        NULL,                  // Task handle
        0                     // Core 0 (PRO CPU)
    );
    
    ESP_LOGI(TAG, "Tasks created successfully");
}
