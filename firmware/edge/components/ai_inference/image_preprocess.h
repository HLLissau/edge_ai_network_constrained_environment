#pragma once

#include <cstdint>
void image_preprocess(
    const uint8_t *frame_buffer,
    uint8_t *rgb_buffer,
    uint8_t *resized_buffer,
    uint8_t *resized_id_buffer,
    int8_t *input_tensor,
    int8_t *input_tensor_id,
    float input_scale,
    int input_zero_point,
    float input_id_scale,
    int input_id_zero_point);