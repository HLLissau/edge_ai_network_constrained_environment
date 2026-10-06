#include <cmath>
#include <cstdint>
#include "image_preprocess.h"
#include "camera.h"
#include "models.h"
#include <cstring>
#include <algorithm>

static void rgb565_to_rgb888(const uint8_t *input, uint8_t *output,
                             int width, int height)
{
    int pixels = width * height;

    for (int i = 0; i < pixels; i++)
    {
        uint8_t byte1 = input[i * 2]; // LSB or MSB depending on camera
        uint8_t byte2 = input[i * 2 + 1];

        uint16_t p = (byte1 << 8) | byte2;

        uint8_t r = (p >> 11) & 0x1F;
        uint8_t g = (p >> 5) & 0x3F;
        uint8_t b = p & 0x1F;

        // Expand to 8-bit (better version)
        r = (r << 3) | (r >> 2);
        g = (g << 2) | (g >> 4);
        b = (b << 3) | (b >> 2);

        output[i * 3 + 0] = r;
        output[i * 3 + 1] = g;
        output[i * 3 + 2] = b;
    }
}
static inline int8_t clamp_int8(int v)
{
    if (v > 127)
        return 127;
    if (v < -128)
        return -128;
    return (int8_t)v;
}

static void rgb_to_int8_quantized(
    const uint8_t *input,
    int8_t *output,
    int width,
    int height,
    float scale,
    int zero_point)
{
    int pixels = width * height;

    for (int i = 0; i < pixels; i++)
    {

        float r = input[i * 3 + 0] / 255.0f;
        float g = input[i * 3 + 1] / 255.0f;
        float b = input[i * 3 + 2] / 255.0f;

        int qr = round(r / scale + zero_point);
        int qg = round(g / scale + zero_point);
        int qb = round(b / scale + zero_point);

        output[i * 3 + 0] = clamp_int8(qr);
        output[i * 3 + 1] = clamp_int8(qg);
        output[i * 3 + 2] = clamp_int8(qb);
    }
}

// Bilinear resize for RGB888 images
static void resize_bilinear_rgb888(
    const uint8_t *src,
    uint8_t *dst,
    int src_w,
    int src_h,
    int src_stride,
    int dst_w,
    int dst_h)
{
    float x_ratio = (float)(src_w - 1) / dst_w;
    float y_ratio = (float)(src_h - 1) / dst_h;

    for (int y = 0; y < dst_h; y++)
    {
        float gy = y * y_ratio;
        int y0 = (int)gy;
        int y1 = y0 + 1;
        float wy = gy - y0;

        for (int x = 0; x < dst_w; x++)
        {
            float gx = x * x_ratio;
            int x0 = (int)gx;
            int x1 = x0 + 1;
            float wx = gx - x0;

            int idx00 = (y0 * src_stride + x0) * 3;
            int idx01 = (y0 * src_stride + x1) * 3;
            int idx10 = (y1 * src_stride + x0) * 3;
            int idx11 = (y1 * src_stride + x1) * 3;

            int dst_idx = (y * dst_w + x) * 3;

            for (int c = 0; c < 3; c++)
            {
                float v =
                    (1 - wx) * (1 - wy) * src[idx00 + c] +
                    wx * (1 - wy) * src[idx01 + c] +
                    (1 - wx) * wy * src[idx10 + c] +
                    wx * wy * src[idx11 + c];

                dst[dst_idx + c] = (uint8_t)v;
            }
        }
    }
}

/**
 * MAIN PIPELINE
 */
void image_preprocess(const uint8_t *frame_buffer,
                      uint8_t *rgb_buffer,
                      uint8_t *resized_buffer,
                      int8_t *input_tensor)
{
    rgb565_to_rgb888(frame_buffer, rgb_buffer, CAMERA_FRAME_WIDTH, CAMERA_FRAME_HEIGHT);

    // Preserve the full frame. Resize only when model input differs from frame size.
    if (IMAGE_WIDTH == CAMERA_FRAME_WIDTH && IMAGE_HEIGHT == CAMERA_FRAME_HEIGHT)
    {
        rgb_to_int8_quantized(rgb_buffer,
                              input_tensor,
                              IMAGE_WIDTH,
                              IMAGE_HEIGHT,
                              SCALE,
                              ZERO_POINT);
        return;
    }

    const float target_aspect = static_cast<float>(IMAGE_WIDTH) / IMAGE_HEIGHT;
    int crop_width = CAMERA_FRAME_WIDTH;
    int crop_height = CAMERA_FRAME_HEIGHT;
    if (static_cast<float>(crop_width) / crop_height > target_aspect)
    {
        crop_width = static_cast<int>(std::round(crop_height * target_aspect));
    }
    else
    {
        crop_height = static_cast<int>(std::round(crop_width / target_aspect));
    }
    const int crop_x = (CAMERA_FRAME_WIDTH - crop_width) / 2;
    const int crop_y = (CAMERA_FRAME_HEIGHT - crop_height) / 2;
    const uint8_t *cropped_rgb = rgb_buffer + (crop_y * CAMERA_FRAME_WIDTH + crop_x) * 3;

    resize_bilinear_rgb888(cropped_rgb,
                           resized_buffer,
                           crop_width,
                           crop_height,
                           CAMERA_FRAME_WIDTH,
                           IMAGE_WIDTH,
                           IMAGE_HEIGHT);

    rgb_to_int8_quantized(resized_buffer,
                          input_tensor,
                          IMAGE_WIDTH,
                          IMAGE_HEIGHT,
                          SCALE,
                          ZERO_POINT);
}
