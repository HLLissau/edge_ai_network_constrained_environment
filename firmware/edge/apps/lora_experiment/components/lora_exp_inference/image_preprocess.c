#include <math.h>
#include "experiment_frame.h"
#include "image_preprocess.h"
#include "models.h"

_Static_assert(EXPERIMENT_FRAME_WIDTH == IMAGE_WIDTH && EXPERIMENT_FRAME_HEIGHT == IMAGE_HEIGHT,
              "Camera experiment frame must match the model input resolution");
_Static_assert(IMAGE_CHANNELS == 3, "Image preprocessing requires RGB input");

void image_preprocess(const uint8_t *frame_buffer, int8_t *input_tensor,
                      float scale, int zero_point)
{
    const int pixels = IMAGE_WIDTH * IMAGE_HEIGHT;
    for (int i = 0; i < pixels; ++i)
    {
        const uint16_t pixel = ((uint16_t)frame_buffer[i * 2] << 8) |
                               frame_buffer[i * 2 + 1];
        const int red = (pixel >> 11) & 31;
        const int green = (pixel >> 5) & 63;
        const int blue = pixel & 31;
        const int rgb[] = {
            (red << 3) | (red >> 2),
            (green << 2) | (green >> 4),
            (blue << 3) | (blue >> 2),
        };
        for (int channel = 0; channel < IMAGE_CHANNELS; ++channel)
        {
            const int quantized = (int)roundf((rgb[channel] / 255.0f) / scale) + zero_point;
            // The embedded model declares NCHW, not interleaved RGB.
            input_tensor[channel * pixels + i] =
                (int8_t)(quantized < -128 ? -128 : quantized > 127 ? 127 : quantized);
        }
    }
}
