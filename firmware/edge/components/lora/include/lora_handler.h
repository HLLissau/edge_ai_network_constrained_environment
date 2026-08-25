/**
 * LoRa Handler Header for Edge Device
 * ESP-IDF Version
 * 
 * Handles LoRa transmission using RFM96W module via SPI.
 */

#ifndef LORA_HANDLER_H
#define LORA_HANDLER_H

#include <stdint.h>
#include <stdbool.h>
#include "config.h"

// LoRa handler structure
typedef struct {
    bool initialized;
    bool in_test_mode;
    uint32_t messages_sent;
    uint32_t send_errors;
    uint32_t test_message_counter;
} lora_handler_t;

// Global LoRa handler instance
extern lora_handler_t g_lora;

// ============================================================================
// PUBLIC FUNCTIONS
// ============================================================================

/**
 * @brief Initialize LoRa handler.
 * 
 * @param handler Pointer to lora_handler_t structure
 * @return true if successful
 */
bool lora_init(lora_handler_t* handler);

/**
 * @brief Deinitialize LoRa handler.
 * 
 * @param handler Pointer to lora_handler_t structure
 */
void lora_deinit(lora_handler_t* handler);

/**
 * @brief Check if LoRa is ready to transmit.
 * 
 * @param handler Pointer to lora_handler_t structure
 * @return true if ready
 */
bool lora_ready(lora_handler_t* handler);

/**
 * @brief Transmit a message via LoRa.
 * 
 * @param handler Pointer to lora_handler_t structure
 * @param message The JSON message to transmit
 * @return Number of bytes transmitted, or 0 on error
 */
int lora_transmit(lora_handler_t* handler, const char* message);

/**
 * @brief Check if LoRa is initialized.
 * 
 * @param handler Pointer to lora_handler_t structure
 * @return true if initialized
 */
bool lora_is_initialized(const lora_handler_t* handler);

/**
 * @brief Get send statistics.
 * 
 * @param handler Pointer to lora_handler_t structure
 * @return Number of messages sent
 */
uint32_t lora_get_messages_sent(const lora_handler_t* handler);

/**
 * @brief Get error count.
 * 
 * @param handler Pointer to lora_handler_t structure
 * @return Number of send errors
 */
uint32_t lora_get_send_errors(const lora_handler_t* handler);

/**
 * @brief Generate a test message and transmit it.
 * Used for PoC testing without actual LoRa hardware.
 * 
 * @param handler Pointer to lora_handler_t structure
 * @return true if successful
 */
bool lora_generate_and_transmit(lora_handler_t* handler);

/**
 * @brief Print LoRa error statistics.
 * 
 * @param handler Pointer to lora_handler_t structure
 */
void lora_print_stats(const lora_handler_t* handler);

#endif // LORA_HANDLER_H
