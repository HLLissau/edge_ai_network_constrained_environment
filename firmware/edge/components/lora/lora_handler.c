/**
 * LoRa Handler Implementation for Edge Device
 * ESP-IDF Version - PRODUCTION MODE
 * 
 * Production implementation for RFM96W 433 MHz LoRa module.
 * Uses ESP-IDF SPI driver directly for communication with RFM96W.
 * Configured for TX (transmit) mode.
 * 
 * This implementation avoids external library dependencies and uses direct
 * register access to the RFM96W via SPI, which is more reliable for ESP-IDF.
 */

#include "lora_handler.h"
#include "config.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "driver/spi_master.h"
#include "driver/gpio.h"
#include <stdio.h>
#include <stdarg.h>
#include <string.h>

// ============================================================================
// RFM96W REGISTER DEFINITIONS
// ============================================================================

#define RFM96W_REG_FIFO                 0x00
#define RFM96W_REG_OP_MODE              0x01
#define RFM96W_REG_FRF_MSB             0x06
#define RFM96W_REG_FRF_MID             0x07
#define RFM96W_REG_FRF_LSB             0x08
#define RFM96W_REG_PA_CONFIG            0x09
#define RFM96W_REG_OCP                 0x0B
#define RFM96W_REG_LNA                 0x0C
#define RFM96W_REG_FIFO_ADDR_PTR       0x0D
#define RFM96W_REG_FIFO_TX_BASE_ADDR   0x0E
#define RFM96W_REG_FIFO_RX_BASE_ADDR   0x0F
#define RFM96W_REG_FIFO_RX_CURRENT_ADDR 0x10
#define RFM96W_REG_IRQ_FLAGS            0x12
#define RFM96W_REG_RX_NB_BYTES          0x13
#define RFM96W_REG_PKT_SNR_VALUE        0x19
#define RFM96W_REG_PKT_RSSI_VALUE       0x1A
#define RFM96W_REG_RSSI_VALUE           0x1B
#define RFM96W_REG_MODULATION_CONFIG1   0x1D
#define RFM96W_REG_MODULATION_CONFIG2   0x1E
#define RFM96W_REG_PREAMBLE_MSB         0x20
#define RFM96W_REG_PREAMBLE_LSB         0x21
#define RFM96W_REG_PAYLOAD_LENGTH       0x22
#define RFM96W_REG_MAX_PAYLOAD_LENGTH   0x23
#define RFM96W_REG_HOP_PERIOD           0x24
#define RFM96W_REG_SYNC_WORD            0x39
#define RFM96W_REG_DIO_MAPPING1          0x40
#define RFM96W_REG_DIO_MAPPING2          0x41
#define RFM96W_REG_VERSION              0x42
#define RFM96W_REG_PA_DAC              0x4D

// OP_MODE bits
#define RFM96W_MODE_SLEEP              0x00
#define RFM96W_MODE_STDBY              0x01
#define RFM96W_MODE_TX                 0x03
#define RFM96W_MODE_RX_CONTINUOUS      0x05
#define RFM96W_MODE_LONG_RANGE         0x80

// PA_CONFIG bits
#define RFM96W_PA_BOOST               0x80

// IRQ flags
#define RFM96W_IRQ_TX_DONE            0x08

// ============================================================================
// GLOBAL INSTANCE
// ============================================================================

lora_handler_t g_lora = {0};

// SPI device handle
static spi_device_handle_t g_spi_handle = NULL;

// ============================================================================
// STATIC HELPER FUNCTIONS
// ============================================================================

/**
 * @brief Check if debug output is enabled at specified level.
 */
static bool _lora_debug_enabled(debug_level_t level) {
    #if DEBUG_ENABLED
    return level <= DEBUG_LEVEL;
    #else
    return false;
    #endif
}

/**
 * @brief Log a debug message.
 */
static void _lora_log(debug_level_t level, const char* format, ...) {
    if (!_lora_debug_enabled(level)) return;
    char buffer[256];
    va_list args;
    va_start(args, format);
    vsnprintf(buffer, sizeof(buffer), format, args);
    va_end(args);
    switch (level) {
        case DEBUG_LEVEL_ERROR: ESP_LOGE(TAG_LORA, "%s", buffer); break;
        case DEBUG_LEVEL_WARNING: ESP_LOGW(TAG_LORA, "%s", buffer); break;
        case DEBUG_LEVEL_INFO: ESP_LOGI(TAG_LORA, "%s", buffer); break;
        default: ESP_LOGV(TAG_LORA, "%s", buffer); break;
    }
}

