#ifndef USB_INFER_OUTPUT_POSTPROCESS_H
#define USB_INFER_OUTPUT_POSTPROCESS_H

#include "usb_infer_protocol.h"

#ifdef __cplusplus
extern "C" {
#endif

void usb_infer_postprocess(const int8_t output[USB_INFER_NUM_CLASSES], float scale,
                           int32_t zero_point, usb_infer_result_t *result);

#ifdef __cplusplus
}
#endif

#endif
