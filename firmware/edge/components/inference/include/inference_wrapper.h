/**
 * Inference Wrapper Header
 * C-compatible API for AI inference
 * 
 * Provides a simple C interface to run AI inference and get results.
 */

#ifndef INFERENCE_WRAPPER_H
#define INFERENCE_WRAPPER_H

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

// ============================================================================
// INFERENCE RESULT STRUCTURE
// ============================================================================

/**
 * @brief Inference result structure.
 * Contains the predicted class name and accuracy.
 */
typedef struct {
    const char* class_name;   // Name of the predicted class
    float accuracy;          // Confidence score (0.0 to 1.0)
} inference_result_t;

// ============================================================================
// PUBLIC FUNCTIONS
// ============================================================================

/**
 * @brief Initialize the inference engine.
 * 
 * @return true if initialization was successful, false otherwise.
 */
bool inference_wrapper_init(void);

/**
 * @brief Run inference on test/dummy data.
 * 
 * This function runs inference using internally generated test data.
 * For production, this would be replaced with actual sensor data.
 * 
 * @param result Pointer to store the inference result (class name and accuracy)
 * @return true if inference was successful, false otherwise.
 */
bool inference_wrapper_run(const uint8_t* frame_buffer, inference_result_t* result);

/**
 * @brief Deinitialize the inference engine.
 */
void inference_wrapper_deinit(void);

#ifdef __cplusplus
}
#endif

#endif // INFERENCE_WRAPPER_H
