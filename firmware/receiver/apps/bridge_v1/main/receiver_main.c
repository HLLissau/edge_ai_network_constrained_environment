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
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "esp_system.h"
#include "esp_chip_info.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "driver/gpio.h"

// Include our modules
#include "config.h"
#include "usb_cdc_handler.h"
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

typedef struct {
    uint8_t *data;
    uint16_t message_id;
    uint16_t fragment_count;
    uint16_t next_fragment_index;
    size_t length;
} image_transfer_t;

static image_transfer_t g_image_transfer = {0};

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
    LORA_PROFILE_RADIO_FIELDS,
    .duty_cycle_percent = LORA_PROFILE_DUTY_CYCLE_PERCENT,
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
static void reset_image_transfer(void)
{
    free(g_image_transfer.data);
    memset(&g_image_transfer, 0, sizeof(g_image_transfer));
}

static bool send_fragment_ack(const message_packet_t *message)
{
    uint8_t ack_packet[MESSAGE_HEADER_SIZE];
    size_t ack_length = 0;
    if (!message_encode_ack(ack_packet, sizeof(ack_packet), message->message_id, message->fragment_index,
                            message->fragment_count, &ack_length)) {
        return false;
    }
    vTaskDelay(3);
    uint32_t wait_ms = lora_duty_cycle_wait_ms(&g_lora, ack_length);
    if (wait_ms > 0) {
        vTaskDelay(pdMS_TO_TICKS(wait_ms) + 1);
    }
    return lora_transmit(&g_lora, ack_packet, ack_length) == (int)ack_length;
}

static bool forward_result_packet(const uint8_t *packet, size_t packet_length, const message_packet_t *message)
{
    if (!usb_cdc_send_bytes(packet, packet_length)) {
        statistics_message_failed();
        statistics_uart_failure();
        ESP_LOGE(TAG, "Failed to forward inference result");
        return false;
    }

    statistics_message_forwarded();
    statistics_uart_success();
    g_last_activity_time = (uint32_t)(esp_timer_get_time() / 1000);
    ESP_LOGI(TAG, "Forwarded inference result %u (%u bytes)", message->message_id,
             message->payload_length);
    if (message->type == MESSAGE_TYPE_RESULT_BATCH && !send_fragment_ack(message)) {
        ESP_LOGW(TAG, "Failed to acknowledge result batch %u", message->message_id);
    }
    led_blink(1, 50);
    return true;
}

