#include <math.h>
#include <stdio.h>

#include "output_postprocess.h"

int main(void)
{
    const int8_t output[USB_INFER_NUM_CLASSES] = {-128, -5, -4, -4, -8, -9, -10, -11, -12, -13};
    usb_infer_result_t result = {0};
    usb_infer_postprocess(output, 0.25f, -8, &result);
    if (result.top_class != 2 || result.logits[0] != -30.0f ||
        result.logits[1] != 0.75f || result.logits[2] != 1.0f ||
        result.scores[2] != result.scores[3]) {
        fprintf(stderr, "Incorrect dequantization or tie-breaking\n");
        return 1;
    }
    float sum = 0.0f;
    for (int i = 0; i < USB_INFER_NUM_CLASSES; ++i) {
        sum += result.scores[i];
        const float expected_ratio = expf(result.logits[i] - result.logits[2]);
        if (fabsf(result.scores[i] / result.scores[2] - expected_ratio) > 1e-6f) {
            fprintf(stderr, "Softmax differs from dequantized logits\n");
            return 1;
        }
    }
    if (fabsf(sum - 1.0f) > 1e-6f) {
        fprintf(stderr, "Softmax does not sum to one\n");
        return 1;
    }
    puts("usb_infer_model output postprocess: all tests passed");
    return 0;
}
