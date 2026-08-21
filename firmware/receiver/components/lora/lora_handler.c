/**
 * LoRa Handler Implementation
 * ESP-IDF Version - PoC Mode (Test Message Generator)
 * 
 * This is a stub implementation that generates test messages
 * instead of receiving real LoRa messages. This allows validation
 * of the Receiver -> Laptop -> Database pipeline without LoRa hardware.
 * 
 * For final implementation, replace this with RadioLib-based
 * or ESP-IDF SPI-based LoRa receive functionality.
 */

#include "lora_handler.h"
#include "message.h"
#include "config.h"  // For TEST_MESSAGE_INTERVAL_MS
#include "esp_log.h"
#include "string.h"
#include "freertos/FreeRTOS.h"  // Must be included before task.h
#include "freertos/task.h"  // For vTaskDelay, pdMS_TO_TICKS
#include <stdio.h>   // For vsnprintf, snprintf
#include <stdarg.h>  // For va_list, va_start, va_end

// Global instance
lora_handler_t g_lora = {0};

// ============================================================================
// STATIC HELPER FUNCTIONS
// ============================================================================

/**
 * @brief Check if debug output is enabled at specified level.
 */
static bool _lora_debug_enabled(debug_level_t level) {
    #if DEBUG_ENABLED
    return level <= DEBUG_LEVEL;
    #else
    return false;
    #endif
}

/**
 * @brief Log a debug message.
 */
static void _lora_log(debug_level_t level, const char* format, ...) {
    if (!_lora_debug_enabled(level)) return;
    
    char buffer[256];
    va_list args;
    va_start(args, format);
    vsnprintf(buffer, sizeof(buffer), format, args);
    va_end(args);
    
    switch (level) {
        case DEBUG_LEVEL_ERROR:
            ESP_LOGE(TAG_LORA, "%s", buffer);
            break;
        case DEBUG_LEVEL_WARNING:
            ESP_LOGW(TAG_LORA, "%s", buffer);
            break;
        case DEBUG_LEVEL_INFO:
            ESP_LOGI(TAG_LORA, "%s", buffer);
            break;
        case DEBUG_LEVEL_VERBOSE:
        default:
            ESP_LOGV(TAG_LORA, "%s", buffer);
            break;
    }
}

/**
 * @brief Generate a test message JSON string.
 * 
 * @param handler Pointer to lora_handler_t structure
 * @param message_index Index of message to generate
 * @return Pointer to allocated JSON string (caller must free)
 */
static char* _generate_test_message(lora_handler_t* handler, uint32_t message_index) {
    char* json = NULL;
    
    if (message_index % 2 == 0) {
        // Generate a results message
        float accuracy = 0.85f + (message_index % 3) * 0.05f; // 0.85, 0.90, 0.95
        char name[64];
        snprintf(name, sizeof(name), "TestInference_%lu", message_index / 2);
        json = message_generate_test_results(name, accuracy);
    } else {
        // Generate a rawData message with pattern
        char bitstring[MAX_BITSTRING_SIZE + 1];
        int length = 20 + (message_index % 5) * 10; // 20, 30, 40, 50, 60 bits
        if (length > MAX_BITSTRING_SIZE) {
            length = MAX_BITSTRING_SIZE;
        }
        
        for (int i = 0; i < length; i++) {
            bitstring[i] = (i % 2 == 0) ? '1' : '0';
        }
        bitstring[length] = '\0';
        
        json = message_generate_test_rawdata(bitstring);
    }
    
    return json;
}

// ============================================================================
// PUBLIC FUNCTIONS
// ============================================================================

bool lora_init(lora_handler_t* handler) {
    if (!handler) {
        _lora_log(DEBUG_LEVEL_ERROR, "Handler is NULL");
        return false;
    }
    
    memset(handler, 0, sizeof(lora_handler_t));
    
    #if TEST_MODE
    _lora_log(DEBUG_LEVEL_INFO, "LoRa handler in PoC mode - test message generator active");
    #else
    // For final implementation:
    // - Initialize SPI bus
    // - Reset RFM96W
    // - Configure LoRa parameters
    // - Set up interrupt handling
    _lora_log(DEBUG_LEVEL_INFO, "LoRa handler initialized (production mode)");
    #endif
    
    handler->initialized = true;
    return true;
}

void lora_deinit(lora_handler_t* handler) {
    if (!handler) return;
    
    handler->initialized = false;
    _lora_log(DEBUG_LEVEL_INFO, "LoRa handler deinitialized");
}

bool lora_available(lora_handler_t* handler) {
    if (!handler || !handler->initialized) {
        return false;
    }
    
    #if TEST_MODE
    // In PoC mode, always return true to generate test messages
    return true;
    #else
    // In production, check if RFM96W has a message available
    // This would be implemented with RadioLib or direct SPI reads
    return false; // Placeholder
    #endif
}

int lora_receive(lora_handler_t* handler, char* buffer, size_t buffer_size) {
    if (!handler || !handler->initialized || !buffer || buffer_size == 0) {
        handler->receive_errors++;
        _lora_log(DEBUG_LEVEL_ERROR, "Invalid parameters");
        return 0;
    }
    
    #if TEST_MODE
    // Generate a test message
    char* json = _generate_test_message(handler, handler->test_message_counter);
    if (!json) {
        handler->receive_errors++;
        return 0;
    }
    
    size_t json_len = strlen(json);
    if (json_len >= buffer_size) {
        handler->receive_errors++;
        _lora_log(DEBUG_LEVEL_ERROR, "Message too large for buffer");
        message_free(json);
        return 0;
    }
    
    memcpy(buffer, json, json_len);
    buffer[json_len] = '\0';
    
    handler->test_message_counter++;
    handler->messages_received++;
    
    _lora_log(DEBUG_LEVEL_VERBOSE, "Generated test message: %s", buffer);
    
    message_free(json);
    
    // Rate limit test messages
    vTaskDelay(pdMS_TO_TICKS(TEST_MESSAGE_INTERVAL_MS));
    
    return json_len;
    
    #else
    // Production implementation would go here
    // This would use RadioLib or ESP-IDF SPI to read from RFM96W
    return 0; // Placeholder
    #endif
}

bool lora_is_initialized(const lora_handler_t* handler) {
    if (!handler) return false;
    return handler->initialized;
}

uint32_t lora_get_test_counter(const lora_handler_t* handler) {
    if (!handler) return 0;
    return handler->test_message_counter;
}
