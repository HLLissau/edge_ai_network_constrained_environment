#pragma once

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define CAMERA_FRAME_WIDTH 320
#define CAMERA_FRAME_HEIGHT 240
#define CAMERA_FRAME_BYTES_PER_PIXEL 2
#define CAMERA_FRAME_SIZE (CAMERA_FRAME_WIDTH * CAMERA_FRAME_HEIGHT * CAMERA_FRAME_BYTES_PER_PIXEL)

bool camera_init(void);
bool camera_capture_frame(uint8_t *frame_buffer);

#ifdef __cplusplus
}
#endif
