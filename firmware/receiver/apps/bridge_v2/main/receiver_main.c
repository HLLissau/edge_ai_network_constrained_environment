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
#include <stdio.h>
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
    int64_t first_fragment_received_us;
    int64_t last_fragment_received_us;
    int64_t ack_duty_wait_start_us;  // radio counter snapshots at the first fragment
    int64_t ack_airtime_start_us;
    uint16_t duplicate_fragments;
    bool complete;
} image_transfer_t;

static image_transfer_t g_image_transfer = {0};
static uint16_t g_last_completed_image_id = 0;
static bool g_has_completed_image = false;
static uint16_t g_last_result_id = 0;
static bool g_has_forwarded_result = false;
static uint8_t g_usb_command[MESSAGE_HEADER_SIZE];
static size_t g_usb_command_length = 0;
static bool g_start_pending = false;
static bool g_experiment_active = false;
static uint16_t g_command_id = 0;
static uint8_t g_start_attempts = 0;
static int64_t g_start_retry_us = 0;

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

static bool send_ack(uint16_t message_id, uint16_t fragment_index, uint16_t fragment_count)
{
    uint8_t ack_packet[MESSAGE_HEADER_SIZE];
    size_t ack_length = 0;
    if (!message_encode_ack(ack_packet, sizeof(ack_packet), message_id, fragment_index,
                            fragment_count, &ack_length)) {
        return false;
    }
    // The sender polls TX_DONE every two ticks before switching its half-duplex radio to RX.
    vTaskDelay(3);
    return lora_transmit(&g_lora, ack_packet, ack_length) == (int)ack_length;
}

static bool send_fragment_ack(const message_packet_t *message)
{
    return send_ack(message->message_id, message->fragment_index, message->fragment_count);
}

static bool forward_result_packet(const uint8_t *packet, size_t packet_length, const message_packet_t *message)
{
    // A retransmitted result whose ACK was lost is acknowledged again but not forwarded twice.
    if (g_has_forwarded_result && message->message_id == g_last_result_id) {
        return send_fragment_ack(message);
    }

    const int64_t forward_start_us = esp_timer_get_time();
    if (!usb_cdc_send_bytes(packet, packet_length)) {
        statistics_message_failed();
        statistics_uart_failure();
        ESP_LOGE(TAG, "Failed to forward inference result");
        return false;
    }
    usb_cdc_flush();
    const uint32_t forward_us = (uint32_t)(esp_timer_get_time() - forward_start_us);
    uint8_t report[MESSAGE_HEADER_SIZE + MESSAGE_FORWARD_REPORT_SIZE];
    size_t report_length = 0;
    if (!message_encode_forward_report(report, sizeof(report), message->message_id, forward_us,
                                       (uint32_t)packet_length, &report_length) ||
        !usb_cdc_send_bytes(report, report_length)) {
        ESP_LOGW(TAG, "Failed to send forward report for result %u", message->message_id);
    } else {
        usb_cdc_flush();
    }

    statistics_message_forwarded();
    statistics_uart_success();
    g_last_activity_time = (uint32_t)(esp_timer_get_time() / 1000);
    g_last_result_id = message->message_id;
    g_has_forwarded_result = true;
    ESP_LOGI(TAG, "Forwarded inference %s %u (%u bytes)",
             message->type == MESSAGE_TYPE_RESULT_BATCH ? "result batch" : "result",
             message->message_id, message->payload_length);
    if (!send_fragment_ack(message)) {
        ESP_LOGW(TAG, "Failed to acknowledge result %u", message->message_id);
    }
    led_blink(1, 50);
    return true;
}