static bool receive_image_fragment(const message_packet_t *message)
{
    if (message->fragment_index == 0 &&
        (g_image_transfer.data == NULL || message->message_id != g_image_transfer.message_id)) {
        reset_image_transfer();
        if (message->fragment_count != MESSAGE_RAW_IMAGE_FRAGMENT_COUNT) {
            ESP_LOGW(TAG, "Rejected raw image %u with unexpected fragment count %u", message->message_id,
                     message->fragment_count);
            statistics_message_failed();
            statistics_validation_error();
            return false;
        }

        g_image_transfer.data = malloc(MESSAGE_RAW_IMAGE_SIZE);
        if (g_image_transfer.data == NULL) {
            ESP_LOGE(TAG, "Failed to allocate %u-byte image buffer", MESSAGE_RAW_IMAGE_SIZE);
            statistics_message_failed();
            return false;
        }
        g_image_transfer.message_id = message->message_id;
        g_image_transfer.fragment_count = message->fragment_count;
        ESP_LOGI(TAG, "Receiving raw image %u in %u fragments", message->message_id,
                 message->fragment_count);
    }

    if (g_image_transfer.data != NULL && message->message_id == g_image_transfer.message_id &&
        message->fragment_count == g_image_transfer.fragment_count && message->fragment_index + 1 ==
        g_image_transfer.next_fragment_index) {
        if (!send_fragment_ack(message)) {
            ESP_LOGW(TAG, "Failed to acknowledge duplicate image fragment %u/%u", message->fragment_index + 1,
                     message->fragment_count);
        }
        return true;
    }

    if (g_image_transfer.data == NULL || message->message_id != g_image_transfer.message_id ||
        message->fragment_count != g_image_transfer.fragment_count ||
        message->fragment_index != g_image_transfer.next_fragment_index ||
        g_image_transfer.length + message->payload_length > MESSAGE_RAW_IMAGE_SIZE) {
        ESP_LOGW(TAG, "Rejected out-of-sequence raw image fragment %u/%u", message->fragment_index + 1,
                 message->fragment_count);
        statistics_message_failed();
        statistics_validation_error();
        reset_image_transfer();
        return false;
    }

    memcpy(g_image_transfer.data + g_image_transfer.length, message->payload, message->payload_length);
    g_image_transfer.length += message->payload_length;
    g_image_transfer.next_fragment_index++;

    if (!send_fragment_ack(message)) {
        ESP_LOGW(TAG, "Failed to acknowledge image %u fragment %u/%u", message->message_id,
                 message->fragment_index + 1, message->fragment_count);
    }

    if (message->fragment_index == 0 || (message->fragment_index + 1) % 25 == 0 ||
        message->fragment_index + 1 == message->fragment_count) {
        ESP_LOGI(TAG, "Received image %u fragment %u/%u (%u bytes)", message->message_id,
                 message->fragment_index + 1, message->fragment_count, message->payload_length);
    }

    if (g_image_transfer.next_fragment_index != g_image_transfer.fragment_count) {
        return true;
    }

    uint8_t uart_header[MESSAGE_UART_IMAGE_HEADER_SIZE];
    bool forwarded = g_image_transfer.length == MESSAGE_RAW_IMAGE_SIZE &&
                     message_encode_uart_image_header(uart_header, g_image_transfer.message_id,
                                                      g_image_transfer.length) &&
                     usb_cdc_send_bytes(uart_header, sizeof(uart_header)) &&
                     usb_cdc_send_bytes(g_image_transfer.data, g_image_transfer.length);
    if (forwarded) {
        usb_cdc_flush();
        statistics_message_forwarded();
        statistics_uart_success();
        g_last_activity_time = (uint32_t)(esp_timer_get_time() / 1000);
        ESP_LOGI(TAG, "Forwarded raw image %u (%u bytes) over UART", g_image_transfer.message_id,
                 g_image_transfer.length);
        led_blink(1, 50);
    } else {
        statistics_message_failed();
        statistics_uart_failure();
        ESP_LOGE(TAG, "Failed to forward raw image %u over UART", g_image_transfer.message_id);
    }
    reset_image_transfer();
    return forwarded;
}

static bool forward_packet(const uint8_t* packet, size_t packet_length) {
    message_packet_t message;
    if (!message_decode(packet, packet_length, &message)) {
        ESP_LOGW(TAG, "Invalid LoRa packet length=%u", (unsigned)packet_length);
        ESP_LOG_BUFFER_HEXDUMP(TAG, packet, packet_length, ESP_LOG_WARN);
        statistics_message_failed();
        statistics_validation_error();
        return false;
    }

    if (message.type == MESSAGE_TYPE_RESULT || message.type == MESSAGE_TYPE_RESULT_BATCH) {
        return forward_result_packet(packet, packet_length, &message);
    }

    return receive_image_fragment(&message);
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
                ESP_LOGI(TAG, "Received LoRa packet: length=%d RSSI=%d dBm (raw=0x%02X)", received_len,
                         lora_rfm96w_last_rssi_dbm(&g_lora.radio),
                         lora_rfm96w_last_rssi_raw(&g_lora.radio));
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
    
    // Initialize USB CDC (Receiver -> Laptop): interface 0 = console, interface 1 = binary protocol data.
    // Replaces the previous UART0 link, whose GPIO43/44 pins are not wired to this
    // board's native USB port, so application writes never reached the laptop.
    if (!usb_cdc_init()) {
        ESP_LOGE(TAG, "Failed to initialize USB CDC");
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
