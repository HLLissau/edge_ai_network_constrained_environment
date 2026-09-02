/**
 * UART Handler Implementation
 * ESP-IDF Version
 */

#include "uart_handler.h"
#include "esp_log.h"
#include "string.h"
#include <stdio.h>   // For vsnprintf
#include <stdarg.h>  // For va_list, va_start, va_end

// Global instance
uart_handler_t g_uart_laptop = {0};

// ============================================================================
// STATIC HELPER FUNCTIONS
// ============================================================================

/**
 * @brief Check if debug output is enabled at specified level.
 */
static bool _uart_debug_enabled(debug_level_t level) {
    #if DEBUG_ENABLED
    return level <= DEBUG_LEVEL;
    #else
    return false;
    #endif
}

/**
 * @brief Log a debug message.
 */
static void _uart_log(debug_level_t level, const char* format, ...) {
    if (!_uart_debug_enabled(level)) return;
    
    char buffer[256];
    va_list args;
    va_start(args, format);
    vsnprintf(buffer, sizeof(buffer), format, args);
    va_end(args);
    
    switch (level) {
        case DEBUG_LEVEL_ERROR:
            ESP_LOGE(TAG_UART, "%s", buffer);
            break;
        case DEBUG_LEVEL_WARNING:
            ESP_LOGW(TAG_UART, "%s", buffer);
            break;
        case DEBUG_LEVEL_INFO:
            ESP_LOGI(TAG_UART, "%s", buffer);
            break;
        case DEBUG_LEVEL_VERBOSE:
        default:
            ESP_LOGV(TAG_UART, "%s", buffer);
            break;
    }
}

// ============================================================================
// PUBLIC FUNCTIONS
// ============================================================================

bool uart_init(uart_handler_t* handler, uart_port_t uart_num, 
              int txd_pin, int rxd_pin, uint32_t baud_rate) {
    if (!handler) {
        _uart_log(DEBUG_LEVEL_ERROR, "Handler is NULL");
        return false;
    }
    
    // Store configuration
    handler->uart_num = uart_num;
    handler->txd_pin = txd_pin;
    handler->rxd_pin = rxd_pin;
    handler->rts_pin = UART_PIN_NO_CHANGE;
    handler->cts_pin = UART_PIN_NO_CHANGE;
    handler->baud_rate = baud_rate;
    handler->initialized = false;
    handler->messages_sent = 0;
    handler->send_errors = 0;
    
    // Configure UART
    uart_config_t uart_config = {
        .baud_rate = baud_rate,
        .data_bits = UART_DATA_8_BITS,
        .parity = UART_PARITY_DISABLE,
        .stop_bits = UART_STOP_BITS_1,
        .flow_ctrl = UART_HW_FLOWCTRL_DISABLE,
        .source_clk = UART_SCLK_APB,
    };
    
    // Install UART driver
    esp_err_t ret = uart_driver_install(uart_num, 4096, 0, 0, NULL, 0);
    if (ret != ESP_OK) {
        _uart_log(DEBUG_LEVEL_ERROR, "Failed to install UART driver: %s", esp_err_to_name(ret));
        return false;
    }
    
    // Configure UART parameters
    ret = uart_param_config(uart_num, &uart_config);
    if (ret != ESP_OK) {
        _uart_log(DEBUG_LEVEL_ERROR, "Failed to configure UART: %s", esp_err_to_name(ret));
        uart_driver_delete(uart_num);
        return false;
    }
    
    // Set UART pins
    ret = uart_set_pin(uart_num, txd_pin, rxd_pin, handler->rts_pin, handler->cts_pin);
    if (ret != ESP_OK) {
        _uart_log(DEBUG_LEVEL_ERROR, "Failed to set UART pins: %s", esp_err_to_name(ret));
        uart_driver_delete(uart_num);
        return false;
    }
    
    // Set pattern detection for newline (for reading)
    // We use readline in laptop receiver, but for sending we just need to send with newline
    
    handler->initialized = true;
    
    _uart_log(DEBUG_LEVEL_INFO, "Initialized UART%u at %lu baud (TX: %d, RX: %d)", 
              uart_num, baud_rate, txd_pin, rxd_pin);
    
    return true;
}

void uart_deinit(uart_handler_t* handler) {
    if (!handler || !handler->initialized) {
        return;
    }
    
    uart_driver_delete(handler->uart_num);
    handler->initialized = false;
    
    _uart_log(DEBUG_LEVEL_INFO, "Deinitialized UART%u", handler->uart_num);
}

bool uart_send_bytes(uart_handler_t* handler, const uint8_t* data, size_t length) {
    if (!handler || !handler->initialized || !data || length == 0) {
        if (handler) {
            handler->send_errors++;
        }
        _uart_log(DEBUG_LEVEL_ERROR, "Invalid handler or data");
        return false;
    }

    int bytes_written = uart_write_bytes(handler->uart_num, data, length);
    
    if (bytes_written == length) {
        handler->messages_sent++;
        _uart_log(DEBUG_LEVEL_VERBOSE, "Sent %d bytes", bytes_written);
        return true;
    } else if (bytes_written > 0) {
        // Partial write - this can happen with flow control
        handler->messages_sent++;
        _uart_log(DEBUG_LEVEL_WARNING, "Partial write: %d/%d bytes", bytes_written, length);
        return true;
    } else {
        handler->send_errors++;
        _uart_log(DEBUG_LEVEL_ERROR, "Failed to write to UART");
        return false;
    }
}

bool uart_send(uart_handler_t* handler, const char* message) {
    return message != NULL && uart_send_bytes(handler, (const uint8_t*)message, strlen(message));
}

bool uart_send_ln(uart_handler_t* handler, const char* message) {
    if (!uart_send(handler, message)) {
        return false;
    }
    
    // Send newline character for line-delimited JSON
    const char newline = '\n';
    int bytes_written = uart_write_bytes(handler->uart_num, &newline, 1);
    
    if (bytes_written != 1) {
        handler->send_errors++;
        _uart_log(DEBUG_LEVEL_ERROR, "Failed to send newline");
        return false;
    }
    
    return true;
}

void uart_handler_flush(uart_handler_t* handler) {
    if (!handler || !handler->initialized) {
        return;
    }
    
    uart_wait_tx_done(handler->uart_num, pdMS_TO_TICKS(1000));
}

uart_port_t uart_get_port(uart_handler_t* handler) {
    if (!handler) {
        return UART_NUM_MAX;
    }
    return handler->uart_num;
}
