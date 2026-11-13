#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define CAMERA_CAPTURE_WIDTH 240
#define CAMERA_CAPTURE_HEIGHT 240
#define CAMERA_FRAME_WIDTH 224
#define CAMERA_FRAME_HEIGHT 224
#define CAMERA_FRAME_BYTES_PER_PIXEL 2
#define CAMERA_FRAME_SIZE (CAMERA_FRAME_WIDTH * CAMERA_FRAME_HEIGHT * CAMERA_FRAME_BYTES_PER_PIXEL)
#define CAMERA_MAX_JPEG_SIZE (CAMERA_FRAME_SIZE * 2)

bool camera_init(void);
bool camera_capture_frame(uint8_t *frame_buffer);
// Source is a full 240x240 RGB565 frame; destination holds CAMERA_FRAME_SIZE bytes.
void camera_resize_frame(const uint8_t *source, uint8_t *destination);
bool camera_encode_jpeg(uint8_t *frame_buffer, uint8_t quality, uint8_t **jpeg_buffer, size_t *jpeg_size);
void camera_free_jpeg(uint8_t *jpeg_buffer);

#ifdef __cplusplus
}
#endif
