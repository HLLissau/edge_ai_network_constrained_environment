/**
 * UART Handler Header for Edge Device
 * ESP-IDF Version
 */

#ifndef UART_HANDLER_H
#define UART_HANDLER_H

#include <stdint.h>
#include <stdbool.h>
#include "driver/uart.h"

// UART handler structure
typedef struct {
    uart_port_t uart_num;
    int txd_pin;
    int rxd_pin;
    uint32_t baud_rate;
    bool initialized;
    uint32_t messages_sent;
    uint32_t send_errors;
} uart_handler_t;

// Global UART handler instance
extern uart_handler_t g_uart_debug;

// ============================================================================
// PUBLIC FUNCTIONS
// ============================================================================

/**
 * @brief Initialize UART handler.
 * 
 * @param handler Pointer to uart_handler_t structure
 * @param uart_num UART port number
 * @param txd_pin TXD pin number
 * @param rxd_pin RXD pin number
 * @param baud_rate Baud rate
 * @return true if successful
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
 * @brief Send a message via UART.
 * 
 * @param handler Pointer to uart_handler_t structure
 * @param message The message to send (without newline)
 * @return true if successful
 */
bool uart_send(uart_handler_t* handler, const char* message);

/**
 * @brief Send a message via UART with newline.
 * 
 * @param handler Pointer to uart_handler_t structure
 * @param message The message to send
 * @return true if successful
 */
bool uart_send_ln(uart_handler_t* handler, const char* message);

/**
 * @brief Flush UART transmitter.
 * 
 * @param handler Pointer to uart_handler_t structure
 */
void uart_handler_flush(uart_handler_t* handler);

/**
 * @brief Check if UART is initialized.
 * 
 * @param handler Pointer to uart_handler_t structure
 * @return true if initialized
 */
bool uart_is_initialized(const uart_handler_t* handler);

#endif // UART_HANDLER_H
