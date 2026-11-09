// ESP includes
#include <cstring>

#include "esp_camera.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "img_converters.h"

// Project includes
#include "camera.h"

static const char *TAG = "CAMERA";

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

static camera_config_t get_camera_config()
{
    camera_config_t config = {};

    // LEDC (for XCLK)
    config.ledc_channel = LEDC_CHANNEL_0;
    config.ledc_timer = LEDC_TIMER_0;

    // Data pins
    config.pin_d0 = 15; // Y2_GPIO_NUM
    config.pin_d1 = 17; // Y3_GPIO_NUM
    config.pin_d2 = 18; // Y4_GPIO_NUM
    config.pin_d3 = 16; // Y5_GPIO_NUM
    config.pin_d4 = 14; // Y6_GPIO_NUM
    config.pin_d5 = 12; // Y7_GPIO_NUM
    config.pin_d6 = 11; // Y8_GPIO_NUM
    config.pin_d7 = 48; // Y9_GPIO_NUM

    // Control pins
    config.pin_xclk = 10;  // XCLK_GPIO_NUM
    config.pin_pclk = 13;  // PCLK_GPIO_NUM
    config.pin_vsync = 38; // VSYNC_GPIO_NUM
    config.pin_href = 47;  // HREF_GPIO_NUM

    // SCCB (I2C) pins
    config.pin_sccb_sda = 40; // SIOD_GPIO_NUM
    config.pin_sccb_scl = 39; // SIOC_GPIO_NUM

    // Power-down and reset (not used on XIAO)
    config.pin_pwdn = -1;  // PWDN_GPIO_NUM
    config.pin_reset = -1; // RESET_GPIO_NUM

    // Clock
    config.xclk_freq_hz = 16000000; // 16 MHz

    // Frame buffer settings
    config.fb_location = CAMERA_FB_IN_PSRAM;
    config.fb_count = 1;
    config.grab_mode = CAMERA_GRAB_LATEST;

    // Pixel format: RGB565 is efficient to convert to RGB888
    config.pixel_format = PIXFORMAT_RGB565;

    // Resolution: QVGA (320x240)
    config.frame_size = FRAMESIZE_QVGA;

    // JPEG-specific fields (ignored for RGB565 but set to sane defaults)
    config.jpeg_quality = 12;

    return config;
}

/**
 * Initialize the camera.
 * @return true on success, false on failure.
 */
bool camera_init(void)
{
    ESP_LOGI(TAG, "Initializing camera...");

    camera_config_t camera_config = get_camera_config();
    esp_err_t err = esp_camera_init(&camera_config);
    if (err != ESP_OK)
    {
        ESP_LOGE(TAG, "Camera init failed with error 0x%x.", err);
        return false;
    }

    ESP_LOGI(TAG, "Camera initialized: %dx%d RGB565; experiment output %dx%d.",
             CAMERA_CAPTURE_WIDTH, CAMERA_CAPTURE_HEIGHT, CAMERA_FRAME_WIDTH, CAMERA_FRAME_HEIGHT);

    return true;
}

/**
 * Capture a frame.
 * @param image_buffer Pointer to the output buffer (must be at least FRAME_W x FRAME_H x FRAME_C bytes).
 * @return true on success, false on failure.
 */
bool camera_capture_frame(uint8_t *image_buffer)
{
    if (image_buffer == nullptr)
    {
        ESP_LOGE(TAG, "Camera output buffer is null");
        return false;
    }
    // Capture a frame from the camera
    camera_fb_t *fb = esp_camera_fb_get();
    if (!fb)
    {
        ESP_LOGE(TAG, "Failed to get frame buffer.");
        return false;
    }

    // Verify frame size and format
    if (fb->width != CAMERA_CAPTURE_WIDTH || fb->height != CAMERA_CAPTURE_HEIGHT || fb->format != PIXFORMAT_RGB565)
    {
        ESP_LOGE(TAG, "Unexpected frame format: %dx%d, format %d.", fb->width, fb->height, fb->format);
        esp_camera_fb_return(fb);
        return false;
    }

    // Verify buffer size
    constexpr size_t capture_size = CAMERA_CAPTURE_WIDTH * CAMERA_CAPTURE_HEIGHT * CAMERA_FRAME_BYTES_PER_PIXEL;
    if (fb->len < capture_size)
    {
        ESP_LOGE(TAG, "Frame buffer too small: %u bytes, expected at least %u bytes.",
                 static_cast<unsigned>(fb->len), static_cast<unsigned>(capture_size));
        esp_camera_fb_return(fb);
        return false;
    }

    camera_resize_frame(fb->buf, image_buffer);

    // Return the frame buffer to the driver
    esp_camera_fb_return(fb);

    return true;
}

bool camera_encode_jpeg(uint8_t *frame_buffer, uint8_t quality, uint8_t **jpeg_buffer, size_t *jpeg_size)
{
    if (frame_buffer == nullptr || jpeg_buffer == nullptr || jpeg_size == nullptr ||
        quality < 2 || quality > 100)
    {
        return false;
    }

    *jpeg_buffer = static_cast<uint8_t *>(heap_caps_malloc(CAMERA_MAX_JPEG_SIZE,
                                                          MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
    *jpeg_size = 0;
    if (*jpeg_buffer == nullptr)
    {
        ESP_LOGE(TAG, "Failed to allocate JPEG output buffer");
        return false;
    }

    jpeg_output_t output = {*jpeg_buffer, CAMERA_MAX_JPEG_SIZE, 0, false};
    const bool encoded = fmt2jpg_cb(frame_buffer, CAMERA_FRAME_SIZE, CAMERA_FRAME_WIDTH,
                                    CAMERA_FRAME_HEIGHT, PIXFORMAT_RGB565, quality,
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

void camera_free_jpeg(uint8_t *jpeg_buffer)
{
    heap_caps_free(jpeg_buffer);
}
