/**
 * Receiver Firmware Configuration
 * ESP32S3 with RFM96W 433MHz LoRa module
 * ESP-IDF Version
 * 
 * This header contains compile-time configuration.
 * 
 * Configuration approach:
 * - Standard ESP-IDF options (CONFIG_*) are pulled from sdkconfig
 * - Project-specific options are defined here with sensible defaults
 * - For production, override via sdkconfig.defaults or menuconfig
 * 
 * TODO: Move all project-specific options to Kconfig.projbuild for full
 *       ESP-IDF integration. For now, they are defined here with defaults.
 */

#pragma once

#include "sdkconfig.h"

// Note: This header uses GPIO_NUM_* and UART_NUM_* types.
// Components that include this header should also include:
//   - "driver/gpio.h" for GPIO_NUM_* types
//   - "driver/uart.h" for UART_NUM_* types

// ============================================================================
// DERIVED FROM ESP-IDF KCONFIG
// These map directly to standard ESP-IDF CONFIG_* values
// ============================================================================

// UART Configuration
#define UART_NUM             UART_NUM_0
#define UART_TXD             GPIO_NUM_43   // ESP32S3 USB CDC TX
#define UART_RXD             GPIO_NUM_44   // ESP32S3 USB CDC RX
#define UART_RTS             UART_PIN_NO_CHANGE
#define UART_CTS             UART_PIN_NO_CHANGE
#define SERIAL_BAUD_RATE     115200

// ============================================================================
// PROJECT-SPECIFIC CONFIGURATION
// These are defaults that can be overridden via sdkconfig
// ============================================================================

// Test mode - set to 1 for PoC, 0 for production
#ifndef CONFIG_TEST_MODE
#define TEST_MODE 1
#else
#define TEST_MODE CONFIG_TEST_MODE
#endif

// Test message settings
#ifndef CONFIG_TEST_MESSAGE_INTERVAL_MS
#define TEST_MESSAGE_INTERVAL_MS 2000
#else
#define TEST_MESSAGE_INTERVAL_MS CONFIG_TEST_MESSAGE_INTERVAL_MS
#endif

#ifndef CONFIG_TEST_MESSAGE_COUNT
#define TEST_MESSAGE_COUNT 0
#else
#define TEST_MESSAGE_COUNT CONFIG_TEST_MESSAGE_COUNT
#endif

// Message sizes
#ifndef CONFIG_MAX_MESSAGE_SIZE
#define MAX_MESSAGE_SIZE 512
#else
#define MAX_MESSAGE_SIZE CONFIG_MAX_MESSAGE_SIZE
#endif

#ifndef CONFIG_MAX_BITSTRING_SIZE
#define MAX_BITSTRING_SIZE 1024
#else
#define MAX_BITSTRING_SIZE CONFIG_MAX_BITSTRING_SIZE
#endif

// Debug
#ifndef CONFIG_DEBUG_ENABLED
#define DEBUG_ENABLED 1
#else
#define DEBUG_ENABLED CONFIG_DEBUG_ENABLED
#endif

#ifndef CONFIG_DEBUG_LEVEL
#define DEBUG_LEVEL 3
#else
#define DEBUG_LEVEL CONFIG_DEBUG_LEVEL
#endif

// LED
#ifndef CONFIG_LED_FEEDBACK_ENABLED
#define LED_FEEDBACK_ENABLED 1
#else
#define LED_FEEDBACK_ENABLED CONFIG_LED_FEEDBACK_ENABLED
#endif

#ifndef CONFIG_LED_PIN
#define LED_PIN GPIO_NUM_2
#else
#define LED_PIN CONFIG_LED_PIN
#endif

// ============================================================================
// STATISTICS CONFIGURATION
// ============================================================================

#define STATISTICS_INTERVAL_SEC 10  // seconds between statistics prints

// ============================================================================
// LoRa PIN CONFIGURATION
// ============================================================================

#define LORA_CS_PIN          GPIO_NUM_8
#define LORA_SCK_PIN         GPIO_NUM_11
#define LORA_MISO_PIN        GPIO_NUM_12
#define LORA_MOSI_PIN        GPIO_NUM_13
#define LORA_RST_PIN         GPIO_NUM_9
#define LORA_IRQ_PIN         GPIO_NUM_10

