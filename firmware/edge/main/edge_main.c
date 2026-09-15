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
#include "esp_console.h"
#include "driver/gpio.h"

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

static bool receive_binary_payload(uint8_t *buffer, size_t expected_size)
{
    size_t received = 0;

    ESP_LOGI(TAG, "Ready to receive %u bytes on stdin", (unsigned)expected_size);
    while (received < expected_size) {
        size_t chunk = fread(buffer + received, 1, expected_size - received, stdin);
        if (chunk == 0) {
            if (feof(stdin)) {
                break;
            }
            if (ferror(stdin)) {
                ESP_LOGE(TAG, "Error while reading uploaded image data");
                return false;
            }
        }
        received += chunk;
    }

    if (received != expected_size) {
        ESP_LOGE(TAG, "Incomplete upload: received %u/%u bytes", (unsigned)received, (unsigned)expected_size);
        return false;
    }

    return true;
}

static int upload_image_cli_handler(int argc, char *argv[])
{
    size_t expected_size = CAMERA_FRAME_SIZE;

    if (argc == 2) {
        char *end_ptr = NULL;
        unsigned long parsed_size = strtoul(argv[1], &end_ptr, 10);
        if (end_ptr == argv[1] || *end_ptr != '\0' || parsed_size == 0) {
            ESP_LOGE(TAG, "Invalid upload size: %s", argv[1]);
            return 0;
        }
        expected_size = (size_t)parsed_size;
    } else if (argc != 1) {
        ESP_LOGE(TAG, "Usage: upload_image [byte_count]");
        return 0;
    }

    if (expected_size != CAMERA_FRAME_SIZE) {
        ESP_LOGW(TAG, "This pipeline expects a raw %u-byte RGB565 frame. The configured frame size is %u bytes.",
             (unsigned)expected_size, (unsigned)CAMERA_FRAME_SIZE);
    }

    uint8_t *upload_buffer = heap_caps_malloc(expected_size, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    if (upload_buffer == NULL) {
        ESP_LOGE(TAG, "Failed to allocate upload buffer");
        return 0;
    }

    ESP_LOGI(TAG, "Send the image bytes now. The buffer should contain raw RGB565 data.");
    bool received = receive_binary_payload(upload_buffer, expected_size);
    if (!received) {
        heap_caps_free(upload_buffer);
        return 0;
    }

    if (expected_size != CAMERA_FRAME_SIZE) {
        ESP_LOGE(TAG, "Uploaded image size must match the configured frame size (%u bytes)",
                 (unsigned)CAMERA_FRAME_SIZE);
        heap_caps_free(upload_buffer);
        return 0;
    }

    ESP_LOGI(TAG, "Uploaded image received, starting inference");
    if (!process_inference_frame(upload_buffer)) {
        ESP_LOGE(TAG, "Inference failed for uploaded image");
    }
    heap_caps_free(upload_buffer);
    return 0;
}

static void register_console_commands(void)
{
    esp_console_register_help_command();

    esp_console_cmd_t upload_command = {
        .command = "upload_image",
        .help = "upload_image [byte_count]",
        .hint = "defaults to the configured frame size",
        .func = upload_image_cli_handler,
    };

    ESP_ERROR_CHECK(esp_console_cmd_register(&upload_command));
}

static void start_console(void)
{
    static bool console_started = false;
    if (console_started) {
        return;
    }

    esp_console_repl_t *repl = NULL;
    esp_console_repl_config_t repl_config = ESP_CONSOLE_REPL_CONFIG_DEFAULT();

#if defined(CONFIG_ESP_CONSOLE_UART_DEFAULT) || defined(CONFIG_ESP_CONSOLE_UART_CUSTOM)
    esp_console_dev_uart_config_t hw_config = ESP_CONSOLE_DEV_UART_CONFIG_DEFAULT();
    ESP_ERROR_CHECK(esp_console_new_repl_uart(&hw_config, &repl_config, &repl));
#elif defined(CONFIG_ESP_CONSOLE_USB_CDC)
    esp_console_dev_usb_cdc_config_t hw_config = ESP_CONSOLE_DEV_CDC_CONFIG_DEFAULT();
    ESP_ERROR_CHECK(esp_console_new_repl_usb_cdc(&hw_config, &repl_config, &repl));
#elif defined(CONFIG_ESP_CONSOLE_USB_SERIAL_JTAG)
    esp_console_dev_usb_serial_jtag_config_t hw_config = ESP_CONSOLE_DEV_USB_SERIAL_JTAG_CONFIG_DEFAULT();
    ESP_ERROR_CHECK(esp_console_new_repl_usb_serial_jtag(&hw_config, &repl_config, &repl));
#else
#error Unsupported console type
#endif

    register_console_commands();
    ESP_ERROR_CHECK(esp_console_start_repl(repl));
    console_started = true;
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

static bool send_raw_image(const uint8_t *image_data, size_t image_size)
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
static void edge_task(void* pvParameters) {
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
    ESP_LOGI(TAG, "Waiting for UART image uploads...");
    ESP_LOGI(TAG, "");

    start_console();
    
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
