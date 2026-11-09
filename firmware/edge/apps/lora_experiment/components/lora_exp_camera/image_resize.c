#include <math.h>
#include "camera.h"

void camera_resize_frame(const uint8_t *source, uint8_t *destination)
{
    const int crop_size = CAMERA_CAPTURE_HEIGHT;
    const int offset_x = (CAMERA_CAPTURE_WIDTH - crop_size) / 2;
    _Static_assert(CAMERA_CAPTURE_WIDTH >= CAMERA_CAPTURE_HEIGHT,
                  "Square crop expects a landscape capture");
    _Static_assert(CAMERA_FRAME_WIDTH == CAMERA_FRAME_HEIGHT && CAMERA_FRAME_WIDTH > 1,
                  "Experiment output must be square and larger than one pixel");
    const float ratio = (float)(crop_size - 1) / (CAMERA_FRAME_WIDTH - 1);
    const int shifts[] = {11, 5, 0};
    const int masks[] = {31, 63, 31};

    for (int y = 0; y < CAMERA_FRAME_HEIGHT; ++y)
    {
        const float source_y = y * ratio;
        const int y0 = (int)source_y;
        const int y1 = y0 < crop_size - 1 ? y0 + 1 : y0;
        const float wy = source_y - y0;
        for (int x = 0; x < CAMERA_FRAME_WIDTH; ++x)
        {
            const float source_x = x * ratio;
            const int x0 = (int)source_x;
            const int x1 = x0 < crop_size - 1 ? x0 + 1 : x0;
            const float wx = source_x - x0;
            const int indices[] = {
                (y0 * CAMERA_CAPTURE_WIDTH + offset_x + x0) * 2,
                (y0 * CAMERA_CAPTURE_WIDTH + offset_x + x1) * 2,
                (y1 * CAMERA_CAPTURE_WIDTH + offset_x + x0) * 2,
                (y1 * CAMERA_CAPTURE_WIDTH + offset_x + x1) * 2,
            };
            const float weights[] = {
                (1.0f - wx) * (1.0f - wy), wx * (1.0f - wy),
                (1.0f - wx) * wy, wx * wy,
            };
            uint16_t pixel = 0;
            for (int channel = 0; channel < 3; ++channel)
            {
                float value = 0.0f;
                for (int neighbor = 0; neighbor < 4; ++neighbor)
                {
                    const int index = indices[neighbor];
                    const uint16_t sample = ((uint16_t)source[index] << 8) |
                                             source[index + 1];
                    value += ((sample >> shifts[channel]) & masks[channel]) * weights[neighbor];
                }
                pixel |= (uint16_t)lroundf(value) << shifts[channel];
            }
            const int index = (y * CAMERA_FRAME_WIDTH + x) * 2;
            destination[index] = (uint8_t)(pixel >> 8);
            destination[index + 1] = (uint8_t)pixel;
        }
    }
}
