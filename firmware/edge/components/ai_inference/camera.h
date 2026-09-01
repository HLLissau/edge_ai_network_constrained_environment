#pragma once

#ifdef __cplusplus
extern "C" {
#endif

bool camera_init(void);
void camera_deinit(void);
bool camera_capture_frame(uint8_t *frame_buffer);

#ifdef __cplusplus
}
#endif

#define FRAME_W 320
#define FRAME_H 240
#define FRAME_C 2
