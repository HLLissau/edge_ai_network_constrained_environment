#include "camera_stream.h"

#include <cstring>
#include <cstdio>

#include "driver/usb_serial_jtag.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

static const char *TAG = "STREAM_DEBUG";

static constexpr size_t CHUNK_SIZE = 1024;

// Optional marker (useful if parsing on Python side)
static const char *FRAME_PREAMBLE = "===FRAME===\n";

bool camera_stream_send_frame(const uint8_t *frame, size_t size)
{
    if (!frame || size == 0)
    {
        ESP_LOGE(TAG, "INVALID FRAME POINTER OR SIZE");
        return false;
    }

    int64_t t_start = esp_timer_get_time();

    ESP_LOGI(TAG, "ENTER send_frame size=%u", (unsigned)size);

    // ======================================================
    // 1. SEND HEADER
    // ======================================================
    char header[64];
    int header_len = snprintf(header, sizeof(header),
                              FRAME_PREAMBLE);

    ESP_LOGI(TAG, "Sending header (%d bytes)", header_len);

    int64_t t_header_start = esp_timer_get_time();

    int header_written = usb_serial_jtag_write_bytes(
        header,
        header_len,
        pdMS_TO_TICKS(1000));

    int64_t t_header_end = esp_timer_get_time();

    ESP_LOGI(TAG,
             "Header write result=%d time=%lld us",
             header_written,
             (long long)(t_header_end - t_header_start));

    if (header_written < 0)
    {
        ESP_LOGE(TAG, "HEADER WRITE FAILED");
        return false;
    }

    // ======================================================
    // 2. SEND FRAME DATA
    // ======================================================
    size_t offset = 0;
    int chunk_id = 0;

    ESP_LOGI(TAG, "Entering frame loop");

    while (offset < size)
    {
        ESP_LOGI(TAG,
                 "Loop start offset=%u chunk=%d",
                 (unsigned)offset,
                 chunk_id);

        size_t to_send = (size - offset > CHUNK_SIZE)
                             ? CHUNK_SIZE
                             : (size - offset);

        ESP_LOGI(TAG,
                 "Preparing chunk=%d size=%u",
                 chunk_id,
                 (unsigned)to_send);

        int64_t t_write_start = esp_timer_get_time();

        int written = usb_serial_jtag_write_bytes(
            frame + offset,
            to_send,
            pdMS_TO_TICKS(100)); // keep bounded timeout

        int64_t t_write_end = esp_timer_get_time();

        ESP_LOGI(TAG,
                 "Chunk=%d written=%d time=%lld us",
                 chunk_id,
                 written,
                 (long long)(t_write_end - t_write_start));

        if (written > 0)
        {
            offset += written;
            chunk_id++;
        }
        else
        {
            ESP_LOGW(TAG,
                     "STALL: write returned %d at chunk=%d",
                     written,
                     chunk_id);

            // IMPORTANT: allow scheduler breathing room
            vTaskDelay(pdMS_TO_TICKS(1));
        }

        // periodic yield to prevent watchdog starvation
        if ((chunk_id % 5) == 0)
        {
            ESP_LOGI(TAG, "Yielding to scheduler");
            vTaskDelay(pdMS_TO_TICKS(1));
        }
    }

    int64_t t_end = esp_timer_get_time();

    ESP_LOGI(TAG,
             "FRAME DONE total_time=%lld ms",
             (long long)((t_end - t_start) / 1000));

    return true;
}