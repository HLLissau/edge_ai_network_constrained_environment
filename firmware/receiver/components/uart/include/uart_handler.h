/**
 * UART Handler
 * ESP-IDF Version
 * 
 * Abstraction layer for UART communication between receiver and laptop.
 * Uses ESP-IDF driver API for robust UART communication.
 */

#pragma once

#include <stdbool.h>
#include <stdint.h>
#include "driver/uart.h"
#include "config.h"

// ============================================================================
// TYPE DEFINITIONS
// ============================================================================

typedef struct {
    uart_port_t uart_num;
    int txd_pin;
    int rxd_pin;
    int rts_pin;
    int cts_pin;
    uint32_t baud_rate;
    bool initialized;
    uint32_t messages_sent;
    uint32_t send_errors;
} uart_handler_t;

// ============================================================================
// FUNCTION PROTOTYPES
// ============================================================================

/**
 * @brief Initialize UART handler.
 * 
 * @param handler Pointer to uart_handler_t structure
 * @param uart_num UART port number
 * @param txd_pin TXD pin number
 * @param rxd_pin RXD pin number
 * @param baud_rate Baud rate
 * @return true if initialization successful
 */
bool uart_init(uart_handler_t* handler, uart_port_t uart_num, 
              int txd_pin, int rxd_pin, uint32_t baud_rate);

/**
 * @brief Deinitialize UART handler.
 * 
 * @param handler Pointer to uart_handler_t structure
 */
void uart_deinit(uart_handler_t* handler);

/**
 * @brief Send a message over UART.
 * 
 * @param handler Pointer to uart_handler_t structure
 * @param message Message to send (null-terminated string)
 * @return true if message was sent successfully
 */
bool uart_send(uart_handler_t* handler, const char* message);

/**
 * @brief Send a message over UART with newline.
 * 
 * @param handler Pointer to uart_handler_t structure
 * @param message Message to send
 * @return true if message was sent successfully
 */
bool uart_send_ln(uart_handler_t* handler, const char* message);

/**
 * @brief Check if UART is ready for writing.
 * 
 * @param handler Pointer to uart_handler_t structure
 * @return true if ready
 */
bool uart_is_ready(uart_handler_t* handler);

/**
 * @brief Flush UART output buffer.
 * 
 * @param handler Pointer to uart_handler_t structure
 */
void uart_flush(uart_handler_t* handler);

/**
 * @brief Get the UART port number.
 * 
 * @param handler Pointer to uart_handler_t structure
 * @return UART port number
 */
uart_port_t uart_get_port(uart_handler_t* handler);

// ============================================================================
// GLOBAL INSTANCE
// ============================================================================

/**
 * @brief Global UART handler instance for receiver -> laptop communication.
 */
extern uart_handler_t g_uart_laptop;
