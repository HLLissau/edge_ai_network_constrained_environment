#pragma once

#include <cstdint>
#define SCALE 0.003922
#define ZERO_POINT -128

void image_preprocess(
    const uint8_t *frame_buffer,
    uint8_t *rgb_buffer,
    uint8_t *resized_buffer,
    uint8_t *resized_id_buffer,
    int8_t *input_tensor,
    int8_t *input_tensor_id);