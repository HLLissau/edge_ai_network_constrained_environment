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
#include "freertos/queue.h"
#include "freertos/semphr.h"
#include "freertos/stream_buffer.h"
#include "freertos/task.h"
#include "esp_system.h"
#include "esp_chip_info.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "driver/gpio.h"
#include "tinyusb.h"
#include "tinyusb_cdc_acm.h"
#include "tinyusb_console.h"
#include "tinyusb_default_config.h"

// Include our modules
#include "config.h"
#include "camera.h"
#include "experiment_frame.h"
#include "lora_handler.h"
#include "message_protocol.h"
#include "inference_wrapper.h"
#include "upload_protocol.h"
#include "usb_infer_protocol.h"

// USB CDC port 0 carries the log, port 1 the laptop image upload (IMG1 -> UPL1/VAR1/END1).
#define USB_LOG_PORT TINYUSB_CDC_ACM_0
#define USB_PROTOCOL_PORT TINYUSB_CDC_ACM_1
#define USB_RX_STREAM_BYTES 16384
#define USB_TX_TIMEOUT_TICKS pdMS_TO_TICKS(1000)
#define USB_IDLE_POLL_TICKS pdMS_TO_TICKS(100)

_Static_assert(EXPERIMENT_FRAME_SIZE == USB_INFER_FRAME_BYTES, "uploads must be 224x224 RGB565 frames");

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
static bool g_camera_ok = false;
static bool g_has_command = false;
static uint16_t g_command_id = 0;
static message_experiment_status_t g_experiment_status = MESSAGE_EXPERIMENT_FAILED;
static volatile bool g_camera_experiment_running = false;
static bool g_model_ready = false;
static uint8_t *g_upload_frame = NULL;
static StreamBufferHandle_t g_usb_rx_stream = NULL;
static volatile uint32_t g_usb_rx_dropped_bytes = 0;
static QueueHandle_t g_upload_queue = NULL;
static SemaphoreHandle_t g_upload_done = NULL;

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

static uint32_t us_to_ms(int64_t us)
{
    return us <= 0 ? 0 : (uint32_t)(us / 1000);
}

