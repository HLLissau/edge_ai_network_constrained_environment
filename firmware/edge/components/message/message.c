/**
 * Message Implementation
 * ESP-IDF Version
 */
#include <stdio.h>
#include <stdarg.h>  // For va_list, va_start, va_end

#include "message.h"
#include "esp_log.h"
#include "cJSON.h"
#include "string.h"
#include "stdlib.h"
#include "time.h"

// ============================================================================
// STATIC HELPER FUNCTIONS
// ============================================================================

/**
 * @brief Check if debug output is enabled at specified level.
 */
static bool _message_debug_enabled(debug_level_t level) {
    #if DEBUG_ENABLED
    return level <= DEBUG_LEVEL;
    #else
    return false;
    #endif
}

/**
 * @brief Log a debug message.
 */
static void _message_log(debug_level_t level, const char* format, ...) {
    if (!_message_debug_enabled(level)) return;
    
    char buffer[256];
    va_list args;
    va_start(args, format);
    vsnprintf(buffer, sizeof(buffer), format, args);
    va_end(args);
    
    switch (level) {
        case DEBUG_LEVEL_ERROR:
            ESP_LOGE(TAG_MESSAGE, "%s", buffer);
            break;
        case DEBUG_LEVEL_WARNING:
            ESP_LOGW(TAG_MESSAGE, "%s", buffer);
            break;
        case DEBUG_LEVEL_INFO:
            ESP_LOGI(TAG_MESSAGE, "%s", buffer);
            break;
        case DEBUG_LEVEL_VERBOSE:
        default:
            ESP_LOGV(TAG_MESSAGE, "%s", buffer);
            break;
    }
}

// ============================================================================
// TIMESTAMP GENERATION
// ============================================================================

const char* message_get_timestamp(void) {
    static char timestamp[64];
    
    // Get current time
    time_t now;
    time(&now);
    struct tm timeinfo;
    
    // Use localtime for now (for PoC)
    // In production, sync with NTP or use RTC
    localtime_r(&now, &timeinfo);
    
    // Format as ISO 8601
    strftime(timestamp, sizeof(timestamp), "%Y-%m-%dT%H:%M:%SZ", &timeinfo);
    
    return timestamp;
}

// ============================================================================
// MESSAGE GENERATION
// ============================================================================

char* message_generate_results(const results_message_t* msg) {
    if (!msg || !msg->timestamp || !msg->name) {
        _message_log(DEBUG_LEVEL_ERROR, "Invalid results message");
        return NULL;
    }
    
    cJSON* root = cJSON_CreateObject();
    if (!root) {
        _message_log(DEBUG_LEVEL_ERROR, "Failed to create JSON object");
        return NULL;
    }
    
    // Add timestamp
    cJSON_AddStringToObject(root, "timestamp", msg->timestamp);
    
    // Add result object
    cJSON* result = cJSON_AddObjectToObject(root, "result");
    if (!result) {
        cJSON_Delete(root);
        return NULL;
    }
    
    cJSON_AddStringToObject(result, "Name", msg->name);
    cJSON_AddNumberToObject(result, "accuracy", msg->accuracy);
    
    char* json_str = cJSON_PrintUnformatted(root);
    cJSON_Delete(root);
    
    if (!json_str) {
        _message_log(DEBUG_LEVEL_ERROR, "Failed to print JSON");
        return NULL;
    }
    
    _message_log(DEBUG_LEVEL_VERBOSE, "Generated results: %s", json_str);
    return json_str;
}

char* message_generate_rawdata(const rawdata_message_t* msg) {
    if (!msg || !msg->timestamp || !msg->bitstring) {
        _message_log(DEBUG_LEVEL_ERROR, "Invalid rawdata message");
        return NULL;
    }
    
    // Validate bitstring size
    size_t bitstring_len = strlen(msg->bitstring);
    if (bitstring_len > MAX_BITSTRING_SIZE) {
        _message_log(DEBUG_LEVEL_WARNING, "Bitstring truncated from %u to %d", 
                    bitstring_len, MAX_BITSTRING_SIZE);
    }
    
    cJSON* root = cJSON_CreateObject();
    if (!root) {
        _message_log(DEBUG_LEVEL_ERROR, "Failed to create JSON object");
        return NULL;
    }
    
    cJSON_AddStringToObject(root, "timestamp", msg->timestamp);
    cJSON_AddStringToObject(root, "bitstring", msg->bitstring);
    cJSON_AddNumberToObject(root, "sizeOfBitstring", msg->sizeOfBitstring);
    
    char* json_str = cJSON_PrintUnformatted(root);
    cJSON_Delete(root);
    
    if (!json_str) {
        _message_log(DEBUG_LEVEL_ERROR, "Failed to print JSON");
        return NULL;
    }
    
    _message_log(DEBUG_LEVEL_VERBOSE, "Generated rawdata: %s", json_str);
    return json_str;
}

char* message_generate_test_results(const char* name, float accuracy) {
    results_message_t msg = {
        .timestamp = message_get_timestamp(),
        .name = name,
        .accuracy = accuracy
    };
    return message_generate_results(&msg);
}

