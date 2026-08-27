/**
 * Inference Wrapper Implementation
 * C-compatible API for AI inference
 * 
 * Wraps the TensorFlow Lite Micro inference code in a C-compatible interface.
 */

#include <string.h>
#include "inference_wrapper.h"
#include "inference.h"
#include "models.h"
#include "esp_log.h"

static const char* TAG = "InferenceWrapper";

// Class names for the model
// Since NUM_CLASSES is 1 for the first model, we'll use a simple name
// For models2 with NUM_CLASSES2=4, we'd have multiple classes
static const char* CLASS_NAMES[] = {
    "Person",        // Class 0
    "NoPerson",      // Class 1
    "Unknown",       // Class 2 (fallback)
    "Error"          // Class 3 (error state)
};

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

    // For now, use a simple binary classification approach
    // The existing model appears to be binary (NUM_CLASSES = 1)
    // We'll use the binary prediction function
    float face_prob = 0.0f;
    
    if (!inference_predict_binary(&face_prob)) {
        ESP_LOGE(TAG, "Inference failed");
        result->class_name = CLASS_NAMES[3];  // Error
        result->accuracy = 0.0f;
        return false;
    }

    // Determine class based on probability threshold
    // For binary classification: if face_prob > 0.5, it's a face/person
    if (face_prob > 0.5f) {
        result->class_name = CLASS_NAMES[0];  // Person
        result->accuracy = face_prob;
    } else {
        result->class_name = CLASS_NAMES[1];  // NoPerson
        result->accuracy = 1.0f - face_prob;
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