// Sends one image and its metadata; encode_us is reported to the receiver with the timings.
static bool send_image(const uint8_t *image_data, size_t image_size, message_image_format_t image_format,
                       uint8_t jpeg_quality, uint32_t encode_us, uint16_t *image_id_out)
{
    const uint16_t fragment_count = (uint16_t)((image_size + MESSAGE_MAX_PAYLOAD_SIZE - 1) /
                                               MESSAGE_MAX_PAYLOAD_SIZE);
    const uint16_t image_id = ++g_message_id;
    if (image_id_out != NULL) {
        *image_id_out = image_id;
    }

    if (image_size == 0 || image_size > MESSAGE_MAX_IMAGE_SIZE || fragment_count == 0) {
        ESP_LOGE(TAG, "Invalid image size %u", (unsigned)image_size);
        return false;
    }

    const lora_rfm96w_t *radio = &g_lora.radio;
    const int64_t image_prepared_us = esp_timer_get_time();
    const int64_t airtime_start_us = radio->airtime_us_total;
    const int64_t tx_busy_start_us = radio->tx_busy_us_total;
    int64_t duty_wait_start_us = 0; // taken after the first transmission, see initial_wait_ms
    int64_t ack_wait_us = 0;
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
            if (transfer_start_us == 0 && radio->last_tx_started_us >= image_prepared_us) {
                transfer_start_us = radio->last_tx_started_us;
                duty_wait_start_us = radio->duty_wait_us_total;
            }
            if (transmitted) {
                const int64_t ack_wait_start_us = esp_timer_get_time();
                const bool ack_received = wait_for_fragment_ack(image_id, fragment_index, fragment_count);
                ack_wait_us += esp_timer_get_time() - ack_wait_start_us;
                if (ack_received) {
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
        .sender_elapsed_ms = us_to_ms(esp_timer_get_time() - transfer_start_us),
        .has_retry_metrics = true,
        .data_retries = data_retries,
        .data_ack_timeouts = data_ack_timeouts,
        .ack_timeout_ms = LORA_ACK_TIMEOUT_MS,
        .has_timing_metrics = true,
        .encode_us = encode_us,
        .initial_wait_ms = us_to_ms(transfer_start_us - image_prepared_us),
        .airtime_ms = us_to_ms(radio->airtime_us_total - airtime_start_us),
        .tx_busy_ms = us_to_ms(radio->tx_busy_us_total - tx_busy_start_us),
        .duty_wait_ms = us_to_ms(radio->duty_wait_us_total - duty_wait_start_us),
        .ack_wait_ms = us_to_ms(ack_wait_us),
    };
    uint8_t metadata_packet[MESSAGE_MAX_PACKET_SIZE];
    size_t metadata_packet_length = 0;
    if (!message_encode_image_metadata(metadata_packet, sizeof(metadata_packet), image_id, &metadata,
                                       &metadata_packet_length)) {
        ESP_LOGE(TAG, "Failed to encode metadata for image %u", image_id);
        return false;
    }

    // Let the receiver return to its RX loop after the final fragment ACK.
    vTaskDelay(3);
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
    ESP_LOGI(TAG, "Image %u timing: encode %lu us, initial wait %lu ms, airtime %lu ms, TX busy %lu ms, "
             "duty wait %lu ms, ACK wait %lu ms", image_id, (unsigned long)metadata.encode_us,
             (unsigned long)metadata.initial_wait_ms, (unsigned long)metadata.airtime_ms,
             (unsigned long)metadata.tx_busy_ms, (unsigned long)metadata.duty_wait_ms,
             (unsigned long)metadata.ack_wait_ms);
    return true;
}

// Sends one inference result with stop-and-wait ACK, timed like an image: the initial wait
// (including any duty-cycle wait) ends at the first transmission, duty_wait covers retries.
static bool send_result(const char *label, float confidence, upload_local_report_t *report)
{
    uint8_t packet[MESSAGE_MAX_PACKET_SIZE];
    size_t packet_length = 0;
    const uint16_t result_id = ++g_message_id;
    report->result_id = result_id;
    if (!message_encode_result(packet, sizeof(packet), result_id, label, accuracy_to_per_mille(confidence),
                               &packet_length)) {
        ESP_LOGE(TAG, "Failed to encode result packet");
        g_messages_failed++;
        return false;
    }

    const lora_rfm96w_t *radio = &g_lora.radio;
    const int64_t prepared_us = esp_timer_get_time();
    const int64_t airtime_start_us = radio->airtime_us_total;
    int64_t duty_wait_start_us = radio->duty_wait_us_total;
    int64_t transfer_start_us = 0;
    int64_t ack_wait_us = 0;
    bool acknowledged = false;
    for (uint8_t attempt = 0; attempt < MAX_RETRY_ATTEMPTS && !acknowledged; ++attempt) {
        if (attempt > 0) {
            report->retries++;
        }
        const bool transmitted = send_packet(packet, packet_length);
        if (transfer_start_us == 0 && radio->last_tx_started_us >= prepared_us) {
            transfer_start_us = radio->last_tx_started_us;
            duty_wait_start_us = radio->duty_wait_us_total;
        }
        if (transmitted) {
            const int64_t ack_wait_start_us = esp_timer_get_time();
            acknowledged = wait_for_fragment_ack(result_id, 0, 1);
            ack_wait_us += esp_timer_get_time() - ack_wait_start_us;
            if (!acknowledged) {
                report->ack_timeouts++;
                ESP_LOGW(TAG, "Retrying result %u (%u/%u)", result_id, attempt + 1, MAX_RETRY_ATTEMPTS);
            }
        }
    }

    report->initial_wait_us = transfer_start_us == 0 ? 0 : (uint32_t)(transfer_start_us - prepared_us);
    report->airtime_us = (uint32_t)(radio->airtime_us_total - airtime_start_us);
    report->duty_wait_us = (uint32_t)(radio->duty_wait_us_total - duty_wait_start_us);
    report->ack_wait_us = (uint32_t)ack_wait_us;
    if (!acknowledged) {
        ESP_LOGE(TAG, "Result %u was not acknowledged", result_id);
        return false;
    }
    ESP_LOGI(TAG, "Result %u delivered: initial wait %lu us, airtime %lu us, ACK wait %lu us, retries %u",
             result_id, (unsigned long)report->initial_wait_us, (unsigned long)report->airtime_us,
             (unsigned long)report->ack_wait_us, report->retries);
    led_blink(1, 50);
    return true;
}

static bool send_result_batch(const message_result_batch_entry_t *entries, uint8_t entry_count)
{
    uint8_t packet[MESSAGE_MAX_PACKET_SIZE];
    size_t packet_length = 0;
    const uint16_t batch_id = ++g_message_id;
    if (!message_encode_result_batch(packet, sizeof(packet), batch_id, entries, entry_count,
                                     &packet_length)) {
        ESP_LOGE(TAG, "Failed to encode inference result batch (%u records)", entry_count);
        g_messages_failed++;
        return false;
    }

    for (uint8_t attempt = 0; attempt < MAX_RETRY_ATTEMPTS; ++attempt) {
        if (send_packet(packet, packet_length) && wait_for_fragment_ack(batch_id, 0, 1)) {
            ESP_LOGI(TAG, "Inference result batch %u delivered (%u records, %u bytes)",
                     batch_id, entry_count, (unsigned)packet_length);
            led_blink(1, 50);
            return true;
        }
        ESP_LOGW(TAG, "Retrying inference result batch %u (%u/%u)", batch_id, attempt + 1,
                 MAX_RETRY_ATTEMPTS);
    }
    ESP_LOGE(TAG, "Inference result batch %u was not acknowledged", batch_id);
    g_messages_failed++;
    return false;
}

static bool flush_result_batch(message_result_batch_entry_t *entries, uint8_t *entry_count)
{
    if (entry_count == NULL || *entry_count == 0) {
        return true;
    }
    const uint8_t count = *entry_count;
    *entry_count = 0;
    return send_result_batch(entries, count);
}

static bool append_result_batch_entry(message_result_batch_entry_t *entries, uint8_t *entry_count,
                                      const message_result_batch_entry_t *entry)
{
    if (entries == NULL || entry_count == NULL || entry == NULL ||
        *entry_count >= MESSAGE_MAX_RESULT_BATCH_COUNT) {
        ESP_LOGE(TAG, "Inference result batch storage is full or unavailable");
        return false;
    }
    entries[(*entry_count)++] = *entry;
    if (*entry_count == MESSAGE_MAX_RESULT_BATCH_COUNT) {
        ESP_LOGI(TAG, "Inference result batch reached %u records; transmitting full batch",
                 MESSAGE_MAX_RESULT_BATCH_COUNT);
        return flush_result_batch(entries, entry_count);
    }
    return true;
}

// Quality 0 is the RAW frame. LORA_EXP_ONLY_QUALITY (CMake cache variable) builds a firmware
// that sends only that variant, e.g. to repeat a single failed sweep entry.
#ifdef LORA_EXP_ONLY_QUALITY
static const uint8_t k_sweep_qualities[] = {LORA_EXP_ONLY_QUALITY};
#else
static const uint8_t k_sweep_qualities[] = {0, 100, 90, 80, 70, 60, 50, 40, 30, 20, 10, 8, 6, 4, 2};
#endif
#define SWEEP_VARIANT_COUNT (sizeof(k_sweep_qualities) / sizeof(k_sweep_qualities[0]))

typedef void (*variant_done_cb_t)(const upload_variant_report_t *report, void *context);

// Sends every sweep variant (RAW and JPEG qualities); returns how many were delivered.
static uint8_t send_image_sweep(uint8_t *frame, variant_done_cb_t on_variant, void *context)
{
    uint8_t delivered = 0;
    for (size_t i = 0; i < SWEEP_VARIANT_COUNT; ++i) {
        const uint8_t quality = k_sweep_qualities[i];
        const bool is_raw = quality == 0;
        upload_variant_report_t report = {
            .format = is_raw ? MESSAGE_IMAGE_FORMAT_RAW : MESSAGE_IMAGE_FORMAT_JPEG,
            .jpeg_quality = quality,
            .status = UPLOAD_VARIANT_DELIVERED,
        };
        const int64_t variant_start_us = esp_timer_get_time();
        uint8_t *image = frame;
        size_t image_size = EXPERIMENT_FRAME_SIZE;
        uint8_t *jpeg_buffer = NULL;
        if (!is_raw) {
            const bool encoded = experiment_frame_encode_jpeg(frame, quality, &jpeg_buffer, &image_size);
            report.encode_us = (uint32_t)(esp_timer_get_time() - variant_start_us);
            if (!encoded) {
                ESP_LOGE(TAG, "JPEG encoding failed at quality %u", quality);
                report.status = UPLOAD_VARIANT_ENCODE_FAILED;
                image_size = 0;
            }
            image = jpeg_buffer;
        }
        if (report.status == UPLOAD_VARIANT_DELIVERED) {
            report.image_size = (uint32_t)image_size;
            if (send_image(image, image_size, report.format, quality, report.encode_us, &report.image_id)) {
                delivered++;
            } else {
                ESP_LOGE(TAG, "%s image transmission failed (quality %u)", is_raw ? "RAW" : "JPEG", quality);
                report.status = UPLOAD_VARIANT_LORA_FAILED;
            }
        }
        experiment_frame_free_jpeg(jpeg_buffer);
        report.edge_total_ms = us_to_ms(esp_timer_get_time() - variant_start_us);
        if (on_variant != NULL) {
            on_variant(&report, context);
        }
    }
    return delivered;
}

static bool run_experiment(void) {
    bool success = true;
    _Static_assert(CONFIG_LORA_CAMERA_RESULT_BATCH_CAPTURE_COUNT >= 1 &&
                   CONFIG_LORA_CAMERA_RESULT_BATCH_CAPTURE_COUNT <= MESSAGE_MAX_RESULT_BATCH_COUNT,
                   "camera inference capture count must fit one bounded result batch");
    message_result_batch_entry_t result_batch[MESSAGE_MAX_RESULT_BATCH_COUNT];
    uint8_t result_batch_count = 0;
    bool captured_any_frame = false;
    for (uint8_t capture_index = 0;
         capture_index < CONFIG_LORA_CAMERA_RESULT_BATCH_CAPTURE_COUNT; ++capture_index) {
        if (!camera_capture_frame(g_capture_buffer)) {
            if (!captured_any_frame) {
                ESP_LOGE(TAG, "Failed to capture camera frame");
                g_messages_failed++;
                return false;
            }
            ESP_LOGE(TAG, "Camera capture failed at inference %u/%u", capture_index + 1,
                     CONFIG_LORA_CAMERA_RESULT_BATCH_CAPTURE_COUNT);
            success = false;
            break;
        }
        experiment_frame_resize(g_capture_buffer, g_frame_buffer);
        captured_any_frame = true;

        inference_result_t inference_result = {0};
        if (!inference_wrapper_run(g_frame_buffer, &inference_result)) {
            ESP_LOGE(TAG, "ImageWoof inference failed at capture %u; continuing", capture_index + 1);
            success = false;
            continue;
        }
        message_result_batch_entry_t entry = {
            .image_id = ++g_message_id,
            .class_index = inference_result.class_index,
            .confidence_per_mille = accuracy_to_per_mille(inference_result.accuracy),
        };
        if (!append_result_batch_entry(result_batch, &result_batch_count, &entry)) {
            ESP_LOGE(TAG, "Failed to queue/transmit camera inference result");
            success = false;
        }
    }
    // Send the final short batch now; failures are reported in the experiment status.
    if (!flush_result_batch(result_batch, &result_batch_count)) {
        ESP_LOGE(TAG, "Final camera inference result batch was not delivered");
        success = false;
    }

    if (send_image_sweep(g_frame_buffer, NULL, NULL) != SWEEP_VARIANT_COUNT) {
        success = false;
    }
    return success;
}

// ============================================================================
// USB IMAGE UPLOAD (laptop -> edge, CDC port 1)
// ============================================================================

static bool usb_write_all(const uint8_t *data, size_t length)
{
    const TickType_t start = xTaskGetTickCount();
    size_t sent = 0;
    while (sent < length) {
        sent += tinyusb_cdcacm_write_queue(USB_PROTOCOL_PORT, data + sent, length - sent);
        if (sent < length) {
            tinyusb_cdcacm_write_flush(USB_PROTOCOL_PORT, pdMS_TO_TICKS(10));
            if (xTaskGetTickCount() - start > USB_TX_TIMEOUT_TICKS) {
                return false;
            }
        }
    }
    return tinyusb_cdcacm_write_flush(USB_PROTOCOL_PORT, USB_TX_TIMEOUT_TICKS) == ESP_OK;
}

// Runs in the TinyUSB task: only moves bytes into the stream buffer.
static void usb_protocol_rx_callback(int itf, cdcacm_event_t *event)
{
    (void)event;
    uint8_t chunk[512];
    size_t received = 0;
    while (tinyusb_cdcacm_read(itf, chunk, sizeof(chunk), &received) == ESP_OK && received > 0) {
        const size_t queued = xStreamBufferSend(g_usb_rx_stream, chunk, received, 0);
        g_usb_rx_dropped_bytes += (uint32_t)(received - queued);
    }
}

static void report_upload_variant(const upload_variant_report_t *report, void *context)
{
    const uint32_t seq = *(const uint32_t *)context;
    uint8_t record[UPLOAD_VARIANT_SIZE];
    upload_encode_variant(record, seq, report);
    if (!usb_write_all(record, sizeof(record))) {
        ESP_LOGW(TAG, "Upload %lu: variant report for image %u not delivered over USB",
                 (unsigned long)seq, report->image_id);
    }
}

// Local path: on-device inference on the uploaded frame, then the result packet over LoRa.
// Times stages 1-2 (capture and resize) on a live camera frame. The result is discarded: the local
// path and the sweep use the uploaded frame, so every run sees the same dataset image.
static void measure_capture_and_resize(upload_local_report_t *report)
{
    report->capture_us = UPLOAD_NOT_MEASURED;
    report->resize_us = UPLOAD_NOT_MEASURED;
    if (!g_camera_ok) {
        return;
    }
    // The driver keeps one frame buffer, which may hold a frame captured long ago; drop it so the
    // timed capture waits for a fresh frame as a triggered capture would.
    if (!camera_capture_frame(g_capture_buffer)) {
        ESP_LOGW(TAG, "Camera capture failed; capture and resize not measured");
        return;
    }
    const int64_t capture_start_us = esp_timer_get_time();
    if (!camera_capture_frame(g_capture_buffer)) {
        ESP_LOGW(TAG, "Camera capture failed; capture and resize not measured");
        return;
    }
    const int64_t resize_start_us = esp_timer_get_time();
    experiment_frame_resize(g_capture_buffer, g_frame_buffer);
    const int64_t resize_end_us = esp_timer_get_time();
    report->capture_us = (uint32_t)(resize_start_us - capture_start_us);
    report->resize_us = (uint32_t)(resize_end_us - resize_start_us);
    ESP_LOGI(TAG, "Capture %lu us, resize %lu us", (unsigned long)report->capture_us,
             (unsigned long)report->resize_us);
}

static void run_upload_local_path(uint32_t seq)
{
    upload_local_report_t report = {.status = UPLOAD_LOCAL_DELIVERED};
    measure_capture_and_resize(&report);
    const int64_t start_us = esp_timer_get_time();
    inference_result_t result = {0};
    if (!g_model_ready || !inference_wrapper_run(g_upload_frame, &result)) {
        ESP_LOGE(TAG, "Upload %lu: on-device inference failed", (unsigned long)seq);
        report.status = UPLOAD_LOCAL_INFERENCE_FAILED;
    } else if (!send_result(result.class_name, result.accuracy, &report)) {
        report.status = UPLOAD_LOCAL_LORA_FAILED;
    }
    report.class_index = result.class_index;
    report.confidence_per_mille = accuracy_to_per_mille(result.accuracy);
    report.preprocess_us = result.preprocess_us;
    report.invoke_us = result.invoke_us;
    report.total_us = (uint32_t)(esp_timer_get_time() - start_us);
    uint8_t record[UPLOAD_LOCAL_SIZE];
    upload_encode_local(record, seq, &report);
    if (!usb_write_all(record, sizeof(record))) {
        ESP_LOGW(TAG, "Upload %lu: LOC1 not delivered over USB", (unsigned long)seq);
    }
}

static void run_upload_sweep(uint32_t seq)
{
    run_upload_local_path(seq);
    ESP_LOGI(TAG, "Upload %lu: sending %u image variants over LoRa", (unsigned long)seq,
             (unsigned)SWEEP_VARIANT_COUNT);
    const int64_t start_us = esp_timer_get_time();
    const uint8_t delivered = send_image_sweep(g_upload_frame, report_upload_variant, &seq);
    uint8_t record[UPLOAD_END_SIZE];
    upload_encode_end(record, seq, delivered == SWEEP_VARIANT_COUNT ? UPLOAD_STATUS_OK : UPLOAD_STATUS_FAILED,
                      delivered, us_to_ms(esp_timer_get_time() - start_us));
    if (!usb_write_all(record, sizeof(record))) {
        ESP_LOGW(TAG, "Upload %lu: END1 not delivered over USB", (unsigned long)seq);
    }
    ESP_LOGI(TAG, "Upload %lu finished: %u/%u variants delivered", (unsigned long)seq, delivered,
             (unsigned)SWEEP_VARIANT_COUNT);
}

// Parses IMG1 uploads into g_upload_frame and hands each frame to edge_task, which owns the radio.
static void usb_upload_task(void *arg)
{
    (void)arg;
    usb_infer_parser_t parser;
    uint8_t chunk[512];
    uint32_t logged_dropped_bytes = 0;
    TickType_t last_rx = xTaskGetTickCount();

    usb_infer_parser_init(&parser, g_upload_frame);
    for (;;) {
        const size_t received = xStreamBufferReceive(g_usb_rx_stream, chunk, sizeof(chunk),
                                                     USB_IDLE_POLL_TICKS);
        const uint32_t dropped_bytes = g_usb_rx_dropped_bytes;
        if (dropped_bytes != logged_dropped_bytes) {
            ESP_LOGW(TAG, "USB RX overflow: %lu bytes dropped so far", (unsigned long)dropped_bytes);
            logged_dropped_bytes = dropped_bytes;
        }
        if (received == 0) {
            if (usb_infer_parser_idle(&parser, pdTICKS_TO_MS(xTaskGetTickCount() - last_rx))) {
                ESP_LOGW(TAG, "Abandoned an incomplete upload after %d ms without data",
                         USB_INFER_IDLE_TIMEOUT_MS);
            }
            continue;
        }

        last_rx = xTaskGetTickCount();
        for (size_t offset = 0; offset < received;) {
            usb_infer_event_t event;
            offset += usb_infer_parser_feed(&parser, chunk + offset, received - offset, &event);
            if (event.type == USB_INFER_EVENT_NONE || event.type == USB_INFER_EVENT_INFO) {
                continue;
            }
            uint8_t reply[UPLOAD_ACCEPT_SIZE];
            upload_status_t status = event.type == USB_INFER_EVENT_REJECTED ?
                                     (upload_status_t)event.status : UPLOAD_STATUS_OK;
            if (status == UPLOAD_STATUS_OK && g_camera_experiment_running) {
                status = UPLOAD_STATUS_BUSY;
            }
            upload_encode_accept(reply, event.seq, status, (uint8_t)SWEEP_VARIANT_COUNT);
            if (!usb_write_all(reply, sizeof(reply))) {
                ESP_LOGW(TAG, "Upload %lu: UPL1 not delivered over USB", (unsigned long)event.seq);
            }
            if (status != UPLOAD_STATUS_OK) {
                ESP_LOGW(TAG, "Upload %lu rejected with status %d", (unsigned long)event.seq, (int)status);
                continue;
            }
            // The frame buffer stays untouched until edge_task finishes the sweep; bytes the
            // laptop sends meanwhile wait in (or overflow) the stream buffer.
            xQueueSend(g_upload_queue, &event.seq, portMAX_DELAY);
            xSemaphoreTake(g_upload_done, portMAX_DELAY);
            last_rx = xTaskGetTickCount();
        }
    }
}

static bool usb_upload_init(void)
{
    const tinyusb_config_t tusb_cfg = TINYUSB_DEFAULT_CONFIG();
    const tinyusb_config_cdcacm_t log_cfg = {.cdc_port = USB_LOG_PORT};
    if (tinyusb_driver_install(&tusb_cfg) != ESP_OK || tinyusb_cdcacm_init(&log_cfg) != ESP_OK ||
        tinyusb_console_init(USB_LOG_PORT) != ESP_OK) {
        return false;
    }

    g_upload_frame = heap_caps_malloc(EXPERIMENT_FRAME_SIZE, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    g_usb_rx_stream = xStreamBufferCreate(USB_RX_STREAM_BYTES, 1);
    g_upload_queue = xQueueCreate(1, sizeof(uint32_t));
    g_upload_done = xSemaphoreCreateBinary();
    if (g_upload_frame == NULL || g_usb_rx_stream == NULL || g_upload_queue == NULL || g_upload_done == NULL) {
        ESP_LOGE(TAG, "Out of memory for the USB upload buffers");
        return false;
    }

    const tinyusb_config_cdcacm_t protocol_cfg = {
        .cdc_port = USB_PROTOCOL_PORT,
        .callback_rx = &usb_protocol_rx_callback,
    };
    if (tinyusb_cdcacm_init(&protocol_cfg) != ESP_OK) {
        return false;
    }
    // Below the TinyUSB task (priority 5) so USB keeps being serviced while parsing.
    return xTaskCreatePinnedToCore(usb_upload_task, "usb_upload", 6144, NULL, 4, NULL, 0) == pdPASS;
}

static void edge_task(void* pvParameters) {
    (void)pvParameters;
    // Uploaded frames need neither the camera nor the model, so keep serving them if either fails.
    const bool camera_ok = camera_init();
    g_model_ready = inference_wrapper_init();
    if (!g_model_ready) {
        ESP_LOGE(TAG, "ImageWoof model unavailable; uploads report the local path as failed");
    }
    bool camera_ready = camera_ok && g_model_ready;
    g_frame_buffer = heap_caps_malloc(EXPERIMENT_FRAME_SIZE, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    g_capture_buffer = heap_caps_malloc(CAMERA_FRAME_SIZE, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    if (g_frame_buffer == NULL || g_capture_buffer == NULL) {
        ESP_LOGE(TAG, "Failed to allocate image frame buffers");
        camera_ready = false;
    }
    g_camera_ok = camera_ok && g_frame_buffer != NULL && g_capture_buffer != NULL;
    if (!camera_ready) {
        ESP_LOGE(TAG, "Camera experiment unavailable; START will report FAILED");
    }

    ESP_LOGI(TAG, "Ready; waiting for laptop START or a USB image upload");
#ifdef LORA_EXP_ONLY_QUALITY
    ESP_LOGW(TAG, "Single-variant build: sweeps send only quality %u (0 = RAW)", (unsigned)LORA_EXP_ONLY_QUALITY);
#endif
    while (1) {
        uint32_t upload_seq = 0;
        if (g_upload_queue != NULL && xQueueReceive(g_upload_queue, &upload_seq, 0) == pdTRUE) {
            run_upload_sweep(upload_seq);
            xSemaphoreGive(g_upload_done);
        }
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
                    g_camera_experiment_running = true;
                    g_experiment_status = camera_ready && run_experiment() ?
                        MESSAGE_EXPERIMENT_COMPLETE : MESSAGE_EXPERIMENT_FAILED;
                    g_camera_experiment_running = false;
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

    // TinyUSB owns the native USB port: CDC 0 = log (from here on), CDC 1 = image upload.
    if (!usb_upload_init()) {
        ESP_LOGE(TAG, "USB image upload unavailable; only the camera START path works");
    }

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