static bool receive_image_fragment(const message_packet_t *message)
{
    if (!message_image_fragment_is_valid(message)) {
        ESP_LOGW(TAG, "Rejected malformed image fragment %u/%u; retaining transfer state",
                 message->fragment_index + 1, message->fragment_count);
        statistics_message_failed();
        statistics_validation_error();
        return false;
    }
    if (message->fragment_index == 0 &&
        (g_image_transfer.data == NULL || message->message_id != g_image_transfer.message_id)) {
        reset_image_transfer();
        // Message IDs restart when the edge reboots, so only the result just before an image is deduplicated.
        g_has_forwarded_result = false;
        g_image_transfer.data = malloc(MESSAGE_MAX_IMAGE_SIZE);
        if (g_image_transfer.data == NULL) {
            ESP_LOGE(TAG, "Failed to allocate %u-byte image buffer", MESSAGE_MAX_IMAGE_SIZE);
            statistics_message_failed();
            return false;
        }
        g_image_transfer.message_id = message->message_id;
        g_image_transfer.fragment_count = message->fragment_count;
        g_image_transfer.first_fragment_received_us = esp_timer_get_time();
        g_image_transfer.ack_duty_wait_start_us = g_lora.radio.duty_wait_us_total;
        g_image_transfer.ack_airtime_start_us = g_lora.radio.airtime_us_total;
        ESP_LOGI(TAG, "Receiving image %u in %u fragments", message->message_id,
                 message->fragment_count);
    }

    if (g_image_transfer.data != NULL && message->message_id == g_image_transfer.message_id &&
        message->fragment_count == g_image_transfer.fragment_count && message->fragment_index + 1 ==
        g_image_transfer.next_fragment_index) {
        g_image_transfer.duplicate_fragments++;
        if (!send_fragment_ack(message)) {
            ESP_LOGW(TAG, "Failed to acknowledge duplicate image fragment %u/%u", message->fragment_index + 1,
                     message->fragment_count);
        }
        return true;
    }

    if (g_image_transfer.data == NULL || g_image_transfer.complete ||
        message->message_id != g_image_transfer.message_id ||
        message->fragment_count != g_image_transfer.fragment_count ||
        message->fragment_index != g_image_transfer.next_fragment_index ||
        message->payload_length == 0 ||
        g_image_transfer.length + message->payload_length > MESSAGE_MAX_IMAGE_SIZE) {
        ESP_LOGW(TAG, "Rejected out-of-sequence image fragment %u/%u; retaining transfer state", message->fragment_index + 1,
                 message->fragment_count);
        statistics_message_failed();
        statistics_validation_error();
        return false;
    }

    memcpy(g_image_transfer.data + g_image_transfer.length, message->payload, message->payload_length);
    g_image_transfer.length += message->payload_length;
    g_image_transfer.last_fragment_received_us = esp_timer_get_time();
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

    g_image_transfer.complete = true;
    ESP_LOGI(TAG, "Received all fragments for image %u (%u bytes); awaiting metadata",
             g_image_transfer.message_id, (unsigned)g_image_transfer.length);
    return true;
}

