#pragma once

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

void image_preprocess(const uint8_t *frame_buffer, int8_t *input_tensor,
                      float scale, int zero_point);

#ifdef __cplusplus
}
#endif
