/**
 * Inference Wrapper Implementation
 * C-compatible API for the ImageWoof classifier.
 */

#include <string.h>
#include "esp_heap_caps.h"
#include "camera.h"
#include "image_preprocess.h"
#include "inference_wrapper.h"
#include "inference.h"
#include "models.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "imagewoof_labels.h"

static const char* TAG = "InferenceWrapper";

#define IMAGE_SIZE (IMAGE_WIDTH * IMAGE_HEIGHT)

static uint8_t *s_rgb_buffer;
static uint8_t *s_resized_buffer;
static int8_t *s_input_tensor;
static const char *s_error_name = "InferenceError";

// Static variables for tracking initialization
static bool s_initialized = false;

// ============================================================================
// C WRAPPER FUNCTIONS
// ============================================================================

extern "C" bool inference_wrapper_init(void) {
    if (s_initialized) {
        ESP_LOGI(TAG, "Inference already initialized");
        return true;
    }

    ESP_LOGI(TAG, "Initializing inference engine...");
    
    if (!inference_init()) {
        ESP_LOGE(TAG, "Failed to initialize inference engine");
        return false;
    }

    s_rgb_buffer = static_cast<uint8_t *>(heap_caps_malloc(CAMERA_FRAME_WIDTH * CAMERA_FRAME_HEIGHT * 3, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
    s_resized_buffer = static_cast<uint8_t *>(heap_caps_malloc(IMAGE_SIZE * 3, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
    s_input_tensor = static_cast<int8_t *>(heap_caps_malloc(IMAGE_SIZE * 3, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));

    if (!s_rgb_buffer || !s_resized_buffer || !s_input_tensor) {
        ESP_LOGE(TAG, "Failed to allocate inference buffers");
        return false;
    }

    s_initialized = true;
    ESP_LOGI(TAG, "Inference engine initialized successfully");
    return true;
}

extern "C" bool inference_wrapper_run(const uint8_t *frame_buffer, inference_result_t* result) {
    if (!s_initialized) {
        ESP_LOGE(TAG, "Inference engine not initialized. Call inference_wrapper_init() first.");
        return false;
    }

    if (!frame_buffer || !result) {
        ESP_LOGE(TAG, "Frame buffer or result pointer is NULL");
        return false;
    }

    const int64_t t_start_us = esp_timer_get_time();
    image_preprocess(frame_buffer, s_rgb_buffer, s_resized_buffer, s_input_tensor);
    inference_set_input(s_input_tensor);
    const int64_t t_preprocessed_us = esp_timer_get_time();

    float prediction[NUM_CLASSES] = {0.0f};
    const bool predicted = inference_predict(prediction);
    const int64_t t_end_us = esp_timer_get_time();
    ESP_LOGI(TAG, "Timing: preprocess=%lld us, invoke=%lld us",
             (long long)(t_preprocessed_us - t_start_us), (long long)(t_end_us - t_preprocessed_us));
    if (!predicted) {
        ESP_LOGE(TAG, "Inference failed");
        result->class_name = s_error_name;
        result->accuracy = 0.0f;
        return false;
    }

    int best_class = 0;
    for (int i = 1; i < NUM_CLASSES; ++i) {
        if (prediction[i] > prediction[best_class]) {
            best_class = i;
        }
    }

    const size_t class_count = sizeof(kImageWoofClassNames) / sizeof(kImageWoofClassNames[0]);
    if (static_cast<size_t>(best_class) < class_count) {
        result->class_name = kImageWoofClassNames[best_class];
    } else {
        result->class_name = s_error_name;
    }
    result->accuracy = prediction[best_class];

    ESP_LOGI(TAG, "Inference result: class=%s, accuracy=%.4f", 
             result->class_name, result->accuracy);
    
    return true;
}

extern "C" void inference_wrapper_deinit(void) {
    // Free allocated buffers
    if (s_rgb_buffer) {
        heap_caps_free(s_rgb_buffer);
        s_rgb_buffer = nullptr;
    }
    if (s_resized_buffer) {
        heap_caps_free(s_resized_buffer);
        s_resized_buffer = nullptr;
    }
    if (s_input_tensor) {
        heap_caps_free(s_input_tensor);
        s_input_tensor = nullptr;
    }

    // Mark as uninitialized
    s_initialized = false;
    ESP_LOGI(TAG, "Inference engine deinitialized");
}
