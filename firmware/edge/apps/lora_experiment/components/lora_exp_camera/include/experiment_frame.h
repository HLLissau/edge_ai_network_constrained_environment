#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "camera.h"

#ifdef __cplusplus
extern "C" {
#endif

#define EXPERIMENT_FRAME_WIDTH 224
#define EXPERIMENT_FRAME_HEIGHT 224
#define EXPERIMENT_FRAME_SIZE (EXPERIMENT_FRAME_WIDTH * EXPERIMENT_FRAME_HEIGHT * CAMERA_FRAME_BYTES_PER_PIXEL)
#define EXPERIMENT_FRAME_MAX_JPEG_SIZE (EXPERIMENT_FRAME_SIZE * 2)

void experiment_frame_resize(const uint8_t *source, uint8_t *destination);
bool experiment_frame_encode_jpeg(uint8_t *frame_buffer, uint8_t quality,
                                  uint8_t **jpeg_buffer, size_t *jpeg_size);
void experiment_frame_free_jpeg(uint8_t *jpeg_buffer);

#ifdef __cplusplus
}
#endif
