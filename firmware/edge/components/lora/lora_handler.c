/**
 * LoRa Handler Implementation for Edge Device
 * ESP-IDF Version - PoC Mode (Test Message Generator)
 * 
 * This is a stub implementation that generates test messages
 * instead of transmitting real LoRa messages. This allows validation
 * of the Edge Device without LoRa hardware.
 * 
 * For final implementation, replace this with RadioLib-based
 * or ESP-IDF SPI-based LoRa transmission functionality.
 */

#include "lora_handler.h"
#include "message.h"
#include "config.h"
#include "esp_log.h"
#include "string.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include <stdio.h>
#include <stdarg.h>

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
    
    // Alternate between results and rawData messages
    if (message_index % 2 == 0) {
        // Generate a results message
        float accuracy = 0.85f + (message_index % 3) * 0.05f; // 0.85, 0.90, 0.95
        char name[64];
        snprintf(name, sizeof(name), "EdgeInference_%lu", message_index / 2);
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
    
    // For PoC mode, we'll use UART to simulate LoRa transmission
    // In production, this would initialize the RFM96W module
    #ifndef TEST_MODE
    _lora_log(DEBUG_LEVEL_INFO, "LoRa handler in PoC mode - UART simulation active");
    #else
    _lora_log(DEBUG_LEVEL_INFO, "LoRa handler in production mode");
    #endif
    
    handler->initialized = true;
    handler->in_test_mode = true; // For PoC, always use test mode
    return true;
}

void lora_deinit(lora_handler_t* handler) {
    if (!handler) return;
    
    handler->initialized = false;
    _lora_log(DEBUG_LEVEL_INFO, "LoRa handler deinitialized");
}

bool lora_ready(lora_handler_t* handler) {
    if (!handler || !handler->initialized) {
        return false;
    }
    return true;
}

int lora_transmit(lora_handler_t* handler, const char* message) {
    if (!handler || !handler->initialized || !message) {
        handler->send_errors++;
        _lora_log(DEBUG_LEVEL_ERROR, "Invalid parameters");
        return 0;
    }
    
    #ifdef TEST_MODE
    // In PoC mode, simulate transmission via UART
    // In production, this would transmit via RFM96W
    
    // For now, just log that we would transmit
    size_t msg_len = strlen(message);
    handler->messages_sent++;
    
    _lora_log(DEBUG_LEVEL_VERBOSE, "PoC: Would transmit %d bytes: %s", msg_len, message);
    
    // Simulate transmission time
    vTaskDelay(pdMS_TO_TICKS(10));
    
    return msg_len;
    #else
    // Production implementation would go here
    // This would use RadioLib or ESP-IDF SPI to transmit via RFM96W
    return 0; // Placeholder
    #endif
}

bool lora_is_initialized(const lora_handler_t* handler) {
    if (!handler) return false;
    return handler->initialized;
}

uint32_t lora_get_messages_sent(const lora_handler_t* handler) {
    if (!handler) return 0;
    return handler->messages_sent;
}

uint32_t lora_get_send_errors(const lora_handler_t* handler) {
    if (!handler) return 0;
    return handler->send_errors;
}

// ============================================================================
// TEST MODE FUNCTIONS (for PoC)
// ============================================================================

/**
 * @brief Generate a test message and transmit it.
 * Used for PoC testing without actual LoRa hardware.
 */
bool lora_generate_and_transmit(lora_handler_t* handler) {
    if (!handler || !handler->initialized) {
        return false;
    }
    
    char* json = _generate_test_message(handler, handler->test_message_counter);
    if (!json) {
        handler->send_errors++;
        return false;
    }
    
    size_t json_len = strlen(json);
    if (json_len > MAX_MESSAGE_SIZE) {
        handler->send_errors++;
        _lora_log(DEBUG_LEVEL_ERROR, "Message too large");
        message_free(json);
        return false;
    }
    
    // In PoC mode, we simulate transmission via UART
    // The actual UART sending will be handled by the main application
    handler->test_message_counter++;
    
    // Print the message that would be transmitted
    printf("%s\n", json);
    
    message_free(json);
    return true;
}
