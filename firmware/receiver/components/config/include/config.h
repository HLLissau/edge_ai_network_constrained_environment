/**
 * Receiver Firmware Configuration
 * ESP32S3 with RFM96W 433MHz LoRa module
 * ESP-IDF Version
 * 
 * This header contains compile-time configuration constants.
 * For runtime configuration, use menuconfig or edit sdkconfig.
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
// DEFAULT VALUES
// These match the values in sdkconfig.defaults
// ============================================================================

// Test mode - set to 0 for production, 1 for PoC
#define TEST_MODE 0

// UART
#define SERIAL_BAUD_RATE 115200

// Message sizes
#define MAX_MESSAGE_SIZE 512
#define MAX_BITSTRING_SIZE 1024

// Test message settings
#define TEST_MESSAGE_INTERVAL_MS 2000
#define TEST_MESSAGE_COUNT 0

// Debug
#define DEBUG_ENABLED 1
#define DEBUG_LEVEL 3

// LED
#define LED_FEEDBACK_ENABLED 1
#define LED_PIN GPIO_NUM_2

// ============================================================================
// LoRa PIN CONFIGURATION
// ============================================================================

#define LORA_CS_PIN GPIO_NUM_8
#define LORA_SCK_PIN GPIO_NUM_11
#define LORA_MISO_PIN GPIO_NUM_12
#define LORA_MOSI_PIN GPIO_NUM_13
#define LORA_RST_PIN GPIO_NUM_9
#define LORA_IRQ_PIN GPIO_NUM_10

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