char* message_generate_test_rawdata(const char* bitstring) {
    size_t len = strlen(bitstring);
    if (len > MAX_BITSTRING_SIZE) {
        _message_log(DEBUG_LEVEL_WARNING, "Test bitstring too long, truncating");
        len = MAX_BITSTRING_SIZE;
    }
    
    rawdata_message_t msg = {
        .timestamp = message_get_timestamp(),
        .bitstring = bitstring,
        .sizeOfBitstring = (int)len
    };
    return message_generate_rawdata(&msg);
}

// ============================================================================
// VALIDATION
// ============================================================================

bool message_validate_results(const char* json) {
    if (!json) return false;
    
    cJSON* root = cJSON_Parse(json);
    if (!root) {
        _message_log(DEBUG_LEVEL_WARNING, "Invalid JSON");
        return false;
    }
    
    // Check for timestamp
    cJSON* timestamp = cJSON_GetObjectItemCaseSensitive(root, "timestamp");
    if (!timestamp || !cJSON_IsString(timestamp)) {
        _message_log(DEBUG_LEVEL_WARNING, "Missing or invalid timestamp");
        cJSON_Delete(root);
        return false;
    }
    
    // Check for result object
    cJSON* result = cJSON_GetObjectItemCaseSensitive(root, "result");
    if (!result || !cJSON_IsObject(result)) {
        _message_log(DEBUG_LEVEL_WARNING, "Missing or invalid result object");
        cJSON_Delete(root);
        return false;
    }
    
    // Check for Name
    cJSON* name = cJSON_GetObjectItemCaseSensitive(result, "Name");
    if (!name || !cJSON_IsString(name)) {
        _message_log(DEBUG_LEVEL_WARNING, "Missing or invalid Name");
        cJSON_Delete(root);
        return false;
    }
    
    // Check for accuracy
    cJSON* accuracy = cJSON_GetObjectItemCaseSensitive(result, "accuracy");
    if (!accuracy || !cJSON_IsNumber(accuracy)) {
        _message_log(DEBUG_LEVEL_WARNING, "Missing or invalid accuracy");
        cJSON_Delete(root);
        return false;
    }
    
    cJSON_Delete(root);
    return true;
}

bool message_validate_rawdata(const char* json) {
    if (!json) return false;
    
    cJSON* root = cJSON_Parse(json);
    if (!root) {
        _message_log(DEBUG_LEVEL_WARNING, "Invalid JSON");
        return false;
    }
    
    // Check for timestamp
    cJSON* timestamp = cJSON_GetObjectItemCaseSensitive(root, "timestamp");
    if (!timestamp || !cJSON_IsString(timestamp)) {
        _message_log(DEBUG_LEVEL_WARNING, "Missing or invalid timestamp");
        cJSON_Delete(root);
        return false;
    }
    
    // Check for bitstring
    cJSON* bitstring = cJSON_GetObjectItemCaseSensitive(root, "bitstring");
    if (!bitstring || !cJSON_IsString(bitstring)) {
        _message_log(DEBUG_LEVEL_WARNING, "Missing or invalid bitstring");
        cJSON_Delete(root);
        return false;
    }
    
    // Check bitstring size
    size_t bitstring_len = strlen(bitstring->valuestring);
    if (bitstring_len > MAX_BITSTRING_SIZE) {
        _message_log(DEBUG_LEVEL_WARNING, "Bitstring exceeds max size");
        cJSON_Delete(root);
        return false;
    }
    
    // Check for sizeOfBitstring
    cJSON* size = cJSON_GetObjectItemCaseSensitive(root, "sizeOfBitstring");
    if (!size || !cJSON_IsNumber(size)) {
        _message_log(DEBUG_LEVEL_WARNING, "Missing or invalid sizeOfBitstring");
        cJSON_Delete(root);
        return false;
    }
    
    // Verify size matches
    if (bitstring_len != (size_t)size->valueint) {
        _message_log(DEBUG_LEVEL_WARNING, "Bitstring size mismatch");
        cJSON_Delete(root);
        return false;
    }
    
    cJSON_Delete(root);
    return true;
}

message_type_t message_get_type(const char* json) {
    if (!json) return MSG_TYPE_UNKNOWN;
    
    cJSON* root = cJSON_Parse(json);
    if (!root) {
        return MSG_TYPE_UNKNOWN;
    }
    
    if (cJSON_HasObjectItem(root, "result")) {
        cJSON_Delete(root);
        return MSG_TYPE_RESULTS;
    }
    
    if (cJSON_HasObjectItem(root, "bitstring")) {
        cJSON_Delete(root);
        return MSG_TYPE_RAWDATA;
    }
    
    cJSON_Delete(root);
    return MSG_TYPE_UNKNOWN;
}

// ============================================================================
// UTILITY FUNCTIONS
// ============================================================================

void message_free(char* json) {
    if (json) {
        free(json);
    }
}

char* message_strdup(const char* str) {
    if (!str) return NULL;
    
    size_t len = strlen(str) + 1;
    char* copy = malloc(len);
    if (copy) {
        memcpy(copy, str, len);
    }
    return copy;
}
