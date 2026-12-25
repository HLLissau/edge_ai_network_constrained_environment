#include "output_postprocess.h"

#include <math.h>

void usb_infer_postprocess(const int8_t output[USB_INFER_NUM_CLASSES], float scale,
                           int32_t zero_point, usb_infer_result_t *result)
{
    int largest_index = 0;
    for (int i = 1; i < USB_INFER_NUM_CLASSES; ++i) {
        if (output[i] > output[largest_index]) {
            largest_index = i;
        }
    }
    const int largest = output[largest_index];
    float sum = 0.0f;
    for (int i = 0; i < USB_INFER_NUM_CLASSES; ++i) {
        result->logits[i] = ((int32_t)output[i] - zero_point) * scale;
        result->scores[i] = expf(((int)output[i] - largest) * scale);
        sum += result->scores[i];
    }
    for (int i = 0; i < USB_INFER_NUM_CLASSES; ++i) {
        result->scores[i] /= sum;
    }
    result->top_class = (uint8_t)largest_index;
}
