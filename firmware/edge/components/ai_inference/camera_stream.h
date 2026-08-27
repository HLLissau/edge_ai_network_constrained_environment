#pragma once

#include <stdint.h>
#include <stddef.h>

#ifdef __cplusplus
extern "C"
{
#endif

    /**
     * @brief Send a raw RGB frame over USB serial (with preamble).
     *
     * @param frame Pointer to frame buffer (RGB565)
     * @param size  Size in bytes (FRAME_W * FRAME_H * 2)
     * @return true if successful
     */
    bool camera_stream_send_frame(const uint8_t *frame, size_t size);

#ifdef __cplusplus
}
#endif