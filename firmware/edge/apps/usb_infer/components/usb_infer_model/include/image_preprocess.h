#pragma once

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define IMAGE_CHANNELS 3

/* RGB565 big-endian frame -> planar (NCHW) int8 tensor, as the model was trained on 0..1 inputs. */
void image_preprocess(const uint8_t *frame_buffer, int8_t *input_tensor,
                      float scale, int zero_point);

#ifdef __cplusplus
}
#endif
