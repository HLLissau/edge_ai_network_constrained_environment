#include <cstring>

#include "esp_heap_caps.h"
#include "esp_log.h"
#include "img_converters.h"

#include "experiment_frame.h"

static const char *TAG = "EXPERIMENT_FRAME";

typedef struct {
    uint8_t *buffer;
    size_t capacity;
    size_t length;
    bool failed;
} jpeg_output_t;

static size_t append_jpeg_bytes(void *context, size_t index, const void *data, size_t length)
{
    jpeg_output_t *output = static_cast<jpeg_output_t *>(context);
    if (output == nullptr)
    {
        return 0;
    }
    if (data == nullptr && length == 0)
    {
        return 0;
    }
    if (data == nullptr || index != output->length ||
        output->length > output->capacity ||
        length > output->capacity - output->length)
    {
        output->failed = true;
        return 0;
    }

    memcpy(output->buffer + output->length, data, length);
    output->length += length;
    return length;
}

bool experiment_frame_encode_jpeg(uint8_t *frame_buffer, uint8_t quality,
                                  uint8_t **jpeg_buffer, size_t *jpeg_size)
{
    if (frame_buffer == nullptr || jpeg_buffer == nullptr || jpeg_size == nullptr ||
        quality < 2 || quality > 100)
    {
        return false;
    }

    *jpeg_buffer = static_cast<uint8_t *>(heap_caps_malloc(EXPERIMENT_FRAME_MAX_JPEG_SIZE,
                                                          MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
    *jpeg_size = 0;
    if (*jpeg_buffer == nullptr)
    {
        ESP_LOGE(TAG, "Failed to allocate JPEG output buffer");
        return false;
    }

    jpeg_output_t output = {*jpeg_buffer, EXPERIMENT_FRAME_MAX_JPEG_SIZE, 0, false};
    const bool encoded = fmt2jpg_cb(frame_buffer, EXPERIMENT_FRAME_SIZE, EXPERIMENT_FRAME_WIDTH,
                                    EXPERIMENT_FRAME_HEIGHT, PIXFORMAT_RGB565, quality,
                                    append_jpeg_bytes, &output);
    if (!encoded || output.failed || output.length == 0)
    {
        heap_caps_free(*jpeg_buffer);
        *jpeg_buffer = nullptr;
        ESP_LOGE(TAG, "Failed to encode JPEG at quality %u", quality);
        return false;
    }

    *jpeg_size = output.length;
    return true;
}

void experiment_frame_free_jpeg(uint8_t *jpeg_buffer)
{
    heap_caps_free(jpeg_buffer);
}
