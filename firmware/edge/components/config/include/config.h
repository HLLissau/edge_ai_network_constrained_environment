/**
 * Configuration Header for Edge Device
 * ESP-IDF Version
 */

#ifndef CONFIG_H
#define CONFIG_H

#include <stdint.h>
#include <stdbool.h>

// ============================================================================
// DEBUG CONFIGURATION
// ============================================================================

// Debug level enum (used across multiple components)
typedef enum {
    DEBUG_LEVEL_ERROR = 0,
    DEBUG_LEVEL_WARNING = 1,
    DEBUG_LEVEL_INFO = 2,
    DEBUG_LEVEL_VERBOSE = 3
} debug_level_t;

#define DEBUG_ENABLED true
#define DEBUG_LEVEL DEBUG_LEVEL_VERBOSE  // 0=Error, 1=Warning, 2=Info, 3=Verbose

// ============================================================================
// LOG TAGS
// ============================================================================

#define TAG_MAIN "MAIN"
#define TAG_LORA "LORA"
#define TAG_MESSAGE "MSG"

// ============================================================================
// LoRa CONFIGURATION (RFM96W, EU/DK 433 MHz SRD band)
// ============================================================================
// ERC REC 70-03 / EU 2017/1483: 433.050-434.790 MHz, max 10 mW e.r.p.,
// duty cycle <= 10%. Modulation bandwidth must stay <= 250 kHz, otherwise the
// limit drops to 1 mW e.r.p.

#define LORA_FREQUENCY 434.0
#define LORA_BANDWIDTH 125.0
#define LORA_SPREADING_FACTOR 7
#define LORA_CODING_RATE 5    // Must match receiver (was 8)
#define LORA_SYNC_WORD 0x12
#define LORA_TX_POWER 10      // dBm conducted; subtract antenna gain to stay <= 10 mW e.r.p.
#define LORA_PREAMBLE_LENGTH 8
#define LORA_DUTY_CYCLE_PERCENT 10

// SPI Configuration - USING LOWER GPIO NUMBERS
// Xiao ESP32S3 Sense physical pins: CS=D3, SCK=D8, MISO=D5, MOSI=D4, RST=D2, IRQ=D0
#define LORA_SPI_HOST SPI2_HOST
#define LORA_SCK_PIN 7   // D8 - SPI Clock
#define LORA_MISO_PIN 6  // D5 - Master In Slave Out
#define LORA_MOSI_PIN 5  // D4 - Master Out Slave In
#define LORA_CS_PIN 4    // D3 - Chip Select
#define LORA_RST_PIN 3   // D2 - Reset
#define LORA_IRQ_PIN 1   // D0 - Interrupt (DIO0)

// ============================================================================
// MESSAGE CONFIGURATION
// ============================================================================

#define MAX_BITSTRING_SIZE 1024
#define LORA_MAX_PAYLOAD_SIZE 255

// Test message interval (milliseconds) - for PoC mode
#define TEST_MESSAGE_INTERVAL_MS 60000

// ============================================================================
// LED FEEDBACK
// ============================================================================

#define LED_FEEDBACK_ENABLED true
#define LED_PIN 2

// ============================================================================
// RETRY CONFIGURATION
// ============================================================================

#define MAX_RETRY_ATTEMPTS 3
#define RETRY_DELAY_MS 1000

// ============================================================================
// TIMING
// ============================================================================

#define WIFI_ENABLED false
#define BLE_ENABLED false

#endif // CONFIG_H