/**
 * @brief Read a register from RFM96W.
 */
static uint8_t _read_register(uint8_t reg) {
    if (!g_spi_handle) {
        return 0;
    }

    uint8_t tx_buf[2] = {reg & 0x7F, 0x00};
    uint8_t rx_buf[2] = {0};
    spi_transaction_t t = {
        .length = 16, .tx_buffer = tx_buf, .rx_buffer = rx_buf
    };
    esp_err_t ret = spi_device_polling_transmit(g_spi_handle, &t);
    if (ret != ESP_OK) {
        _lora_log(DEBUG_LEVEL_ERROR, "SPI read failed: %s", esp_err_to_name(ret));
        return 0;
    }

    return rx_buf[1];
}

/**
 * @brief Write a register to RFM96W.
 */
static bool _write_register(uint8_t reg, uint8_t value) {
    uint8_t tx_buf[2] = {reg | 0x80, value};
    spi_transaction_t t = {
        .length = 16, .tx_buffer = tx_buf
    };
    esp_err_t ret = spi_device_polling_transmit(g_spi_handle, &t);
    if (ret != ESP_OK) {
        _lora_log(DEBUG_LEVEL_ERROR, "SPI write failed: %s", esp_err_to_name(ret));
        return false;
    }
    return true;
}

/**
 * @brief Verify SPI communication with RFM96W by reading back a known register.
 * @return true if communication is working
 */
static bool _verify_spi_communication(void) {
    // Use the SX1276/RFM96W VERSION register as the SPI communication test.
    // Register 0x42 should return 0x12.
    uint8_t version = _read_register(RFM96W_REG_VERSION);

    _lora_log(DEBUG_LEVEL_INFO,
              "RFM96W VERSION register = 0x%02X",
              version);

    if (version != 0x12) {
        _lora_log(DEBUG_LEVEL_ERROR,
                  "RFM96W SPI/version check failed - read 0x%02X, expected 0x12",
                  version);
        return false;
    }

    return true;
}

/**
 * @brief Initialize SPI bus for LoRa module.
 */
static bool _init_spi(void) {
    spi_bus_config_t buscfg = {
        .miso_io_num = LORA_MISO_PIN,
        .mosi_io_num = LORA_MOSI_PIN,
        .sclk_io_num = LORA_SCK_PIN,
        .quadwp_io_num = -1,
        .quadhd_io_num = -1,
        .max_transfer_sz = 256,
    };
    spi_device_interface_config_t devcfg = {
        .clock_speed_hz = 1 * 1000 * 1000,
        .mode = 0,
        .spics_io_num = LORA_CS_PIN,
        .queue_size = 1,
    };
    esp_err_t ret = spi_bus_initialize(LORA_SPI_HOST, &buscfg, SPI_DMA_CH_AUTO);
    if (ret != ESP_OK) {
        _lora_log(DEBUG_LEVEL_ERROR, "Failed to initialize SPI bus: %s", esp_err_to_name(ret));
        return false;
    }
    ret = spi_bus_add_device(LORA_SPI_HOST, &devcfg, &g_spi_handle);
    if (ret != ESP_OK) {
        _lora_log(DEBUG_LEVEL_ERROR, "Failed to add SPI device: %s", esp_err_to_name(ret));
        spi_bus_free(LORA_SPI_HOST);
        return false;
    }
    _lora_log(DEBUG_LEVEL_INFO, "SPI bus initialized");
    return true;
}

/**
 * @brief Configure GPIO pins.
 */
static bool _init_gpio(void) {
    // CS/NSS is owned by the ESP-IDF SPI driver via spics_io_num.
    // Do not configure the CS pin separately as a GPIO.
    gpio_reset_pin(LORA_RST_PIN);
    gpio_set_direction(LORA_RST_PIN, GPIO_MODE_OUTPUT);
    gpio_set_level(LORA_RST_PIN, 1);
    gpio_reset_pin(LORA_IRQ_PIN);
    gpio_set_direction(LORA_IRQ_PIN, GPIO_MODE_INPUT);
    _lora_log(DEBUG_LEVEL_INFO, "GPIO configured");
    return true;
}

/**
 * @brief Hardware reset of RFM96W.
 */
