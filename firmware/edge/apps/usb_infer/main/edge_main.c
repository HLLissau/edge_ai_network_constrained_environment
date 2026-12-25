/*
 * USB inference app: receives RGB565 frames over USB CDC port 1, runs the embedded int8
 * model and returns the result on the same port. CDC port 0 carries the log.
 * See usb_infer_protocol.h for the wire format.
 */

#include <inttypes.h>
#include <stdbool.h>
#include <stdint.h>

#include "esp_heap_caps.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/stream_buffer.h"
#include "freertos/task.h"
#include "sdkconfig.h"
#include "tinyusb.h"
#include "tinyusb_cdc_acm.h"
#include "tinyusb_console.h"
#include "tinyusb_default_config.h"

#include "inference.h"
#include "models.h"
#include "usb_infer_protocol.h"

#define LOG_PORT TINYUSB_CDC_ACM_0
#define PROTOCOL_PORT TINYUSB_CDC_ACM_1
#define RX_STREAM_BYTES 16384
#define TX_TIMEOUT_TICKS pdMS_TO_TICKS(1000)
#define IDLE_POLL_TICKS pdMS_TO_TICKS(100)
#define SERVE_TASK_STACK_BYTES 12288

static const char *TAG = "usb_infer";

static uint8_t *s_frame;
static StreamBufferHandle_t s_rx_stream;
static volatile uint32_t s_rx_dropped_bytes;
static uint32_t s_model_crc32;

// Runs in the TinyUSB task: only moves bytes, never parses or runs the model.
static void protocol_rx_callback(int itf, cdcacm_event_t *event)
{
    (void)event;
    uint8_t chunk[512];
    size_t received = 0;

    while (tinyusb_cdcacm_read(itf, chunk, sizeof(chunk), &received) == ESP_OK && received > 0) {
        const size_t queued = xStreamBufferSend(s_rx_stream, chunk, received, 0);
        s_rx_dropped_bytes += (uint32_t)(received - queued);
    }
}

static bool write_all(const uint8_t *data, size_t len)
{
    const TickType_t start = xTaskGetTickCount();
    size_t sent = 0;

    while (sent < len) {
        sent += tinyusb_cdcacm_write_queue(PROTOCOL_PORT, data + sent, len - sent);
        if (sent < len) {
            // The TX buffer is full: give the host a chance to drain it. Give up if it never does.
            tinyusb_cdcacm_write_flush(PROTOCOL_PORT, pdMS_TO_TICKS(10));
            if (xTaskGetTickCount() - start > TX_TIMEOUT_TICKS) {
                return false;
            }
        }
    }
    return tinyusb_cdcacm_write_flush(PROTOCOL_PORT, TX_TIMEOUT_TICKS) == ESP_OK;
}

static void handle_event(const usb_infer_event_t *event)
{
    uint8_t response[USB_INFER_RESULT_V2_SIZE];
    size_t response_len = event->include_logits ? USB_INFER_RESULT_V2_SIZE : USB_INFER_RESULT_SIZE;

    switch (event->type) {
    case USB_INFER_EVENT_IMAGE: {
        usb_infer_result_t result;
        if (inference_run(s_frame, &result)) {
            if (event->include_logits) {
                usb_infer_encode_result_v2(response, event->seq, &result);
            } else {
                usb_infer_encode_result(response, event->seq, &result);
            }
            ESP_LOGI(TAG, "seq %" PRIu32 ": class %u, preprocess %" PRIu32 " us, invoke %" PRIu32 " us",
                     event->seq, (unsigned)result.top_class, result.preprocess_us, result.invoke_us);
        } else {
            if (event->include_logits) {
                usb_infer_encode_error_v2(response, event->seq, USB_INFER_STATUS_INFERENCE_FAILED);
            } else {
                usb_infer_encode_error(response, event->seq, USB_INFER_STATUS_INFERENCE_FAILED);
            }
            ESP_LOGE(TAG, "seq %" PRIu32 ": inference failed", event->seq);
        }
        break;
    }
    case USB_INFER_EVENT_REJECTED:
        if (event->include_logits) {
            usb_infer_encode_error_v2(response, event->seq, event->status);
        } else {
            usb_infer_encode_error(response, event->seq, event->status);
        }
        ESP_LOGW(TAG, "seq %" PRIu32 ": request rejected, status %d", event->seq, (int)event->status);
        break;
    case USB_INFER_EVENT_INFO:
        usb_infer_encode_info(response, event->seq, models_len, s_model_crc32);
        response_len = USB_INFER_INFO_RESPONSE_SIZE;
        ESP_LOGI(TAG, "seq %" PRIu32 ": info request, model %u bytes, CRC-32 0x%08" PRIx32 ", tensor arena used %u bytes",
                 event->seq, models_len, s_model_crc32, (unsigned)inference_arena_used());
        break;
    case USB_INFER_EVENT_NONE:
        return;
    }

    if (!write_all(response, response_len)) {
        ESP_LOGW(TAG, "seq %" PRIu32 ": response not delivered, is the host reading CDC port 1?", event->seq);
    }
}

