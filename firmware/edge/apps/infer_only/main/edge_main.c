/**
 * Edge Device Firmware Main Application
 * ESP-IDF Version
 * 
 * DTU Masters Thesis Project: Embedded AI Edge Device with LoRa Communication
 * 
 * This firmware runs on the ESP32S3 Sense edge device.
 * It waits for UART-delivered images, performs AI inference, and transmits
 * binary result packets via LoRa (RFM96W 433MHz) to the receiver.
 * 
 * PoC Mode: Receives images over UART and generates test messages.
 * 
 * Message Types:
 * - result: inference label and confidence
 * - image upload: raw RGB565 frame received over UART
 */

#include <stdbool.h>
#include <stdint.h>
#include <inttypes.h>
#include <string.h>
#include <stdio.h>
#include <stdlib.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/semphr.h"
#include "esp_system.h"
#include "esp_chip_info.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "driver/gpio.h"
#include "tinyusb.h"
#include "tinyusb_default_config.h"
#include "tinyusb_cdc_acm.h"
#include "tinyusb_console.h"

// Include our modules
#include "config.h"
#include "camera.h"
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
static SemaphoreHandle_t g_lora_mutex = NULL;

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
    .duty_cycle_percent = LORA_DUTY_CYCLE_PERCENT,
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
    if (g_lora_mutex != NULL) {
        xSemaphoreTake(g_lora_mutex, portMAX_DELAY);
    }

    uint32_t duty_cycle_wait_ms = lora_duty_cycle_wait_ms(&g_lora);
    if (duty_cycle_wait_ms > 0) {
        ESP_LOGD(TAG, "Duty cycle: waiting %" PRIu32 " ms before TX", duty_cycle_wait_ms);
        vTaskDelay(pdMS_TO_TICKS(duty_cycle_wait_ms));
    }

    if (lora_transmit(&g_lora, packet, packet_length) != (int)packet_length) {
        g_messages_failed++;
        if (g_lora_mutex != NULL) {
            xSemaphoreGive(g_lora_mutex);
        }
        return false;
    }

    g_messages_sent++;
    g_last_activity_time = (uint32_t)(esp_timer_get_time() / 1000);
    if (g_lora_mutex != NULL) {
        xSemaphoreGive(g_lora_mutex);
    }
    return true;
}

static bool process_inference_frame(const uint8_t *frame_buffer)
{
    inference_result_t inference_result = {0};
    bool inference_success = inference_wrapper_run(frame_buffer, &inference_result);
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
    if (!send_packet(result_packet, packet_length)) {
        ESP_LOGE(TAG, "LoRa transmit failed");
        return false;
    }

    led_blink(1, 50);

    return true;
}

// ============================================================================
// USB CDC: two ports over the single USB-C cable
//   CDC0 -> console/log output, used by `idf.py monitor`
//   CDC1 -> raw RGB565 image upload channel for upload_image_uart.py
// ============================================================================

#define MONITOR_CDC_PORT TINYUSB_CDC_ACM_0
#define IMAGE_UPLOAD_CDC_PORT TINYUSB_CDC_ACM_1

static uint8_t *s_upload_buffer = NULL;
static volatile size_t s_upload_received = 0;
static SemaphoreHandle_t s_upload_frame_ready = NULL;

static void image_upload_rx_callback(int itf, cdcacm_event_t *event)
{
    (void)event;
    if (s_upload_buffer == NULL || s_upload_received >= CAMERA_FRAME_SIZE) {
        return;
    }

    uint8_t chunk[512];
    size_t rx_size = 0;
    while (tinyusb_cdcacm_read(itf, chunk, sizeof(chunk), &rx_size) == ESP_OK && rx_size > 0) {
        size_t remaining = CAMERA_FRAME_SIZE - s_upload_received;
        size_t to_copy = rx_size < remaining ? rx_size : remaining;
        if (to_copy > 0) {
            memcpy(s_upload_buffer + s_upload_received, chunk, to_copy);
            s_upload_received += to_copy;
        }
        if (s_upload_received >= CAMERA_FRAME_SIZE) {
            xSemaphoreGive(s_upload_frame_ready);
            break;
        }
    }
}

static void image_upload_task(void *pvParameters)
{
    (void)pvParameters;

    while (1) {
        xSemaphoreTake(s_upload_frame_ready, portMAX_DELAY);
        ESP_LOGI(TAG, "Uploaded image received (%u bytes), starting inference", (unsigned)CAMERA_FRAME_SIZE);
        led_blink(1, 30);
        if (!process_inference_frame(s_upload_buffer)) {
            ESP_LOGE(TAG, "Inference failed for uploaded image");
        }
        s_upload_received = 0;
        ESP_LOGI(TAG, "Ready for next uploaded image");
    }
}