static void _hardware_reset(void) {
    _lora_log(DEBUG_LEVEL_INFO, "Resetting RFM96W...");
    gpio_set_level(LORA_RST_PIN, 0);
    vTaskDelay(pdMS_TO_TICKS(10));
    gpio_set_level(LORA_RST_PIN, 1);
    vTaskDelay(pdMS_TO_TICKS(100));
}

/**
 * @brief Set mode.
 */
static bool _set_mode(uint8_t mode) {
    bool success = _write_register(RFM96W_REG_OP_MODE, mode | RFM96W_MODE_LONG_RANGE);
    vTaskDelay(pdMS_TO_TICKS(1));
    return success;
}

/**
 * @brief Configure frequency.
 */
static bool _set_frequency(float freq_mhz) {
    uint32_t freq = (uint32_t)((freq_mhz * 1000000.0) / 61.03515625);
    return _write_register(RFM96W_REG_FRF_MSB, (freq >> 16) & 0xFF) &&
           _write_register(RFM96W_REG_FRF_MID, (freq >> 8) & 0xFF) &&
           _write_register(RFM96W_REG_FRF_LSB, freq & 0xFF);
}

/**
 * @brief Configure spreading factor.
 */
static bool _set_spreading_factor(uint8_t sf) {
    uint8_t reg = _read_register(RFM96W_REG_MODULATION_CONFIG2);
    reg = (reg & 0x0F) | ((sf << 4) & 0xF0);
    bool success = _write_register(RFM96W_REG_MODULATION_CONFIG2, reg);
    if (sf > 6) {
        success = _write_register(0x26, 0x0C) && success;
    } else {
        success = _write_register(0x26, 0x04) && success;
    }
    return success;
}

/**
 * @brief Configure bandwidth.
 */
static bool _set_bandwidth(float bw_khz) {
    uint8_t bw_val;
    if (bw_khz <= 7.8) bw_val = 0;
    else if (bw_khz <= 10.4) bw_val = 1;
    else if (bw_khz <= 15.6) bw_val = 2;
    else if (bw_khz <= 20.8) bw_val = 3;
    else if (bw_khz <= 31.25) bw_val = 4;
    else if (bw_khz <= 41.7) bw_val = 5;
    else if (bw_khz <= 62.5) bw_val = 6;
    else if (bw_khz <= 125.0) bw_val = 7;
    else if (bw_khz <= 250.0) bw_val = 8;
    else bw_val = 9;
    uint8_t reg = _read_register(RFM96W_REG_MODULATION_CONFIG1);
    reg = (reg & 0x0F) | (bw_val << 4);
    return _write_register(RFM96W_REG_MODULATION_CONFIG1, reg);
}

/**
 * @brief Configure coding rate.
 */
static bool _set_coding_rate(uint8_t cr) {
    uint8_t reg = _read_register(RFM96W_REG_MODULATION_CONFIG1);
    reg = (reg & 0xF1) | (((cr - 4) << 1) & 0x0E);
    return _write_register(RFM96W_REG_MODULATION_CONFIG1, reg);
}

/**
 * @brief Configure TX power.
 */
static bool _set_tx_power(int8_t power) {
    uint8_t pa_config = _read_register(RFM96W_REG_PA_CONFIG);
    if (power > 17) {
        pa_config = (pa_config & 0x7F) | 0x80;
        power = 17;
    } else {
        pa_config = pa_config & 0x7F;
    }
    pa_config = (pa_config & 0xF0) | (power & 0x0F);
    return _write_register(RFM96W_REG_PA_CONFIG, pa_config);
}

/**
 * @brief Configure sync word.
 */
static bool _set_sync_word(uint8_t sync) {
    return _write_register(RFM96W_REG_SYNC_WORD, sync);
}

/**
 * @brief Configure preamble length.
 */
static bool _set_preamble(uint16_t len) {
    return _write_register(RFM96W_REG_PREAMBLE_MSB, (len >> 8) & 0xFF) &&
           _write_register(RFM96W_REG_PREAMBLE_LSB, len & 0xFF);
}

/**
 * @brief Write to FIFO.
 */