static bool receive_image_metadata(const message_packet_t *message)
{
    const int64_t metadata_received_us = esp_timer_get_time();
    message_image_metadata_t metadata;
    if (!message_decode_image_metadata(message, &metadata)) {
        ESP_LOGW(TAG, "Rejected malformed image metadata");
        statistics_message_failed();
        statistics_validation_error();
        return false;
    }

    if (g_image_transfer.data == NULL && g_has_completed_image &&
        message->message_id == g_last_completed_image_id) {
        return send_fragment_ack(message);
    }

    const size_t expected_fragments = (metadata.image_size + MESSAGE_MAX_PAYLOAD_SIZE - 1) /
                                      MESSAGE_MAX_PAYLOAD_SIZE;
    if (g_image_transfer.data == NULL || !g_image_transfer.complete ||
        message->message_id != g_image_transfer.message_id || metadata.image_size != g_image_transfer.length ||
        expected_fragments != g_image_transfer.fragment_count ||
        (metadata.image_format == MESSAGE_IMAGE_FORMAT_RAW &&
         metadata.image_size != MESSAGE_RAW_IMAGE_SIZE)) {
        ESP_LOGW(TAG, "Image metadata does not match completed image %u", message->message_id);
        statistics_message_failed();
        statistics_validation_error();
        return false;
    }

    const message_receiver_measurements_t receiver = {
        .receive_duration_ms = (uint32_t)((g_image_transfer.last_fragment_received_us -
                                           g_image_transfer.first_fragment_received_us) / 1000),
        .has_timing = true,
        .metadata_wait_ms = (uint32_t)((metadata_received_us -
                                        g_image_transfer.last_fragment_received_us) / 1000),
        .ack_duty_wait_ms = (uint32_t)((g_lora.radio.duty_wait_us_total -
                                        g_image_transfer.ack_duty_wait_start_us) / 1000),
        .ack_airtime_ms = (uint32_t)((g_lora.radio.airtime_us_total -
                                      g_image_transfer.ack_airtime_start_us) / 1000),
        .duplicate_fragments = g_image_transfer.duplicate_fragments,
    };
    char json[MESSAGE_MAX_METADATA_SIZE];
    size_t json_length = 0;
    if (!message_format_image_measurements(json, sizeof(json), message->message_id,
                                           &receiver, &metadata, &json_length)) {
        ESP_LOGE(TAG, "Failed to format image measurements for image %u", message->message_id);
        statistics_message_failed();
        return false;
    }

    const int64_t forward_start_us = esp_timer_get_time();
    uint8_t uart_header[MESSAGE_UART_IMAGE_HEADER_SIZE];
    bool forwarded = message_encode_uart_image_header(uart_header, g_image_transfer.message_id,
                                                      g_image_transfer.length, metadata.image_format,
                                                      metadata.jpeg_quality, json_length) &&
                     usb_cdc_send_bytes(uart_header, sizeof(uart_header)) &&
                     usb_cdc_send_bytes(g_image_transfer.data, g_image_transfer.length) &&
                     usb_cdc_send_bytes((const uint8_t *)json, json_length);
    if (forwarded) {
        usb_cdc_flush();
        const uint32_t forward_us = (uint32_t)(esp_timer_get_time() - forward_start_us);
        const uint32_t forwarded_bytes =
            (uint32_t)(sizeof(uart_header) + g_image_transfer.length + json_length);
        uint8_t report[MESSAGE_HEADER_SIZE + MESSAGE_FORWARD_REPORT_SIZE];
        size_t report_length = 0;
        if (!message_encode_forward_report(report, sizeof(report), g_image_transfer.message_id,
                                           forward_us, forwarded_bytes, &report_length) ||
            !usb_cdc_send_bytes(report, report_length)) {
            ESP_LOGW(TAG, "Failed to send forward report for image %u", g_image_transfer.message_id);
        } else {
            usb_cdc_flush();
        }
        statistics_message_forwarded();
        statistics_uart_success();
        g_last_activity_time = (uint32_t)(esp_timer_get_time() / 1000);
        ESP_LOGI(TAG, "Forwarded %s image %u (%u bytes) with JSON metadata over USB",
                 metadata.image_format == MESSAGE_IMAGE_FORMAT_RAW ? "RAW" : "JPEG",
                 g_image_transfer.message_id, (unsigned)g_image_transfer.length);
        led_blink(1, 50);
        g_last_completed_image_id = g_image_transfer.message_id;
        g_has_completed_image = true;
        reset_image_transfer();
        if (!send_fragment_ack(message)) {
            ESP_LOGW(TAG, "Failed to acknowledge metadata for image %u", message->message_id);
        }
        return true;
    }

    statistics_message_failed();
    statistics_uart_failure();
    ESP_LOGE(TAG, "Failed to forward image %u over USB", g_image_transfer.message_id);
    return false;
}

static bool forward_experiment_status(uint16_t command_id, message_experiment_status_t status)
{
    uint8_t packet[MESSAGE_HEADER_SIZE + 1];
    size_t length = 0;
    if (!message_encode_experiment_status(packet, sizeof(packet), command_id, status, &length) ||
        !usb_cdc_send_bytes(packet, length)) {
        ESP_LOGE(TAG, "Failed to forward experiment %u status %u", command_id, (unsigned)status);
        statistics_uart_failure();
        return false;
    }
    return true;
}

