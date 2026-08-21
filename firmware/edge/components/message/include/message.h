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
// MESSAGE TYPE ENUM
// ============================================================================

/**
 * @brief Message type enumeration.
 */
typedef enum {
    MSG_TYPE_UNKNOWN = 0,
    MSG_TYPE_RESULTS = 1,
    MSG_TYPE_RAWDATA = 2
} message_type_t;

// ============================================================================
// FUNCTION PROTOTYPES
// ============================================================================

/**
 * @brief Generate a results message JSON string.
 * 
 * @param msg Results message structure
 * @return Pointer to allocated JSON string (caller must free)
 */
char* message_generate_results(const results_message_t* msg);

/**
 * @brief Generate a rawData message JSON string.
 * 
 * @param msg Raw data message structure
 * @return Pointer to allocated JSON string (caller must free)
 */
char* message_generate_rawdata(const rawdata_message_t* msg);

/**
 * @brief Generate a test results message with auto-generated timestamp.
 * 
 * @param name Inference name
 * @param accuracy Accuracy value (0.0-1.0)
 * @return Pointer to allocated JSON string (caller must free)
 */
char* message_generate_test_results(const char* name, float accuracy);

/**
 * @brief Generate a test rawData message with auto-generated timestamp.
 * 
 * @param bitstring The bitstring data
 * @return Pointer to allocated JSON string (caller must free)
 */
char* message_generate_test_rawdata(const char* bitstring);

/**
 * @brief Get current ISO 8601 timestamp string.
 * 
 * @return Pointer to static buffer with timestamp (not thread-safe)
 */
const char* message_get_timestamp(void);

// ============================================================================
// VALIDATION FUNCTIONS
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
 * @brief Determine message type from JSON string.
 * 
 * @param json JSON string
 * @return message_type_t enum value
 */
message_type_t message_get_type(const char* json);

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
 * @return Pointer to allocated copy (caller must free)
 */
char* message_strdup(const char* str);