static bool _write_fifo(const char* data, size_t len) {    if (!data || len > 255) {
        return false;
    }

    uint8_t tx_buf[256] = {0};
    tx_buf[0] = RFM96W_REG_FIFO | 0x80;
    memcpy(&tx_buf[1], data, len);
    spi_transaction_t t = {
        .length = (len + 1) * 8,
        .tx_buffer = tx_buf,
    };
    esp_err_t ret = spi_device_polling_transmit(g_spi_handle, &t);
    if (ret != ESP_OK) {
        _lora_log(DEBUG_LEVEL_ERROR, "FIFO write failed: %s", esp_err_to_name(ret));
        return false;
    }
    return true;
}

// ============================================================================
// PUBLIC FUNCTIONS
// ============================================================================

bool lora_init(lora_handler_t* handler) {
    if (!handler) {
        _lora_log(DEBUG_LEVEL_ERROR, "Handler is NULL");
        return false;
    }
    memset(handler, 0, sizeof(lora_handler_t));
    
    if (!_init_gpio() || !_init_spi()) {
        return false;
    }
    
    _hardware_reset();
    vTaskDelay(pdMS_TO_TICKS(100));
    
    uint8_t version = _read_register(RFM96W_REG_VERSION);
    _lora_log(DEBUG_LEVEL_INFO, "RFM96W version: 0x%02X", version);
    
    // Verify RFM96W is responding - version should be 0x12 for RFM96W
    if (version != 0x12) {
        _lora_log(DEBUG_LEVEL_ERROR, "RFM96W not responding - check power and wiring (version=0x%02X, expected=0x12)", version);
        lora_deinit(handler);
        return false;
    }

    if (!_set_mode(RFM96W_MODE_SLEEP) ||
        !_set_frequency(LORA_FREQUENCY) ||
        !_set_spreading_factor(LORA_SPREADING_FACTOR) ||
        !_set_bandwidth(LORA_BANDWIDTH) ||
        !_set_coding_rate(LORA_CODING_RATE) ||
        !_set_tx_power(LORA_TX_POWER) ||
        !_set_sync_word(LORA_SYNC_WORD) ||
        !_set_preamble(LORA_PREAMBLE_LENGTH) ||
        !_write_register(RFM96W_REG_MAX_PAYLOAD_LENGTH, 0xFF) ||
        !_write_register(RFM96W_REG_DIO_MAPPING1, 0x40) ||
        !_write_register(RFM96W_REG_DIO_MAPPING2, 0x00) ||
        !_set_mode(RFM96W_MODE_STDBY)) {
        _lora_log(DEBUG_LEVEL_ERROR, "Failed to configure RFM96W");
        lora_deinit(handler);
        return false;
    }
    
    _lora_log(DEBUG_LEVEL_INFO, "RFM96W initialized: %.1fMHz, SF%d, BW%.1fkHz, CR4/%d, %ddBm",
              LORA_FREQUENCY, LORA_SPREADING_FACTOR, LORA_BANDWIDTH,
              LORA_CODING_RATE, LORA_TX_POWER);
    
    handler->initialized = true;
    handler->in_test_mode = false;  // PRODUCTION MODE - transmitting real LoRa messages
    return true;
}

void lora_deinit(lora_handler_t* handler) {
    if (!handler) return;
    if (g_spi_handle) {
        spi_bus_remove_device(g_spi_handle);
        g_spi_handle = NULL;
    }
    spi_bus_free(LORA_SPI_HOST);
    handler->initialized = false;
    _lora_log(DEBUG_LEVEL_INFO, "LoRa handler deinitialized");
}

bool lora_ready(lora_handler_t* handler) {
    if (!handler || !handler->initialized) {
        return false;
    }
    return true;
}

