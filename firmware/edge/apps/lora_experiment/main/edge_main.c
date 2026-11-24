/**
 * Edge Device Firmware Main Application
 * ESP-IDF Version
 *
 * DTU Masters Thesis Project: Embedded AI Edge Device with LoRa Communication
 *
 * This firmware runs on the ESP32S3 Sense edge device.
 * It generates/senses data, performs AI inference (future), and transmits
 * binary result and raw-image packets via LoRa (RFM96W 433MHz) to the receiver.
 *
 * PoC Mode: Generates test messages for pipeline validation.
 *
 * Message Types:
 * - result: inference label and confidence
 * - raw image: binary image fragments
 */

#include <stdbool.h>
#include <stdint.h>
#include <string.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "esp_system.h"
#include "esp_chip_info.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "driver/gpio.h"

// Include our modules
#include "config.h"
#include "camera.h"
#include "experiment_frame.h"
#include "lora_handler.h"
#include "message_protocol.h"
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
static uint16_t g_message_id = 0;
static lora_handler_t g_lora = {0};
static uint8_t *g_frame_buffer = NULL;
static uint8_t *g_capture_buffer = NULL;
static bool g_has_command = false;
static uint16_t g_command_id = 0;
static message_experiment_status_t g_experiment_status = MESSAGE_EXPERIMENT_FAILED;