static void serve_task(void *arg)
{
    (void)arg;
    usb_infer_parser_t parser;
    uint8_t chunk[512];
    uint32_t logged_dropped_bytes = 0;
    TickType_t last_rx = xTaskGetTickCount();

    usb_infer_parser_init(&parser, s_frame);
    for (;;) {
        const size_t received = xStreamBufferReceive(s_rx_stream, chunk, sizeof(chunk), IDLE_POLL_TICKS);

        const uint32_t dropped_bytes = s_rx_dropped_bytes;
        if (dropped_bytes != logged_dropped_bytes) {
            ESP_LOGW(TAG, "RX overflow: %" PRIu32 " bytes dropped so far", dropped_bytes);
            logged_dropped_bytes = dropped_bytes;
        }

        if (received == 0) {
            if (usb_infer_parser_idle(&parser, pdTICKS_TO_MS(xTaskGetTickCount() - last_rx))) {
                ESP_LOGW(TAG, "Abandoned an incomplete request after %d ms without data", USB_INFER_IDLE_TIMEOUT_MS);
            }
            continue;
        }

        last_rx = xTaskGetTickCount();
        for (size_t offset = 0; offset < received;) {
            usb_infer_event_t event;
            offset += usb_infer_parser_feed(&parser, chunk + offset, received - offset, &event);
            if (event.type != USB_INFER_EVENT_NONE) {
                handle_event(&event);
                last_rx = xTaskGetTickCount(); // the idle timer must not include the time spent responding
            }
        }
    }
}

void app_main(void)
{
    // CDC port 0 is the console, so install it first to see the model-loading log.
    const tinyusb_config_t tusb_cfg = TINYUSB_DEFAULT_CONFIG();
    ESP_ERROR_CHECK(tinyusb_driver_install(&tusb_cfg));
    const tinyusb_config_cdcacm_t log_cfg = {.cdc_port = LOG_PORT};
    ESP_ERROR_CHECK(tinyusb_cdcacm_init(&log_cfg));
    ESP_ERROR_CHECK(tinyusb_console_init(LOG_PORT));

    s_frame = heap_caps_malloc(USB_INFER_FRAME_BYTES, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    s_rx_stream = xStreamBufferCreate(RX_STREAM_BYTES, 1);
    if (s_frame == NULL || s_rx_stream == NULL) {
        ESP_LOGE(TAG, "Out of memory for the frame buffer or the RX stream buffer");
        return;
    }

    s_model_crc32 = usb_infer_crc32(0, models, models_len);
    ESP_LOGI(TAG, "Embedded model: %u bytes, CRC-32 0x%08" PRIx32, models_len, s_model_crc32);
    if (!inference_init(CONFIG_USB_INFER_TENSOR_ARENA_SIZE)) {
        ESP_LOGE(TAG, "Model not usable; image requests will be answered with INFERENCE_FAILED");
    }

    const tinyusb_config_cdcacm_t protocol_cfg = {.cdc_port = PROTOCOL_PORT, .callback_rx = &protocol_rx_callback};
    ESP_ERROR_CHECK(tinyusb_cdcacm_init(&protocol_cfg));
    // Below the TinyUSB task (priority 5) so USB keeps being serviced during inference.
    xTaskCreate(serve_task, "usb_infer", SERVE_TASK_STACK_BYTES, NULL, 4, NULL);
    ESP_LOGI(TAG, "Ready: CDC port 0 = log, CDC port 1 = binary protocol");
}