int lora_transmit(lora_handler_t* handler, const char* message) {
    if (!handler || !handler->initialized || !message) {
        if (handler) handler->send_errors++;
        _lora_log(DEBUG_LEVEL_ERROR, "Invalid parameters");
        return 0;
    }
    
    // Verify RFM96W is still communicating before attempting transmit
    if (!_verify_spi_communication()) {
        handler->send_errors++;
        _lora_log(DEBUG_LEVEL_ERROR, "RFM96W not responding to SPI commands");
        return 0;
    }
    
    size_t msg_len = strlen(message);
    if (msg_len == 0 || msg_len > 255) {
        handler->send_errors++;
        _lora_log(DEBUG_LEVEL_ERROR, "Payload size out of range: %d", msg_len);
        return 0;
    }

    if (!_set_mode(RFM96W_MODE_STDBY) ||
        !_write_register(RFM96W_REG_IRQ_FLAGS, 0xFF) ||
        !_write_register(RFM96W_REG_DIO_MAPPING1, 0x40) ||
        !_write_register(RFM96W_REG_FIFO_TX_BASE_ADDR, 0x00) ||
        !_write_register(RFM96W_REG_FIFO_ADDR_PTR, 0x00)) {
        handler->send_errors++;
        _lora_log(DEBUG_LEVEL_ERROR, "Failed to prepare RFM96W for transmission");
        return 0;
    }

    // Explicitly initialize the TX FIFO base and current address.
    if (!_write_fifo(message, msg_len) ||
        !_write_register(RFM96W_REG_PAYLOAD_LENGTH, (uint8_t)msg_len)) {
        handler->send_errors++;
        _lora_log(DEBUG_LEVEL_ERROR, "Failed to prepare LoRa packet for transmission");
        return 0;
    }

    if (!_set_mode(RFM96W_MODE_TX)) {
        handler->send_errors++;
        _set_mode(RFM96W_MODE_STDBY);
        return 0;
    }

    vTaskDelay(pdMS_TO_TICKS(5));
    
    // Wait for mode transition to complete (FSTX -> TX)
    TickType_t mode_deadline = xTaskGetTickCount() + pdMS_TO_TICKS(100);
    uint8_t mode_reg;
    do {
        mode_reg = _read_register(RFM96W_REG_OP_MODE);
        if ((mode_reg & 0x07) == RFM96W_MODE_TX) {
            break; // Successfully entered TX mode
        }
        vTaskDelay(pdMS_TO_TICKS(1));
    } while (xTaskGetTickCount() < mode_deadline);
    
    if ((mode_reg & 0x07) != RFM96W_MODE_TX) {
        handler->send_errors++;
        _set_mode(RFM96W_MODE_STDBY);
        _lora_log(DEBUG_LEVEL_ERROR, "Failed to enter TX mode - RFM96W stuck in state 0x%02X", mode_reg);
        return 0;
    }
    
    TickType_t deadline = xTaskGetTickCount() + pdMS_TO_TICKS(2000);
    bool tx_done_seen = false;

    while (xTaskGetTickCount() < deadline) {
        uint8_t irq_flags = _read_register(RFM96W_REG_IRQ_FLAGS);
        if (irq_flags & RFM96W_IRQ_TX_DONE) {
            tx_done_seen = true;
            break;
        }
        vTaskDelay(pdMS_TO_TICKS(10));
    }

    if (!tx_done_seen) {
        _write_register(RFM96W_REG_IRQ_FLAGS, 0xFF);
        _set_mode(RFM96W_MODE_STDBY);
        handler->send_errors++;
        _lora_log(DEBUG_LEVEL_ERROR,
                  "TX_DONE flag not asserted within timeout; packet not confirmed transmitted");
        return 0;
    }

    if (!_write_register(RFM96W_REG_IRQ_FLAGS, 0xFF) ||
        !_set_mode(RFM96W_MODE_STDBY)) {
        handler->send_errors++;
        _lora_log(DEBUG_LEVEL_ERROR, "Failed to restore RFM96W standby mode");
        return 0;
    }
    
    handler->messages_sent++;
    _lora_log(DEBUG_LEVEL_INFO, "LoRa transmitted %d bytes successfully", msg_len);
    return (int)msg_len;
}

bool lora_is_initialized(const lora_handler_t* handler) {
    if (!handler) return false;
    return handler->initialized;
}

uint32_t lora_get_messages_sent(const lora_handler_t* handler) {
    if (!handler) return 0;
    return handler->messages_sent;
}

uint32_t lora_get_send_errors(const lora_handler_t* handler) {
    if (!handler) return 0;
    return handler->send_errors;
}

void lora_print_stats(const lora_handler_t* handler) {
    if (!handler) return;
    _lora_log(DEBUG_LEVEL_INFO, "=== LoRa Statistics ===");
    _lora_log(DEBUG_LEVEL_INFO, "Messages sent: %lu", handler->messages_sent);
    _lora_log(DEBUG_LEVEL_INFO, "Send errors: %lu", handler->send_errors);
    if (handler->messages_sent > 0) {
        float success_rate = (float)handler->messages_sent / 
                              (handler->messages_sent + handler->send_errors) * 100;
        _lora_log(DEBUG_LEVEL_INFO, "Success rate: %.1f%%", success_rate);
    }
    _lora_log(DEBUG_LEVEL_INFO, "========================");
}