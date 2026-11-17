#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "usb_infer_protocol.h"

#ifdef __cplusplus
extern "C" {
#endif

/* Loads the embedded model into a PSRAM tensor arena of `arena_bytes`. Call once. */
bool inference_init(size_t arena_bytes);

/* Preprocesses an RGB565 big-endian frame, runs the model and fills `result`. */
bool inference_run(const uint8_t *frame, usb_infer_result_t *result);

/* Arena bytes the loaded model actually needs; 0 before a successful init. */
size_t inference_arena_used(void);

#ifdef __cplusplus
}
#endif
