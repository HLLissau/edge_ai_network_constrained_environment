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
#include "message_protocol.h"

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
 * @brief Image message structure.
 * Encodes a raw camera frame as a JSON string using a hex representation of the bytes.
 */
typedef struct {
    const char* timestamp;
    uint32_t width;
    uint32_t height;
    const char* encoding;
    const uint8_t* data;
    size_t data_len;
} image_message_t;

// ============================================================================
// MESSAGE TYPE ENUM
// ============================================================================

/**
 * @brief Message type enumeration.
 */
typedef enum {
    MSG_TYPE_UNKNOWN = 0,
    MSG_TYPE_RESULTS = 1,
    MSG_TYPE_IMAGE = 2
} message_type_t;

/**
 * @brief A single LoRa fragment packet ready for transmit.
 */
typedef message_protocol_fragment_t message_fragment_t;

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
 * @brief Generate an image message JSON string from raw camera bytes.
 *
 * @param msg Image message structure
 * @return Pointer to allocated JSON string (caller must free)
 */
char* message_generate_image(const image_message_t* msg);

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
 * @brief Validate an image message JSON string.
 *
 * @param json JSON string to validate
 * @return true if valid
 */
bool message_validate_image(const char* json);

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
