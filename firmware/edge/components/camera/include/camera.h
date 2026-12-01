#pragma once

#include <stdbool.h>
#include <stdint.h>

#define CAMERA_FRAME_WIDTH 240
#define CAMERA_FRAME_HEIGHT 240
#define CAMERA_FRAME_RESOLUTION FRAMESIZE_240X240
#define CAMERA_FRAME_BYTES_PER_PIXEL 2
#define CAMERA_FRAME_SIZE (CAMERA_FRAME_WIDTH * CAMERA_FRAME_HEIGHT * CAMERA_FRAME_BYTES_PER_PIXEL)
#define CAMERA_PIXFORMAT PIXFORMAT_RGB565

#ifdef __cplusplus
extern "C" {
#endif

bool camera_init(void);
// The output buffer must hold CAMERA_FRAME_SIZE bytes.
bool camera_capture_frame(uint8_t *frame_buffer);

#ifdef __cplusplus
}
#endif