static void poll_usb_commands(void)
{
    size_t length = 0;
    uint8_t bytes[64];
    if (!usb_cdc_read_bytes(bytes, sizeof(bytes), &length)) {
        return;
    }
    for (size_t i = 0; i < length; ++i) {
        g_usb_command[g_usb_command_length++] = bytes[i];
        if (g_usb_command_length != MESSAGE_HEADER_SIZE) {
            continue;
        }
        message_packet_t command;
        if (!message_decode(g_usb_command, sizeof(g_usb_command), &command) ||
            command.type != MESSAGE_TYPE_START) {
            ESP_LOGW(TAG, "Discarding invalid USB command byte");
            memmove(g_usb_command, g_usb_command + 1, MESSAGE_HEADER_SIZE - 1);
            g_usb_command_length--;
            continue;
        }
        g_usb_command_length = 0;
        if (g_experiment_active || g_start_pending) {
            forward_experiment_status(command.message_id,
                command.message_id == g_command_id && g_experiment_active ?
                MESSAGE_EXPERIMENT_ACCEPTED : MESSAGE_EXPERIMENT_BUSY);
            continue;
        }
        g_command_id = command.message_id;
        g_start_pending = true;
        g_start_attempts = 0;
        g_start_retry_us = 0;
        reset_image_transfer();
        g_has_completed_image = false;
        g_has_forwarded_result = false;
        ESP_LOGI(TAG, "Relaying laptop START %u", g_command_id);
    }
}

static void retry_start_command(void)
{
    if (!g_start_pending || esp_timer_get_time() < g_start_retry_us) {
        return;
    }
    if (g_start_attempts >= 3) {
        ESP_LOGE(TAG, "Edge did not acknowledge START %u", g_command_id);
        g_start_pending = false;
        forward_experiment_status(g_command_id, MESSAGE_EXPERIMENT_UNREACHABLE);
        return;
    }
    uint8_t packet[MESSAGE_HEADER_SIZE];
    size_t length = 0;
    if (!message_encode_start(packet, sizeof(packet), g_command_id, &length) ||
        lora_transmit(&g_lora, packet, length) != (int)length) {
        ESP_LOGE(TAG, "Failed to transmit START %u", g_command_id);
    }
    g_start_attempts++;
    g_start_retry_us = esp_timer_get_time() + LORA_START_RESPONSE_TIMEOUT_US;
}

static bool forward_packet(const uint8_t* packet, size_t packet_length) {
    message_packet_t message;
    if (!message_decode(packet, packet_length, &message)) {
        ESP_LOGW(TAG, "Invalid LoRa packet");
        statistics_message_failed();
        statistics_validation_error();
        return false;
    }

    if (message.type == MESSAGE_TYPE_RESULT || message.type == MESSAGE_TYPE_RESULT_BATCH) {
        return forward_result_packet(packet, packet_length, &message);
    }

    if (message.type == MESSAGE_TYPE_IMAGE) {
        return receive_image_fragment(&message);
    }
    if (message.type == MESSAGE_TYPE_IMAGE_METADATA) {
        return receive_image_metadata(&message);
    }
    if (message.type == MESSAGE_TYPE_EXPERIMENT_STATUS) {
        message_experiment_status_t status = (message_experiment_status_t)message.payload[0];
        if (!send_ack(message.message_id, (uint16_t)status, MESSAGE_CONTROL_ACK_FRAGMENT_COUNT)) {
            ESP_LOGW(TAG, "Failed to acknowledge experiment status for %u", message.message_id);
        }
        if (message.message_id == g_command_id) {
            g_start_pending = false;
            g_experiment_active = status == MESSAGE_EXPERIMENT_ACCEPTED;
        }
        return forward_experiment_status(message.message_id, status);
    }

    ESP_LOGW(TAG, "Unexpected LoRa packet type %u", (unsigned)message.type);
    statistics_message_failed();
    statistics_validation_error();
    return false;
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
        poll_usb_commands();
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
        retry_start_command();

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