// ============================================================================
// LoRa PARAMETERS (EU/DK 433 MHz SRD band)
// ============================================================================
// ERC REC 70-03 / EU 2017/1483: 433.050-434.790 MHz, max 10 mW e.r.p.,
// duty cycle <= 10%. Modulation bandwidth must stay <= 250 kHz, otherwise the
// limit drops to 1 mW e.r.p.

#define LORA_FREQUENCY       434.0f
#define LORA_SPREADING_FACTOR 7
#define LORA_BANDWIDTH       125.0f
#define LORA_CODING_RATE     5
#define LORA_TX_POWER        10      // dBm conducted; subtract antenna gain to stay <= 10 mW e.r.p.
#define LORA_SYNC_WORD       0x12
#define LORA_PREAMBLE_LENGTH 8
#define LORA_DUTY_CYCLE_PERCENT 10

// ============================================================================
// SPI CONFIGURATION
// ============================================================================

#define LORA_SPI_HOST        SPI2_HOST
#define LORA_SPI_CLOCK_SPEED SPI_MASTER_FREQ_10M

// ============================================================================
// ERROR CODES
// ============================================================================

typedef enum {
    RECEIVER_OK = 0,
    RECEIVER_ERR_NULL_POINTER = -1,
    RECEIVER_ERR_NOT_INITIALIZED = -2,
    RECEIVER_ERR_SPI_FAILURE = -3,
    RECEIVER_ERR_UART_FAILURE = -4,
    RECEIVER_ERR_INVALID_MESSAGE = -5,
    RECEIVER_ERR_BUFFER_OVERFLOW = -6,
    RECEIVER_ERR_NO_DATA = -7,
    RECEIVER_ERR_JSON_PARSE = -8,
    RECEIVER_ERR_VALIDATION = -9,
    RECEIVER_ERR_TIMEOUT = -10,
} receiver_error_t;

// ============================================================================
// DEBUG LEVELS
// ============================================================================

typedef enum {
    DEBUG_LEVEL_ERROR = 1,
    DEBUG_LEVEL_WARNING = 2,
    DEBUG_LEVEL_INFO = 3,
    DEBUG_LEVEL_VERBOSE = 4
} debug_level_t;

// ============================================================================
// LOG TAGS
// ============================================================================

#define TAG_UART       "UART"
#define TAG_LORA       "LoRa"
#define TAG_MESSAGE    "MSG"
#define TAG_MAIN       "MAIN"
#define TAG_STATS      "STATS"

// ============================================================================
// UTILITY MACROS
// ============================================================================

// Stringify helper for error codes
#define RECEIVER_ERROR_TO_STRING(err) \
    ((err) == RECEIVER_OK ? "OK" : \
     (err) == RECEIVER_ERR_NULL_POINTER ? "NULL pointer" : \
     (err) == RECEIVER_ERR_NOT_INITIALIZED ? "Not initialized" : \
     (err) == RECEIVER_ERR_SPI_FAILURE ? "SPI failure" : \
     (err) == RECEIVER_ERR_UART_FAILURE ? "UART failure" : \
     (err) == RECEIVER_ERR_INVALID_MESSAGE ? "Invalid message" : \
     (err) == RECEIVER_ERR_BUFFER_OVERFLOW ? "Buffer overflow" : \
     (err) == RECEIVER_ERR_NO_DATA ? "No data" : \
     (err) == RECEIVER_ERR_JSON_PARSE ? "JSON parse error" : \
     (err) == RECEIVER_ERR_VALIDATION ? "Validation error" : \
     (err) == RECEIVER_ERR_TIMEOUT ? "Timeout" : "Unknown error")

// Check if test mode is enabled
#define IS_TEST_MODE() (TEST_MODE == 1 || TEST_MODE == true)

// ============================================================================
// MESSAGE QUEUE CONFIGURATION
// ============================================================================

#define MESSAGE_QUEUE_LENGTH  10
#define MESSAGE_QUEUE_ITEM_SIZE sizeof(char*)
