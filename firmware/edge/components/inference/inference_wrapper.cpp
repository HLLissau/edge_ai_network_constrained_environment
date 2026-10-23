#include "esp_log.h"
#include "imagewoof_labels.h"
#include "inference.h"
#include "inference_wrapper.h"
#include "models.h"

static const char *TAG = "InferenceWrapper";
static bool s_initialized = false;

static_assert(sizeof(kImageWoofClassNames) / sizeof(kImageWoofClassNames[0]) == NUM_CLASSES,
              "ImageWoof labels must match the model output");

extern "C" bool inference_wrapper_init(void)
{
    s_initialized = inference_init();
    return s_initialized;
}

extern "C" bool inference_wrapper_run(const uint8_t *frame_buffer, inference_result_t *result)
{
    if (!s_initialized || frame_buffer == nullptr || result == nullptr)
    {
        ESP_LOGE(TAG, "Inference is not initialized or image/result pointer is null");
        return false;
    }

    float prediction[NUM_CLASSES] = {};
    if (!inference_set_image(frame_buffer) || !inference_predict(prediction))
    {
        result->class_name = "InferenceError";
        result->accuracy = 0.0f;
        return false;
    }
    int best_class = 0;
    for (int i = 1; i < NUM_CLASSES; ++i)
    {
        if (prediction[i] > prediction[best_class])
        {
            best_class = i;
        }
    }
    result->class_name = kImageWoofClassNames[best_class];
    result->accuracy = prediction[best_class];
    ESP_LOGI(TAG, "Inference result: class=%s, confidence=%.4f",
             result->class_name, result->accuracy);
    return true;
}

extern "C" void inference_wrapper_deinit(void)
{
    // The interpreter and its arena remain allocated for the firmware lifetime.
    s_initialized = false;
}