static const lora_rfm96w_config_t g_lora_config = {
    .spi_host = LORA_SPI_HOST,
    .sck_pin = LORA_SCK_PIN,
    .miso_pin = LORA_MISO_PIN,
    .mosi_pin = LORA_MOSI_PIN,
    .cs_pin = LORA_CS_PIN,
    .rst_pin = LORA_RST_PIN,
    .irq_pin = LORA_IRQ_PIN,
    .clock_speed_hz = 1000000,
    LORA_PROFILE_RADIO_FIELDS,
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

static uint16_t accuracy_to_per_mille(float accuracy) {
    if (accuracy <= 0.0f) {
        return 0;
    }
    if (accuracy >= 1.0f) {
        return 1000;
    }
    return (uint16_t)(accuracy * 1000.0f + 0.5f);
}

static bool send_packet(const uint8_t *packet, size_t packet_length)
{
    if (lora_transmit(&g_lora, packet, packet_length) != (int)packet_length) {
        g_messages_failed++;
        return false;
    }

    g_messages_sent++;
    g_last_activity_time = (uint32_t)(esp_timer_get_time() / 1000);
    return true;
}

static bool send_experiment_status_once(uint16_t command_id, message_experiment_status_t status)
{
    uint8_t packet[MESSAGE_HEADER_SIZE + 1];
    size_t length = 0;
    if (!message_encode_experiment_status(packet, sizeof(packet), command_id, status, &length)) {
        return false;
    }
    // START's sender also polls TX_DONE every two ticks before switching to RX.
    vTaskDelay(3);
    return send_packet(packet, length);
}

static bool wait_for_fragment_ack(uint16_t image_id, uint16_t fragment_index, uint16_t fragment_count)
{
    uint8_t received_packet[MESSAGE_MAX_PACKET_SIZE];
    TickType_t deadline = xTaskGetTickCount() + pdMS_TO_TICKS(LORA_ACK_TIMEOUT_MS);

    while (xTaskGetTickCount() < deadline) {
        if (lora_available(&g_lora)) {
            int received_length = lora_receive(&g_lora, received_packet, sizeof(received_packet));
            message_packet_t message;
            if (received_length > 0 && message_decode(received_packet, (size_t)received_length, &message)) {
                if (message.type == MESSAGE_TYPE_ACK && message.message_id == image_id &&
                    message.fragment_index == fragment_index && message.fragment_count == fragment_count) {
                    return true;
                }
                if (message.type == MESSAGE_TYPE_START &&
                    !send_experiment_status_once(message.message_id,
                        g_has_command && message.message_id == g_command_id ?
                        g_experiment_status : MESSAGE_EXPERIMENT_BUSY)) {
                    ESP_LOGE(TAG, "Failed to respond to START %u during transfer", message.message_id);
                }
            }
        }
        vTaskDelay(2);
    }

    return false;
}

static bool send_experiment_status(uint16_t command_id, message_experiment_status_t status)
{
    for (uint8_t attempt = 0; attempt < MAX_RETRY_ATTEMPTS; ++attempt) {
        if (send_experiment_status_once(command_id, status) &&
            wait_for_fragment_ack(command_id, (uint16_t)status, MESSAGE_CONTROL_ACK_FRAGMENT_COUNT)) {
            return true;
        }
    }
    ESP_LOGE(TAG, "Experiment %u status %u was not acknowledged", command_id, (unsigned)status);
    return false;
}

static bool send_image(uint8_t *image_data, size_t image_size, message_image_format_t image_format,
                       uint8_t jpeg_quality)
{
    const uint16_t fragment_count = (uint16_t)((image_size + MESSAGE_MAX_PAYLOAD_SIZE - 1) /
                                               MESSAGE_MAX_PAYLOAD_SIZE);
    const uint16_t image_id = ++g_message_id;

    if (image_size == 0 || image_size > MESSAGE_MAX_IMAGE_SIZE || fragment_count == 0) {
        ESP_LOGE(TAG, "Invalid image size %u", (unsigned)image_size);
        return false;
    }

    const int64_t image_prepared_us = esp_timer_get_time();
    int64_t transfer_start_us = 0;
    uint16_t data_retries = 0;
    uint16_t data_ack_timeouts = 0;
    ESP_LOGI(TAG, "Sending %s image %u (%u bytes) in %u fragments",
             image_format == MESSAGE_IMAGE_FORMAT_RAW ? "RAW" : "JPEG", image_id,
             (unsigned)image_size, fragment_count);
    for (uint16_t fragment_index = 0; fragment_index < fragment_count; ++fragment_index) {
        const size_t offset = fragment_index * MESSAGE_MAX_PAYLOAD_SIZE;
        const size_t remaining = image_size - offset;
        const size_t payload_length = remaining < MESSAGE_MAX_PAYLOAD_SIZE ? remaining : MESSAGE_MAX_PAYLOAD_SIZE;
        uint8_t packet[MESSAGE_MAX_PACKET_SIZE];
        size_t packet_length = 0;

        if (fragment_index == 0 || (fragment_index + 1) % 25 == 0 || fragment_index + 1 == fragment_count) {
            ESP_LOGI(TAG, "Sending image %u fragment %u/%u (%u bytes)", image_id, fragment_index + 1,
                     fragment_count, payload_length);
        }
        if (!message_encode_image_fragment(packet, sizeof(packet), image_id, fragment_index,
                                           fragment_count, image_data + offset, payload_length,
                                           &packet_length)) {
            ESP_LOGE(TAG, "Failed to encode image %u fragment %u/%u", image_id, fragment_index + 1,
                     fragment_count);
            return false;
        }

        bool acknowledged = false;
        for (uint8_t attempt = 0; attempt < MAX_RETRY_ATTEMPTS; ++attempt) {
            if (attempt > 0) {
                data_retries++;
            }
            const bool transmitted = send_packet(packet, packet_length);
            if (transfer_start_us == 0 && g_lora.radio.last_tx_started_us >= image_prepared_us) {
                transfer_start_us = g_lora.radio.last_tx_started_us;
            }
            if (transmitted) {
                if (wait_for_fragment_ack(image_id, fragment_index, fragment_count)) {
                    acknowledged = true;
                    break;
                }
                data_ack_timeouts++;
            }
            ESP_LOGW(TAG, "Retrying image %u fragment %u/%u (%u/%u)", image_id, fragment_index + 1,
                     fragment_count, attempt + 1, MAX_RETRY_ATTEMPTS);
        }
        if (!acknowledged) {
            ESP_LOGE(TAG, "Failed to deliver image %u fragment %u/%u", image_id, fragment_index + 1,
                     fragment_count);
            return false;
        }
    }

    message_image_metadata_t metadata = {
        .image_size = (uint32_t)image_size,
        .image_format = image_format,
        .jpeg_quality = jpeg_quality,
        .sender_elapsed_ms = (uint32_t)((esp_timer_get_time() - transfer_start_us) / 1000),
        .has_retry_metrics = true,
        .data_retries = data_retries,
        .data_ack_timeouts = data_ack_timeouts,
        .ack_timeout_ms = LORA_ACK_TIMEOUT_MS,
    };
    uint8_t metadata_packet[MESSAGE_MAX_PACKET_SIZE];
    size_t metadata_packet_length = 0;
    if (!message_encode_image_metadata(metadata_packet, sizeof(metadata_packet), image_id, &metadata,
                                       &metadata_packet_length)) {
        ESP_LOGE(TAG, "Failed to encode metadata for image %u", image_id);
        return false;
    }

    bool metadata_acknowledged = false;
    for (uint8_t attempt = 0; attempt < MAX_RETRY_ATTEMPTS; ++attempt) {
        if (send_packet(metadata_packet, metadata_packet_length) &&
            wait_for_fragment_ack(image_id, 0, 1)) {
            metadata_acknowledged = true;
            break;
        }
        ESP_LOGW(TAG, "Retrying metadata for image %u (%u/%u)", image_id, attempt + 1,
                 MAX_RETRY_ATTEMPTS);
    }
    if (!metadata_acknowledged) {
        ESP_LOGE(TAG, "Failed to deliver metadata for image %u", image_id);
        return false;
    }

    ESP_LOGI(TAG, "Sent image %u with metadata (sender elapsed %lu ms, data retries %u, "
             "ACK timeouts %u, nominal timeout contribution %llu ms)", image_id,
             (unsigned long)metadata.sender_elapsed_ms, data_retries, data_ack_timeouts,
             (unsigned long long)data_ack_timeouts * LORA_ACK_TIMEOUT_MS);
    return true;
}

static bool run_experiment(void) {
    bool success = true;
    if (!camera_capture_frame(g_capture_buffer)) {
        ESP_LOGE(TAG, "Failed to capture camera frame");
        g_messages_failed++;
        return false;
    }
    experiment_frame_resize(g_capture_buffer, g_frame_buffer);

    inference_result_t inference_result = {0};
    bool inference_success = inference_wrapper_run(g_frame_buffer, &inference_result);
    if (!inference_success) {
        ESP_LOGE(TAG, "ImageWoof inference failed; continuing image measurements");
        success = false;
    }
    const char *label = inference_success && inference_result.class_name != NULL ?
                        inference_result.class_name : "InferenceError";
    float accuracy = inference_success ? inference_result.accuracy : 0.0f;
    uint8_t result_packet[MESSAGE_MAX_PACKET_SIZE];
    size_t packet_length = 0;
    if (!message_encode_result(result_packet, sizeof(result_packet), ++g_message_id, label,
                               accuracy_to_per_mille(accuracy), &packet_length)) {
        ESP_LOGE(TAG, "Failed to encode result packet");
        g_messages_failed++;
        return false;
    }
    ESP_LOGI(TAG, "Sending inference result");
    if (send_packet(result_packet, packet_length)) {
        led_blink(1, 50);
    } else {
        ESP_LOGE(TAG, "LoRa transmit failed");
        success = false;
    }

    if (!send_image(g_frame_buffer, EXPERIMENT_FRAME_SIZE, MESSAGE_IMAGE_FORMAT_RAW, 0)) {
        ESP_LOGE(TAG, "Raw image transmission failed");
        success = false;
    }

    static const uint8_t jpeg_qualities[] = {100, 90, 80, 70, 60, 50, 40, 30, 20, 10, 8, 6, 4, 2};
    for (size_t i = 0; i < sizeof(jpeg_qualities) / sizeof(jpeg_qualities[0]); ++i) {
        uint8_t *jpeg_buffer = NULL;
        size_t jpeg_size = 0;
        if (!experiment_frame_encode_jpeg(g_frame_buffer, jpeg_qualities[i], &jpeg_buffer, &jpeg_size)) {
            ESP_LOGE(TAG, "JPEG encoding failed at quality %u", jpeg_qualities[i]);
            success = false;
            continue;
        }

        if (!send_image(jpeg_buffer, jpeg_size, MESSAGE_IMAGE_FORMAT_JPEG, jpeg_qualities[i])) {
            ESP_LOGE(TAG, "JPEG image transmission failed at quality %u", jpeg_qualities[i]);
            success = false;
        }
        experiment_frame_free_jpeg(jpeg_buffer);
    }
    return success;
}

static void edge_task(void* pvParameters) {
    (void)pvParameters;
    if (!camera_init() || !inference_wrapper_init()) {
        ESP_LOGE(TAG, "Failed to initialize experiment hardware");
        vTaskDelete(NULL);
        return;
    }
    g_frame_buffer = heap_caps_malloc(EXPERIMENT_FRAME_SIZE, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    g_capture_buffer = heap_caps_malloc(CAMERA_FRAME_SIZE, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    if (g_frame_buffer == NULL || g_capture_buffer == NULL) {
        ESP_LOGE(TAG, "Failed to allocate image frame buffers");
        heap_caps_free(g_frame_buffer);
        heap_caps_free(g_capture_buffer);
        g_frame_buffer = NULL;
        g_capture_buffer = NULL;
        vTaskDelete(NULL);
        return;
    }

    ESP_LOGI(TAG, "Ready; waiting for laptop START");
    while (1) {
        uint8_t packet[MESSAGE_MAX_PACKET_SIZE];
        if (lora_available(&g_lora)) {
            int length = lora_receive(&g_lora, packet, sizeof(packet));
            message_packet_t command;
            if (length > 0 && message_decode(packet, (size_t)length, &command) &&
                command.type == MESSAGE_TYPE_START) {
                if (g_has_command && command.message_id == g_command_id) {
                    send_experiment_status(g_command_id, g_experiment_status);
                    continue;
                }
                g_has_command = true;
                g_command_id = command.message_id;
                g_experiment_status = MESSAGE_EXPERIMENT_ACCEPTED;
                if (send_experiment_status(g_command_id, g_experiment_status)) {
                    g_experiment_status = run_experiment() ?
                        MESSAGE_EXPERIMENT_COMPLETE : MESSAGE_EXPERIMENT_FAILED;
                } else {
                    g_experiment_status = MESSAGE_EXPERIMENT_FAILED;
                }
                send_experiment_status(g_command_id, g_experiment_status);
                ESP_LOGI(TAG, "Experiment %u finished with status %u; waiting for START",
                         g_command_id, (unsigned)g_experiment_status);
            }
        }
        vTaskDelay(pdMS_TO_TICKS(10));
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
    ESP_LOGI(TAG, "Waiting for laptop-triggered experiments...");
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
