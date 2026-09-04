/**
 * Inference Wrapper Implementation
 * C-compatible API for AI inference
 * 
 * Wraps the TensorFlow Lite Micro inference code in a C-compatible interface.
 */

#include <string.h>
#include "esp_heap_caps.h"
#include "camera.h"
#include "image_preprocess.h"
#include "face_id_inference.h"
#include "inference_wrapper.h"
#include "inference.h"
#include "models.h"
#include "esp_log.h"

static const char* TAG = "InferenceWrapper";

// Class names for the model
// Since NUM_CLASSES is 1 for the first model, we'll use a simple name
// For models2 with NUM_CLASSES2=4, we'd have multiple classes
#define FRAME_SIZE (FRAME_W * FRAME_H * 2)
#define IMAGE_SIZE (IMAGE_WIDTH * IMAGE_HEIGHT)
#define IMAGE_SIZE2 (IMAGE_WIDTH2 * IMAGE_HEIGHT2)

static uint8_t *s_frame_buffer;
static uint8_t *s_rgb_buffer;
static uint8_t *s_resized_buffer;
static uint8_t *s_resized_id_buffer;
static int8_t *s_input_tensor;
static int8_t *s_input_tensor_id;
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
    
    if (!camera_init() || !inference_init() || !face_id_init()) {
        ESP_LOGE(TAG, "Failed to initialize inference engine");
        return false;
    }

    s_frame_buffer = static_cast<uint8_t *>(heap_caps_malloc(FRAME_SIZE, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
    s_rgb_buffer = static_cast<uint8_t *>(heap_caps_malloc(FRAME_W * FRAME_H * 3, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
    s_resized_buffer = static_cast<uint8_t *>(heap_caps_malloc(IMAGE_SIZE * 3, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
    s_resized_id_buffer = static_cast<uint8_t *>(heap_caps_malloc(IMAGE_SIZE2 * 3, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
    s_input_tensor = static_cast<int8_t *>(heap_caps_malloc(IMAGE_SIZE * 3, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
    s_input_tensor_id = static_cast<int8_t *>(heap_caps_malloc(IMAGE_SIZE2 * 3, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));

    if (!s_frame_buffer || !s_rgb_buffer || !s_resized_buffer ||
        !s_resized_id_buffer || !s_input_tensor || !s_input_tensor_id) {
        ESP_LOGE(TAG, "Failed to allocate inference buffers");
        return false;
    }

    s_initialized = true;
    ESP_LOGI(TAG, "Inference engine initialized successfully");
    return true;
}

extern "C" bool inference_wrapper_run(inference_result_t* result) {
    if (!s_initialized) {
        ESP_LOGE(TAG, "Inference engine not initialized. Call inference_wrapper_init() first.");
        return false;
    }

    if (!result) {
        ESP_LOGE(TAG, "Result pointer is NULL");
        return false;
    }

    if (!camera_capture_frame(s_frame_buffer)) {
        result->class_name = s_error_name;
        result->accuracy = 0.0f;
        return false;
    }

    image_preprocess(s_frame_buffer, s_rgb_buffer, s_resized_buffer,
                     s_resized_id_buffer, s_input_tensor, s_input_tensor_id);
    inference_set_input(s_input_tensor);

    float face_prob = 0.0f;
    
    if (!inference_predict_binary(&face_prob)) {
        ESP_LOGE(TAG, "Inference failed");
        result->class_name = s_error_name;
        result->accuracy = 0.0f;
        return false;
    }

    if (face_prob > 0.5f) {
        result->class_name = "No-face";
        result->accuracy = face_prob;
    } else {
        face_id_set_input(s_input_tensor_id);
        float face_id_scores[NUM_CLASSES2] = {0};
        if (!face_id_predict(face_id_scores)) {
            result->class_name = s_error_name;
            result->accuracy = 0.0f;
            return false;
        }

        int best_class = 0;
        for (int i = 1; i < NUM_CLASSES2; ++i) {
            if (face_id_scores[i] > face_id_scores[best_class]) {
                best_class = i;
            }
        }
        result->class_name = face_id_class_name(best_class);
        result->accuracy = face_id_scores[best_class];
    }

    ESP_LOGI(TAG, "Inference result: class=%s, accuracy=%.4f", 
             result->class_name, result->accuracy);
    
    return true;
}

extern "C" void inference_wrapper_deinit(void) {
    // For now, we don't have a deinit function in the base inference code
    // Just mark as uninitialized
    s_initialized = false;
    ESP_LOGI(TAG, "Inference engine deinitialized");
}
