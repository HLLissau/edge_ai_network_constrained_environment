/**
 * Message Definitions and Helpers
 * ESP-IDF Version
 * 
 * Defines message types, serialization, and validation for receiver.
 * Uses cJSON for JSON handling (lightweight, no C++ dependencies).
 */

#pragma once

#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>
#include "config.h"

// Forward declaration for cJSON
#ifndef CJSON_H
typedef struct cJSON cJSON;
#endif

// ============================================================================
// MESSAGE STRUCTURES
// ============================================================================

/**
 * @brief Results message structure.
 * Matches: {"timestamp": "string", "result": {"Name": "string", "accuracy": number}}
 */
typedef struct {
    const char* timestamp;
    const char* name;
    float accuracy;
} results_message_t;

/**
 * @brief Raw data message structure.
 * Matches: {"timestamp": "string", "bitstring": "string", "sizeOfBitstring": int}
 */
typedef struct {
    const char* timestamp;
    const char* bitstring;
    int sizeOfBitstring;
} rawdata_message_t;

// ============================================================================
// MESSAGE VALIDATION RESULT
// ============================================================================

/**
 * @brief Result of message validation and type detection.
 * 
 * This structure holds the result of a single JSON parse operation,
 * avoiding the need for multiple parses when both type detection and
 * validation are needed.
 */
typedef struct {
    message_type_t type;      ///< Detected message type
    bool is_valid;             ///< Whether the message is valid
    bool has_timestamp;       ///< Whether timestamp field exists
    bool is_json_valid;       ///< Whether JSON parsing succeeded
} message_validation_result_t;

// ============================================================================
// FUNCTION PROTOTYPES - MESSAGE GENERATION
// ============================================================================

/**
 * @brief Generate a results message JSON string.
 * 
 * @param msg Results message structure
 * @return Pointer to allocated JSON string (caller must free with message_free)
 */
char* message_generate_results(const results_message_t* msg);

/**
 * @brief Generate a results message JSON string into a buffer.
 * 
 * Buffer-based version for embedded systems to avoid heap allocation.
 * 
 * @param msg Results message structure
 * @param buffer Output buffer
 * @param buffer_size Size of output buffer
 * @return true if successful, false on error or buffer too small
 */
bool message_generate_results_to_buffer(const results_message_t* msg,
                                          char* buffer, size_t buffer_size);

/**
 * @brief Generate a rawData message JSON string.
 * 
 * @param msg Raw data message structure
 * @return Pointer to allocated JSON string (caller must free with message_free)
 */
char* message_generate_rawdata(const rawdata_message_t* msg);

/**
 * @brief Generate a rawData message JSON string into a buffer.
 * 
 * Buffer-based version for embedded systems to avoid heap allocation.
 * 
 * @param msg Raw data message structure
 * @param buffer Output buffer
 * @param buffer_size Size of output buffer
 * @return true if successful, false on error or buffer too small
 */
bool message_generate_rawdata_to_buffer(const rawdata_message_t* msg,
                                          char* buffer, size_t buffer_size);

/**
 * @brief Generate a test results message with auto-generated timestamp.
 * 
 * @param name Inference name
 * @param accuracy Accuracy value (0.0-1.0)
 * @return Pointer to allocated JSON string (caller must free with message_free)
 */
char* message_generate_test_results(const char* name, float accuracy);

/**
 * @brief Generate a test rawData message with auto-generated timestamp.
 * 
 * @param bitstring The bitstring data
 * @return Pointer to allocated JSON string (caller must free with message_free)
 */
char* message_generate_test_rawdata(const char* bitstring);

/**
 * @brief Generate a test results message into a buffer.
 * 
 * @param name Inference name
 * @param accuracy Accuracy value (0.0-1.0)
 * @param buffer Output buffer
 * @param buffer_size Size of output buffer
 * @return true if successful
 */
bool message_generate_test_results_to_buffer(const char* name, float accuracy,
                                               char* buffer, size_t buffer_size);

/**
 * @brief Generate a test rawData message into a buffer.
 * 
 * @param bitstring The bitstring data
 * @param buffer Output buffer
 * @param buffer_size Size of output buffer
 * @return true if successful
 */
bool message_generate_test_rawdata_to_buffer(const char* bitstring,
                                               char* buffer, size_t buffer_size);

// ============================================================================
// FUNCTION PROTOTYPES - TIMESTAMP
// ============================================================================

/**
 * @brief Get current ISO 8601 timestamp string.
 * 
 * @return Pointer to static buffer with timestamp (not thread-safe)
 */
const char* message_get_timestamp(void);

// ============================================================================
// FUNCTION PROTOTYPES - VALIDATION
// ============================================================================

/**
 * @brief Validate a results message JSON string.
 * 
 * @param json JSON string to validate
 * @return true if valid
 */
bool message_validate_results(const char* json);

/**
 * @brief Validate a rawData message JSON string.
 * 
 * @param json JSON string to validate
 * @return true if valid
 */
bool message_validate_rawdata(const char* json);

/**
 * @brief Validate and detect message type in a single JSON parse.
 * 
 * This function parses the JSON once and performs both type detection
 * and validation, which is more efficient than calling message_get_type()
 * followed by separate validation functions.
 * 
 * @param json JSON string to validate and detect
 * @return message_validation_result_t containing type and validity
 */
message_validation_result_t message_validate_and_detect(const char* json);

/**
 * @brief Determine message type from JSON string.
 * 
 * @param json JSON string
 * @return message_type_t enum value
 */
message_type_t message_get_type(const char* json);

// ============================================================================
// FUNCTION PROTOTYPES - VALIDATION HELPERS
// ============================================================================

/**
 * @brief Validate results message structure (internal helper).
 * 
 * This is used by message_validate_and_detect to validate structure after parsing.
 * 
 * @param root Parsed cJSON root object
 * @return true if valid
 */
bool message_validate_results_structure(const cJSON* root);

/**
 * @brief Validate rawdata message structure (internal helper).
 * 
 * This is used by message_validate_and_detect to validate structure after parsing.
 * 
 * @param root Parsed cJSON root object
 * @return true if valid
 */
bool message_validate_rawdata_structure(const cJSON* root);

// ============================================================================
// UTILITY FUNCTIONS
// ============================================================================

/**
 * @brief Free memory allocated by message generation functions.
 * 
 * @param json JSON string to free
 */
void message_free(char* json);

/**
 * @brief Duplicate a string.
 * 
 * @param str String to duplicate
 * @return Pointer to allocated copy (caller must free with message_free)
 */
char* message_strdup(const char* str);

/**
 * @brief Copy a string safely with length limit.
 * 
 * @param dst Destination buffer
 * @param src Source string
 * @param dst_size Size of destination buffer
 * @return Number of characters copied (excluding null terminator)
 */
size_t message_strlcpy(char* dst, const char* src, size_t dst_size);
