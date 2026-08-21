/**
 * LoRa Handler
 * ESP-IDF Version
 * 
 * Abstraction layer for RFM96W LoRa module.
 * For PoC: Generates test messages instead of receiving real LoRa.
 * For Production: Will use RadioLib or ESP-IDF SPI to communicate with RFM96W.
 */

#pragma once

#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>
#include "config.h"

// ============================================================================
// TYPE DEFINITIONS
// ============================================================================

/**
 * @brief LoRa handler state structure.
 */
typedef struct {
    bool initialized;
    uint32_t test_message_counter;
    uint32_t messages_received;
    uint32_t receive_errors;
} lora_handler_t;

// ============================================================================
// FUNCTION PROTOTYPES
// ============================================================================

/**
 * @brief Initialize LoRa handler.
 * 
 * In PoC mode: Initializes test message generator.
 * In production: Initializes RFM96W module via SPI.
 * 
 * @param handler Pointer to lora_handler_t structure
 * @return true if initialization successful
 */
bool lora_init(lora_handler_t* handler);

/**
 * @brief Deinitialize LoRa handler.
 * 
 * @param handler Pointer to lora_handler_t structure
 */
void lora_deinit(lora_handler_t* handler);

/**
 * @brief Check if a LoRa message is available.
 * 
 * In PoC mode: Always returns true to generate test messages.
 * In production: Checks if RFM96W has received a message.
 * 
 * @param handler Pointer to lora_handler_t structure
 * @return true if message available
 */
bool lora_available(lora_handler_t* handler);

/**
 * @brief Receive a message from LoRa.
 * 
 * In PoC mode: Generates a test message.
 * In production: Receives from RFM96W.
 * 
 * @param handler Pointer to lora_handler_t structure
 * @param buffer Buffer to store message
 * @param buffer_size Size of buffer
 * @return Number of bytes received, or 0 if no message
 */
int lora_receive(lora_handler_t* handler, char* buffer, size_t buffer_size);

/**
 * @brief Check if LoRa is initialized.
 * 
 * @param handler Pointer to lora_handler_t structure
 * @return true if initialized
 */
bool lora_is_initialized(const lora_handler_t* handler);

/**
 * @brief Get test message counter (for PoC).
 * 
 * @param handler Pointer to lora_handler_t structure
 * @return Current test message counter
 */
uint32_t lora_get_test_counter(const lora_handler_t* handler);

// ============================================================================
// GLOBAL INSTANCE
// ============================================================================

/**
 * @brief Global LoRa handler instance.
 */
extern lora_handler_t g_lora;
