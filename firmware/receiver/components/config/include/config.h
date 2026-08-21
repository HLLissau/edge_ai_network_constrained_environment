/**
 * Receiver Firmware Configuration
 * ESP32S3 with RFM96W 433MHz LoRa module
 * ESP-IDF Version
 * 
 * This header contains compile-time configuration constants.
 * Runtime configuration is in sdkconfig.defaults (Kconfig).
 */

#pragma once

#include "sdkconfig.h"

// ============================================================================
// DERIVED CONFIGURATION (from Kconfig)
// ============================================================================

// UART Configuration
#define UART_NUM             UART_NUM_0
#define UART_TXD             GPIO_NUM_43   // ESP32S3 USB CDC TX
#define UART_RXD             GPIO_NUM_44   // ESP32S3 USB CDC RX
#define UART_RTS             UART_PIN_NO_CHANGE
#define UART_CTS             UART_PIN_NO_CHANGE

// ============================================================================
// DEFAULT VALUES (if Kconfig not used)
// ============================================================================

#ifndef MAX_MESSAGE_SIZE
#define MAX_MESSAGE_SIZE         512
#endif

#ifndef MAX_BITSTRING_SIZE
#define MAX_BITSTRING_SIZE       1024
#endif

#ifndef SERIAL_BAUD_RATE
#define SERIAL_BAUD_RATE          115200
#endif

#ifndef TEST_MODE
#define TEST_MODE                false
#endif

#ifndef TEST_MESSAGE_INTERVAL_MS
#define TEST_MESSAGE_INTERVAL_MS 2000
#endif

#ifndef TEST_MESSAGE_COUNT
#define TEST_MESSAGE_COUNT       0
#endif

#ifndef DEBUG_ENABLED
#define DEBUG_ENABLED            true
#endif

#ifndef DEBUG_LEVEL
#define DEBUG_LEVEL              3
#endif

#ifndef LED_FEEDBACK_ENABLED
#define LED_FEEDBACK_ENABLED     true
#endif

#ifndef LED_PIN
#define LED_PIN                  GPIO_NUM_2
#endif

// ============================================================================
// LoRa PIN CONFIGURATION
// ============================================================================

#ifndef LORA_CS_PIN
#define LORA_CS_PIN              GPIO_NUM_8
#endif

#ifndef LORA_SCK_PIN
#define LORA_SCK_PIN             GPIO_NUM_11
#endif

#ifndef LORA_MISO_PIN
#define LORA_MISO_PIN            GPIO_NUM_12
#endif

#ifndef LORA_MOSI_PIN
#define LORA_MOSI_PIN            GPIO_NUM_13
#endif

#ifndef LORA_RST_PIN
#define LORA_RST_PIN             GPIO_NUM_9
#endif

#ifndef LORA_IRQ_PIN
#define LORA_IRQ_PIN             GPIO_NUM_10
#endif

// ============================================================================
// LoRa PARAMETERS
// ============================================================================

#define LORA_FREQUENCY           433.0f
#define LORA_SPREADING_FACTOR    12
#define LORA_BANDWIDTH           125.0f
#define LORA_CODING_RATE         5
#define LORA_TX_POWER            20
#define LORA_SYNC_WORD           0x12
#define LORA_PREAMBLE_LENGTH     8

// ============================================================================
// SPI CONFIGURATION
// ============================================================================

#define LORA_SPI_HOST            SPI2_HOST
#define LORA_SPI_CLOCK_SPEED     SPI_MASTER_FREQ_10M

// ============================================================================
// MESSAGE TYPE IDENTIFIERS
// ============================================================================

typedef enum {
    MSG_TYPE_UNKNOWN = 0,
    MSG_TYPE_RESULTS = 1,
    MSG_TYPE_RAWDATA = 2
} message_type_t;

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
