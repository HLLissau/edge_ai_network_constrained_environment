#include <assert.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "camera.h"
#include "experiment_frame.h"
#include "image_preprocess.h"
#include "message_protocol.h"
#include "models.h"

static void set_pixel(uint8_t *buffer, int width, int x, int y, uint16_t color)
{
    const size_t index = ((size_t)y * width + x) * 2;
    buffer[index] = (uint8_t)(color >> 8);
    buffer[index + 1] = (uint8_t)color;
}

static uint16_t get_pixel(const uint8_t *buffer, int width, int x, int y)
{
    const size_t index = ((size_t)y * width + x) * 2;
    return ((uint16_t)buffer[index] << 8) | buffer[index + 1];
}

int main(void)
{
    assert(CAMERA_FRAME_WIDTH == 240 && CAMERA_FRAME_HEIGHT == 240);
    assert(EXPERIMENT_FRAME_WIDTH == 224 && EXPERIMENT_FRAME_HEIGHT == 224);
    assert(EXPERIMENT_FRAME_SIZE == 100352);
    assert(EXPERIMENT_FRAME_SIZE == MESSAGE_RAW_IMAGE_SIZE);
    assert(EXPERIMENT_FRAME_MAX_JPEG_SIZE == MESSAGE_MAX_IMAGE_SIZE);
    assert((MESSAGE_RAW_IMAGE_SIZE + MESSAGE_MAX_PAYLOAD_SIZE - 1) /
           MESSAGE_MAX_PAYLOAD_SIZE == 412);
    const size_t source_size = CAMERA_FRAME_SIZE;
    const int pixels = IMAGE_WIDTH * IMAGE_HEIGHT;
    uint8_t *source = malloc(source_size);
    uint8_t *guarded = malloc(EXPERIMENT_FRAME_SIZE + 2);
    int8_t *tensor_guarded = malloc(pixels * IMAGE_CHANNELS + 2);
    assert(source && guarded && tensor_guarded);
    memset(guarded, 0xa5, EXPERIMENT_FRAME_SIZE + 2);
    memset(tensor_guarded, 0x55, pixels * IMAGE_CHANNELS + 2);
    uint8_t *frame = guarded + 1;
    int8_t *tensor = tensor_guarded + 1;

    const uint16_t colors[] = {0, 0xffff, 0xf800, 0x07e0, 0x001f, 0x39e7};
    for (size_t color = 0; color < sizeof(colors) / sizeof(colors[0]); ++color)
    {
        for (int y = 0; y < CAMERA_FRAME_HEIGHT; ++y)
        {
            for (int x = 0; x < CAMERA_FRAME_WIDTH; ++x)
            {
                set_pixel(source, CAMERA_FRAME_WIDTH, x, y, colors[color]);
            }
        }
        experiment_frame_resize(source, frame);
        for (int y = 0; y < EXPERIMENT_FRAME_HEIGHT; ++y)
        {
            for (int x = 0; x < EXPERIMENT_FRAME_WIDTH; ++x)
            {
                assert(get_pixel(frame, EXPERIMENT_FRAME_WIDTH, x, y) == colors[color]);
            }
        }
    }

    // Preserve the full square capture, including all four corners.
    memset(source, 0, source_size);
    set_pixel(source, CAMERA_FRAME_WIDTH, 0, 0, 0xf800);
    set_pixel(source, CAMERA_FRAME_WIDTH, 239, 0, 0x07e0);
    set_pixel(source, CAMERA_FRAME_WIDTH, 0, 239, 0x001f);
    set_pixel(source, CAMERA_FRAME_WIDTH, 239, 239, 0xffff);
    experiment_frame_resize(source, frame);
    assert(get_pixel(frame, EXPERIMENT_FRAME_WIDTH, 0, 0) == 0xf800);
    assert(get_pixel(frame, EXPERIMENT_FRAME_WIDTH, 223, 0) == 0x07e0);
    assert(get_pixel(frame, EXPERIMENT_FRAME_WIDTH, 0, 223) == 0x001f);
    assert(get_pixel(frame, EXPERIMENT_FRAME_WIDTH, 223, 223) == 0xffff);
    assert(get_pixel(frame, EXPERIMENT_FRAME_WIDTH, 112, 112) == 0);

    // A horizontal ramp checks bilinear interpolation, not just constant images.
    for (int y = 0; y < CAMERA_FRAME_HEIGHT; ++y)
    {
        for (int x = 0; x < CAMERA_FRAME_WIDTH; ++x)
        {
            set_pixel(source, CAMERA_FRAME_WIDTH, x, y, (uint16_t)((x & 31) << 11));
        }
    }
    experiment_frame_resize(source, frame);
    for (int x = 0; x < EXPERIMENT_FRAME_WIDTH; ++x)
    {
        const float sx = x * (239.0f / 223.0f);
        const int x0 = (int)sx;
        const float weight = sx - x0;
        const int x1 = x0 < 239 ? x0 + 1 : x0;
        const int expected = (int)lroundf((x0 & 31) * (1.0f - weight) + (x1 & 31) * weight);
        const uint16_t actual = get_pixel(frame, EXPERIMENT_FRAME_WIDTH, x, 113);
        assert(abs((actual >> 11) - expected) <= 1);
        assert((actual & 0x07ff) == 0);
    }

    memset(frame, 0, EXPERIMENT_FRAME_SIZE);
    set_pixel(frame, EXPERIMENT_FRAME_WIDTH, 0, 0, 0xf800);
    set_pixel(frame, EXPERIMENT_FRAME_WIDTH, 1, 0, 0x07e0);
    set_pixel(frame, EXPERIMENT_FRAME_WIDTH, 2, 0, 0x001f);
    set_pixel(frame, EXPERIMENT_FRAME_WIDTH, 223, 223, 0xffff);
    const float model_scale = 0.003919653594493866f;
    image_preprocess(frame, tensor, model_scale, -128);
    assert(tensor[0] == 127 && tensor[1] == -128 && tensor[2] == -128);
    assert(tensor[pixels] == -128 && tensor[pixels + 1] == 127 && tensor[pixels + 2] == -128);
    assert(tensor[2 * pixels] == -128 && tensor[2 * pixels + 1] == -128 &&
           tensor[2 * pixels + 2] == 127);
    for (int channel = 0; channel < 3; ++channel)
    {
        assert(tensor[channel * pixels + pixels - 1] == 127);
        assert(tensor[channel * pixels + 500] == -128);
    }

    image_preprocess(frame, tensor, 1.0f / 255.0f, 0);
    assert(tensor[0] == 127 && tensor[1] == 0);
    image_preprocess(frame, tensor, 1.0f, -5);
    assert(tensor[0] == -4 && tensor[1] == -5);
    assert(guarded[0] == 0xa5 && guarded[EXPERIMENT_FRAME_SIZE + 1] == 0xa5);
    assert(tensor_guarded[0] == 0x55 && tensor_guarded[pixels * IMAGE_CHANNELS + 1] == 0x55);
    free(source);
    free(guarded);
    free(tensor_guarded);
    puts("Image pipeline tests passed: 240x240 to 224x224 resize, RGB565 byte order, NCHW quantization");
    return 0;
}
