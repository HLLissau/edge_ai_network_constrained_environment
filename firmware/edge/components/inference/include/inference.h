#pragma once

#include <cstdint>

bool inference_init();
bool inference_set_image(const uint8_t *frame_buffer);
bool inference_predict(float *prediction);
