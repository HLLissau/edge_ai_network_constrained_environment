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

char* message_generate_image(const image_message_t* msg) {
    if (!msg || !msg->timestamp || !msg->encoding || !msg->data || msg->data_len == 0 ||
        msg->width == 0 || msg->height == 0) {
        _message_log(DEBUG_LEVEL_ERROR, "Invalid image message");
        return NULL;
    }

    static const char hex[] = "0123456789abcdef";
    char* encoded = malloc((msg->data_len * 2) + 1);
    if (!encoded) {
        _message_log(DEBUG_LEVEL_ERROR, "Failed to allocate image hex buffer");
        return NULL;
    }

    for (size_t i = 0; i < msg->data_len; ++i) {
        encoded[i * 2] = hex[(msg->data[i] >> 4) & 0x0F];
        encoded[(i * 2) + 1] = hex[msg->data[i] & 0x0F];
    }
    encoded[msg->data_len * 2] = '\0';

    cJSON* root = cJSON_CreateObject();
    if (!root) {
        free(encoded);
        _message_log(DEBUG_LEVEL_ERROR, "Failed to create image JSON object");
        return NULL;
    }

    cJSON_AddStringToObject(root, "timestamp", msg->timestamp);
    cJSON* image = cJSON_AddObjectToObject(root, "image");
    if (!image) {
        free(encoded);
        cJSON_Delete(root);
        return NULL;
    }

    cJSON_AddNumberToObject(image, "width", (double)msg->width);
    cJSON_AddNumberToObject(image, "height", (double)msg->height);
    cJSON_AddStringToObject(image, "encoding", msg->encoding);
    cJSON_AddNumberToObject(image, "bytes", (double)msg->data_len);
    cJSON_AddStringToObject(image, "data", encoded);

    free(encoded);

    char* json_str = cJSON_PrintUnformatted(root);
    cJSON_Delete(root);

    if (!json_str) {
        _message_log(DEBUG_LEVEL_ERROR, "Failed to print image JSON");
        return NULL;
    }

    _message_log(DEBUG_LEVEL_VERBOSE, "Generated image payload: %s", json_str);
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

// ============================================================================
// BUFFER-BASED MESSAGE GENERATION
// ============================================================================

bool message_generate_results_to_buffer(const results_message_t* msg,
                                          char* buffer, size_t buffer_size) {
    if (!msg || !msg->timestamp || !msg->name || !buffer || buffer_size == 0) {
        _message_log(DEBUG_LEVEL_ERROR, "Invalid parameters for buffer-based results generation");
        return false;
    }
    
    // Create JSON object
    cJSON* root = cJSON_CreateObject();
    if (!root) {
        _message_log(DEBUG_LEVEL_ERROR, "Failed to create JSON object");
        return false;
    }
    
    // Add fields
    cJSON_AddStringToObject(root, "timestamp", msg->timestamp);
    
    cJSON* result = cJSON_AddObjectToObject(root, "result");
    if (!result) {
        cJSON_Delete(root);
        return false;
    }
    
    cJSON_AddStringToObject(result, "Name", msg->name);
    cJSON_AddNumberToObject(result, "accuracy", msg->accuracy);
    
    // Print to buffer
    char* json_str = cJSON_PrintUnformatted(root);
    cJSON_Delete(root);
    
    if (!json_str) {
        _message_log(DEBUG_LEVEL_ERROR, "Failed to print JSON");
        return false;
    }
    
    // Copy to output buffer
    size_t len = strlen(json_str);
    if (len >= buffer_size) {
        free(json_str);
        _message_log(DEBUG_LEVEL_ERROR, "Buffer too small for results message");
        return false;
    }
    
    strcpy(buffer, json_str);
    free(json_str);
    
    _message_log(DEBUG_LEVEL_VERBOSE, "Generated results to buffer: %s", buffer);
    return true;
}

bool message_generate_test_results_to_buffer(const char* name, float accuracy,
                                               char* buffer, size_t buffer_size) {
    results_message_t msg = {
        .timestamp = message_get_timestamp(),
        .name = name,
        .accuracy = accuracy
    };
    return message_generate_results_to_buffer(&msg, buffer, buffer_size);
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

bool message_validate_image(const char* json) {
    if (!json) return false;

    cJSON* root = cJSON_Parse(json);
    if (!root) {
        _message_log(DEBUG_LEVEL_WARNING, "Invalid image JSON");
        return false;
    }

    cJSON* timestamp = cJSON_GetObjectItemCaseSensitive(root, "timestamp");
    cJSON* image = cJSON_GetObjectItemCaseSensitive(root, "image");
    if (!timestamp || !cJSON_IsString(timestamp) || !image || !cJSON_IsObject(image)) {
        cJSON_Delete(root);
        return false;
    }

    cJSON* width = cJSON_GetObjectItemCaseSensitive(image, "width");
    cJSON* height = cJSON_GetObjectItemCaseSensitive(image, "height");
    cJSON* encoding = cJSON_GetObjectItemCaseSensitive(image, "encoding");
    cJSON* bytes = cJSON_GetObjectItemCaseSensitive(image, "bytes");
    cJSON* data = cJSON_GetObjectItemCaseSensitive(image, "data");

    bool valid = width && cJSON_IsNumber(width) && width->valueint > 0 &&
                 height && cJSON_IsNumber(height) && height->valueint > 0 &&
                 encoding && cJSON_IsString(encoding) &&
                 bytes && cJSON_IsNumber(bytes) && bytes->valueint > 0 &&
                 data && cJSON_IsString(data) && strlen(data->valuestring) > 0;

    cJSON_Delete(root);
    return valid;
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

    if (cJSON_HasObjectItem(root, "image")) {
        cJSON_Delete(root);
        return MSG_TYPE_IMAGE;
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

size_t message_strlcpy(char* dst, const char* src, size_t dst_size) {
    if (!dst || !src || dst_size == 0) {
        return 0;
    }
    
    size_t src_len = strlen(src);
    size_t copy_len = (src_len < dst_size - 1) ? src_len : dst_size - 1;
    
    if (copy_len > 0) {
        memcpy(dst, src, copy_len);
    }
    dst[copy_len] = '\0';
    
    return copy_len;
}

// ============================================================================
// SINGLE-PARSE VALIDATION AND TYPE DETECTION
// ============================================================================

bool message_validate_results_structure(const cJSON* root) {
    if (!root) return false;
    
    // Check for timestamp
    cJSON* timestamp = cJSON_GetObjectItemCaseSensitive(root, "timestamp");
    if (!timestamp || !cJSON_IsString(timestamp)) {
        _message_log(DEBUG_LEVEL_WARNING, "Missing or invalid timestamp in results");
        return false;
    }
    
    // Check for result object
    cJSON* result = cJSON_GetObjectItemCaseSensitive(root, "result");
    if (!result || !cJSON_IsObject(result)) {
        _message_log(DEBUG_LEVEL_WARNING, "Missing or invalid result object");
        return false;
    }
    
    // Check for Name
    cJSON* name = cJSON_GetObjectItemCaseSensitive(result, "Name");
    if (!name || !cJSON_IsString(name)) {
        _message_log(DEBUG_LEVEL_WARNING, "Missing or invalid Name");
        return false;
    }
    
    // Check for accuracy
    cJSON* accuracy = cJSON_GetObjectItemCaseSensitive(result, "accuracy");
    if (!accuracy || !cJSON_IsNumber(accuracy)) {
        _message_log(DEBUG_LEVEL_WARNING, "Missing or invalid accuracy");
        return false;
    }
    
    return true;
}

bool message_validate_image_structure(const cJSON* root) {
    if (!root) return false;

    cJSON* timestamp = cJSON_GetObjectItemCaseSensitive(root, "timestamp");
    cJSON* image = cJSON_GetObjectItemCaseSensitive(root, "image");
    if (!timestamp || !cJSON_IsString(timestamp) || !image || !cJSON_IsObject(image)) {
        return false;
    }

    cJSON* width = cJSON_GetObjectItemCaseSensitive(image, "width");
    cJSON* height = cJSON_GetObjectItemCaseSensitive(image, "height");
    cJSON* encoding = cJSON_GetObjectItemCaseSensitive(image, "encoding");
    cJSON* bytes = cJSON_GetObjectItemCaseSensitive(image, "bytes");
    cJSON* data = cJSON_GetObjectItemCaseSensitive(image, "data");

    return width && cJSON_IsNumber(width) && width->valueint > 0 &&
           height && cJSON_IsNumber(height) && height->valueint > 0 &&
           encoding && cJSON_IsString(encoding) &&
           bytes && cJSON_IsNumber(bytes) && bytes->valueint > 0 &&
           data && cJSON_IsString(data) && strlen(data->valuestring) > 0;
}

message_validation_result_t message_validate_and_detect(const char* json) {
    message_validation_result_t result = {
        .type = MSG_TYPE_UNKNOWN,
        .is_valid = false,
        .has_timestamp = false,
        .is_json_valid = false
    };
    
    if (!json) {
        _message_log(DEBUG_LEVEL_WARNING, "NULL JSON input");
        return result;
    }
    
    cJSON* root = cJSON_Parse(json);
    if (!root) {
        _message_log(DEBUG_LEVEL_WARNING, "Invalid JSON syntax");
        return result;
    }
    
    result.is_json_valid = true;
    
    // Check for timestamp (common to both types)
    cJSON* timestamp = cJSON_GetObjectItemCaseSensitive(root, "timestamp");
    if (timestamp && cJSON_IsString(timestamp)) {
        result.has_timestamp = true;
    }
    
    // Determine type and validate
    if (cJSON_HasObjectItem(root, "result")) {
        result.type = MSG_TYPE_RESULTS;
        result.is_valid = message_validate_results_structure(root);
    } else if (cJSON_HasObjectItem(root, "image")) {
        result.type = MSG_TYPE_IMAGE;
        result.is_valid = message_validate_image_structure(root);
    } else {
        result.type = MSG_TYPE_UNKNOWN;
        // Unknown message types are considered valid for forwarding
        result.is_valid = true;
        _message_log(DEBUG_LEVEL_WARNING, "Unknown message type, will forward anyway");
    }
    
    cJSON_Delete(root);
    return result;
}
