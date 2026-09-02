/**
 * Receiver Firmware Main Application
 * ESP-IDF Version
 * 
 * DTU Masters Thesis Project: Embedded AI Edge Device with LoRa Communication
 * 
 * This firmware runs on the ESP32S3 receiver device.
 * It receives binary messages from the edge device via LoRa (RFM96W 433MHz)
 * and forwards them to the laptop via UART-over-USB.
 * 
 * PoC Mode: When TEST_MODE is enabled, this firmware generates test messages
 * instead of receiving from LoRa, allowing pipeline validation.
 * 
 * Message Types:
 * - result: inference label and confidence
 * - raw image: binary image fragments
 */

#include <stdbool.h>
#include <stdint.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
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
#include "message_protocol.h"
#include "statistics.h"

// ============================================================================
// LOG TAG
// ============================================================================

static const char* TAG = TAG_MAIN;

// ============================================================================
// GLOBAL VARIABLES
// ============================================================================

static uint8_t message_buffer[MESSAGE_MAX_PACKET_SIZE];
static uint16_t g_active_image_id = 0;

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
 * @brief Forward one validated binary LoRa packet to UART.
 *
 * @param packet The complete LoRa packet
 * @param packet_length Number of bytes in packet
 * @return true if successful
 */
static bool forward_packet(const uint8_t* packet, size_t packet_length) {
    message_packet_t message;
    if (!message_decode(packet, packet_length, &message)) {
        ESP_LOGW(TAG, "Invalid LoRa packet");
        statistics_message_failed();
        statistics_validation_error();
        return false;
    }

    bool success = uart_send_bytes(&g_uart_laptop, packet, packet_length);
    if (success) {
        statistics_message_forwarded();
        statistics_uart_success();
        g_last_activity_time = (uint32_t)(esp_timer_get_time() / 1000);
        if (message.type == MESSAGE_TYPE_RESULT) {
            ESP_LOGI(TAG, "Forwarded inference result %u (%u bytes)", message.message_id,
                     message.payload_length);
        } else if (message.fragment_index == 0 || message.message_id != g_active_image_id) {
            g_active_image_id = message.message_id;
            ESP_LOGI(TAG, "Receiving raw image %u in %u fragments", message.message_id,
                     message.fragment_count);
        }

        if (message.type == MESSAGE_TYPE_RAW_IMAGE &&
            (message.fragment_index == 0 || (message.fragment_index + 1) % 25 == 0 ||
             message.fragment_index + 1 == message.fragment_count)) {
            ESP_LOGI(TAG, "Forwarded image %u fragment %u/%u (%u bytes)", message.message_id,
                     message.fragment_index + 1, message.fragment_count, message.payload_length);
        }
        if (message.type == MESSAGE_TYPE_RAW_IMAGE && message.fragment_index + 1 == message.fragment_count) {
            ESP_LOGI(TAG, "Forwarded raw image %u", message.message_id);
            g_active_image_id = 0;
        }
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
 * Receives binary messages from LoRa and forwards them to UART.
 * 
 * @param pvParameters Task parameters (unused)
 */
static void receiver_task(void* pvParameters) {
    (void)pvParameters;
    
    ESP_LOGI(TAG, "Receiver task started");
    
    while (1) {
        // Check if LoRa has a message
        if (lora_available(&g_lora)) {
            int received_len = lora_receive(&g_lora, message_buffer, sizeof(message_buffer));
            
            if (received_len > 0) {
                statistics_lora_success();
                forward_packet(message_buffer, (size_t)received_len);
            } else {
                statistics_lora_failure();
            }
        }
        
        // Small delay to prevent CPU overload
        vTaskDelay(pdMS_TO_TICKS(10));
    }
}

// ============================================================================
// STATISTICS TASK
// ============================================================================

static void stats_task(void* pvParameters) {
    (void)pvParameters;

    ESP_LOGI(TAG, "Statistics task started");

    TickType_t last_stats_time = xTaskGetTickCount();
    TickType_t last_heartbeat_time = xTaskGetTickCount();

    while (1) {
        vTaskDelay(pdMS_TO_TICKS(100));

        TickType_t current_time = xTaskGetTickCount();

        if (pdTICKS_TO_MS(current_time - last_stats_time) >= (STATISTICS_INTERVAL_SEC * 1000)) {
            print_statistics();
            last_stats_time = current_time;
        }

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