static void start_usb(void)
{
    s_upload_buffer = heap_caps_malloc(CAMERA_FRAME_SIZE, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    if (s_upload_buffer == NULL) {
        ESP_LOGE(TAG, "Failed to allocate image upload buffer");
        while (1) {
            led_blink(4, 100);
            vTaskDelay(pdMS_TO_TICKS(1000));
        }
    }

    s_upload_frame_ready = xSemaphoreCreateBinary();
    if (s_upload_frame_ready == NULL) {
        ESP_LOGE(TAG, "Failed to create upload semaphore");
        while (1) {
            led_blink(4, 100);
            vTaskDelay(pdMS_TO_TICKS(1000));
        }
    }

    tinyusb_config_t tusb_cfg = TINYUSB_DEFAULT_CONFIG();
    ESP_ERROR_CHECK(tinyusb_driver_install(&tusb_cfg));

    const tinyusb_config_cdcacm_t monitor_cfg = {
        .cdc_port = MONITOR_CDC_PORT,
        .callback_rx = NULL,
        .callback_rx_wanted_char = NULL,
        .callback_line_state_changed = NULL,
        .callback_line_coding_changed = NULL,
    };
    ESP_ERROR_CHECK(tinyusb_cdcacm_init(&monitor_cfg));
    ESP_ERROR_CHECK(tinyusb_console_init(MONITOR_CDC_PORT));

    const tinyusb_config_cdcacm_t upload_cfg = {
        .cdc_port = IMAGE_UPLOAD_CDC_PORT,
        .callback_rx = &image_upload_rx_callback,
        .callback_rx_wanted_char = NULL,
        .callback_line_state_changed = NULL,
        .callback_line_coding_changed = NULL,
    };
    ESP_ERROR_CHECK(tinyusb_cdcacm_init(&upload_cfg));

    xTaskCreatePinnedToCore(image_upload_task, "img_upload_task", 8192, NULL, 5, NULL, 0);

    ESP_LOGI(TAG, "USB CDC ready: port 0 = idf.py monitor/log, port 1 = raw image upload");
}

static bool wait_for_fragment_ack(uint16_t image_id, uint16_t fragment_index, uint16_t fragment_count)
{
    uint8_t received_packet[MESSAGE_MAX_PACKET_SIZE];
    TickType_t deadline = xTaskGetTickCount() + pdMS_TO_TICKS(1000);

    while (xTaskGetTickCount() < deadline) {
        if (lora_available(&g_lora)) {
            int received_length = lora_receive(&g_lora, received_packet, sizeof(received_packet));
            message_packet_t message;
            if (received_length > 0 && message_decode(received_packet, (size_t)received_length, &message) &&
                message.type == MESSAGE_TYPE_ACK && message.message_id == image_id &&
                message.fragment_index == fragment_index && message.fragment_count == fragment_count) {
                return true;
            }
        }
        vTaskDelay(2);
    }

    return false;
}

static bool __attribute__((unused)) send_raw_image(const uint8_t *image_data, size_t image_size)
{
    const uint16_t fragment_count = (uint16_t)((image_size + MESSAGE_MAX_PAYLOAD_SIZE - 1) /
                                               MESSAGE_MAX_PAYLOAD_SIZE);
    const uint16_t image_id = ++g_message_id;

    ESP_LOGI(TAG, "Sending raw image %u in %u fragments", image_id, fragment_count);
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
        if (!message_encode_raw_image_fragment(packet, sizeof(packet), image_id, fragment_index,
                                               fragment_count, image_data + offset, payload_length,
                                               &packet_length)) {
            ESP_LOGE(TAG, "Failed to encode image %u fragment %u/%u", image_id, fragment_index + 1,
                     fragment_count);
            return false;
        }

        bool acknowledged = false;
        for (uint8_t attempt = 0; attempt < MAX_RETRY_ATTEMPTS; ++attempt) {
            if (send_packet(packet, packet_length) &&
                wait_for_fragment_ack(image_id, fragment_index, fragment_count)) {
                acknowledged = true;
                break;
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

    ESP_LOGI(TAG, "Sent raw image %u in %u fragments", image_id, fragment_count);
    return true;
}

/**
 * @brief Main edge device task.
 * 
 * Generates test messages (PoC) or senses data (production)
 * and transmits them via LoRa.
 * 
 * @param pvParameters Task parameters (unused)
 */
static void __attribute__((unused)) edge_task(void* pvParameters) {
    (void)pvParameters;

    ESP_LOGI(TAG, "Edge device task started");
    while (1) {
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

    if (!inference_wrapper_init()) {
        ESP_LOGE(TAG, "Failed to initialize inference wrapper");
        while (1) {
            led_blink(4, 100);
            vTaskDelay(pdMS_TO_TICKS(1000));
        }
    }

    g_lora_mutex = xSemaphoreCreateMutex();
    if (g_lora_mutex == NULL) {
        ESP_LOGE(TAG, "Failed to create LoRa mutex");
        while (1) {
            led_blink(4, 100);
            vTaskDelay(pdMS_TO_TICKS(1000));
        }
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
    ESP_LOGI(TAG, "Waiting for USB image uploads...");
    ESP_LOGI(TAG, "");

    start_usb();
    
    // Signal ready with LED
    led_blink(3, 100);
    
    // ================================================================
    // CREATE TASKS
    // ================================================================
    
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
