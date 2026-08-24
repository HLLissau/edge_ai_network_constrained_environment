/**
 * Statistics Module
 * ESP-IDF Version
 * 
 * Centralized statistics tracking for the receiver firmware.
 * Provides thread-safe access to statistics counters.
 */

#pragma once

#include <stdbool.h>
#include <stdint.h>
#include "config.h"

// ============================================================================
// STATISTICS STRUCTURE
// ============================================================================

/**
 * @brief Complete statistics structure.
 * 
 * Holds all statistics for the receiver firmware.
 */
typedef struct {
    uint32_t messages_received;      ///< Total messages received from LoRa
    uint32_t messages_forwarded;     ///< Total messages successfully forwarded to UART
    uint32_t messages_failed;        ///< Total messages that failed to forward
    uint32_t uart_send_success;       ///< UART send successes
    uint32_t uart_send_failures;      ///< UART send failures
    uint32_t lora_receive_success;   ///< LoRa receive successes
    uint32_t lora_receive_failures;   ///< LoRa receive failures
    uint32_t validation_errors;        ///< Message validation failures
    uint32_t json_parse_errors;       ///< JSON parsing failures
    uint32_t uptime_seconds;          ///< Device uptime in seconds
    float success_rate;              ///< Overall success rate (0-100)
    uint32_t last_activity_time;     ///< Timestamp of last successful activity (ms)
} statistics_t;

// ============================================================================
// FUNCTION PROTOTYPES
// ============================================================================

/**
 * @brief Initialize the statistics module.
 * 
 * Must be called before any other statistics functions.
 */
void statistics_init(void);

/**
 * @brief Update statistics for a successfully received and forwarded message.
 */
void statistics_message_forwarded(void);

/**
 * @brief Update statistics for a message that failed to forward.
 */
void statistics_message_failed(void);

/**
 * @brief Update statistics for a UART send success.
 */
void statistics_uart_success(void);

/**
 * @brief Update statistics for a UART send failure.
 */
void statistics_uart_failure(void);

/**
 * @brief Update statistics for a LoRa receive success.
 */
void statistics_lora_success(void);

/**
 * @brief Update statistics for a LoRa receive failure.
 */
void statistics_lora_failure(void);

/**
 * @brief Update statistics for a validation error.
 */
void statistics_validation_error(void);

/**
 * @brief Update statistics for a JSON parse error.
 */
void statistics_json_parse_error(void);

/**
 * @brief Update last activity timestamp.
 */
void statistics_update_activity(void);

/**
 * @brief Get the current statistics.
 * 
 * @param stats Pointer to statistics_t structure to fill
 */
void statistics_get(statistics_t* stats);

/**
 * @brief Print statistics to the log.
 */
void statistics_print(void);

/**
 * @brief Reset all statistics to zero.
 */
void statistics_reset(void);
