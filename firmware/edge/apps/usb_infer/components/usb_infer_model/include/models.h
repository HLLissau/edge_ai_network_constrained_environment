#pragma once

#ifdef __cplusplus
extern "C" {
#endif

/* The int8 .tflite embedded at build time (see USB_INFER_MODEL). */
extern const unsigned char models[];
extern const unsigned int models_len;

#ifdef __cplusplus
}
#endif
