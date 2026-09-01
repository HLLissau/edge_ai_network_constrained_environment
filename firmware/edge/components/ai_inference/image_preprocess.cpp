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

static void resize_rgb888(
    const uint8_t *input,
    uint8_t *output,
    int src_w,
    int src_h,
    int dst_w,
    int dst_h)
{
    for (int y = 0; y < dst_h; y++)
    {
        int src_y = y * src_h / dst_h;
        for (int x = 0; x < dst_w; x++)
        {
            int src_x = x * src_w / dst_w;
            int src_idx = (src_y * src_w + src_x) * 3;
            int dst_idx = (y * dst_w + x) * 3;

            output[dst_idx + 0] = input[src_idx + 0];
            output[dst_idx + 1] = input[src_idx + 1];
            output[dst_idx + 2] = input[src_idx + 2];
        }
    }
}

/**
 * MAIN PIPELINE
 */
void image_preprocess(const uint8_t *frame_buffer,
                      uint8_t *rgb_buffer,
                      uint8_t *resized_buffer,
                      uint8_t *resized_id_buffer,
                      int8_t *input_tensor,
                      int8_t *input_tensor_id,
                      float input_scale,
                      int input_zero_point,
                      float input_id_scale,
                      int input_id_zero_point)
{
    rgb565_to_rgb888(frame_buffer, rgb_buffer, FRAME_W, FRAME_H);

    // Resize the full camera frame to each model's input dimensions.
    resize_rgb888(rgb_buffer, resized_buffer, FRAME_W, FRAME_H,
                  IMAGE_WIDTH, IMAGE_HEIGHT);
    resize_rgb888(rgb_buffer, resized_id_buffer, FRAME_W, FRAME_H,
                  IMAGE_WIDTH2, IMAGE_HEIGHT2);

    // Step 2: quantize properly
    rgb_to_int8_quantized(resized_buffer,
                          input_tensor,
                          IMAGE_WIDTH,
                          IMAGE_HEIGHT,
                          input_scale,
                          input_zero_point);
    rgb_to_int8_quantized(resized_id_buffer,
                          input_tensor_id,
                          IMAGE_WIDTH2,
                          IMAGE_HEIGHT2,
                          input_id_scale,
                          input_id_zero_point);
}
