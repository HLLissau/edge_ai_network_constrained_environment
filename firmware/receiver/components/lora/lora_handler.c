/**
 * LoRa Handler Implementation - PRODUCTION MODE
 * ESP-IDF Version with Direct SPI Communication
 * 
 * Production implementation for RFM96W 433 MHz LoRa module.
 * Uses ESP-IDF SPI driver directly for communication with RFM96W.
 * 
 * This implementation avoids external library dependencies and uses direct
 * register access to the RFM96W via SPI, which is more reliable for ESP-IDF.
 */

#include "lora_handler.h"
#include "message.h"
#include "config.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "driver/uart.h"    // For UART_NUM_* types used in config.h
#include "driver/spi_master.h"
#include "driver/gpio.h"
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
#define RFM96W_IRQ_RX_DONE            0x40
#define RFM96W_IRQ_PAYLOAD_CRC_ERROR   0x20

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
static void _write_register(uint8_t reg, uint8_t value) {
    uint8_t tx_buf[2] = {reg | 0x80, value};
    spi_transaction_t t = {
        .length = 16, .tx_buffer = tx_buf
    };
    esp_err_t ret = spi_device_polling_transmit(g_spi_handle, &t);
    if (ret != ESP_OK) {
        _lora_log(DEBUG_LEVEL_ERROR, "SPI write failed: %s", esp_err_to_name(ret));
    }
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
        .clock_speed_hz = LORA_SPI_CLOCK_SPEED,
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
    gpio_reset_pin(LORA_CS_PIN);
    gpio_set_direction(LORA_CS_PIN, GPIO_MODE_OUTPUT);
    gpio_set_level(LORA_CS_PIN, 1);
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
static void _set_mode(uint8_t mode) {
    _write_register(RFM96W_REG_OP_MODE, mode | RFM96W_MODE_LONG_RANGE);
    vTaskDelay(pdMS_TO_TICKS(1));
}

/**
 * @brief Configure frequency.
 */
static void _set_frequency(float freq_mhz) {
    uint32_t freq = (uint32_t)((freq_mhz * 1000000.0) / 61.03515625);
    _write_register(RFM96W_REG_FRF_MSB, (freq >> 16) & 0xFF);
    _write_register(RFM96W_REG_FRF_MID, (freq >> 8) & 0xFF);
    _write_register(RFM96W_REG_FRF_LSB, freq & 0xFF);
}

/**
 * @brief Configure spreading factor.
 */
static void _set_spreading_factor(uint8_t sf) {
    uint8_t reg = _read_register(RFM96W_REG_MODULATION_CONFIG2);
    reg = (reg & 0x0F) | ((sf << 4) & 0xF0);
    _write_register(RFM96W_REG_MODULATION_CONFIG2, reg);
    if (sf > 6) {
        _write_register(0x26, 0x0C);
    } else {
        _write_register(0x26, 0x04);
    }
}

/**
 * @brief Configure bandwidth.
 */
static void _set_bandwidth(float bw_khz) {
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
    _write_register(RFM96W_REG_MODULATION_CONFIG1, reg);
}

/**
 * @brief Configure coding rate.
 */
static void _set_coding_rate(uint8_t cr) {
    uint8_t reg = _read_register(RFM96W_REG_MODULATION_CONFIG1);
    reg = (reg & 0xF1) | ((cr - 4) & 0x0F);
    _write_register(RFM96W_REG_MODULATION_CONFIG1, reg);
}

/**
 * @brief Configure TX power.
 */
static void _set_tx_power(int8_t power) {
    uint8_t pa_config = _read_register(RFM96W_REG_PA_CONFIG);
    if (power > 17) {
        pa_config = (pa_config & 0x7F) | 0x80;
        power = 17;
    } else {
        pa_config = pa_config & 0x7F;
    }
    pa_config = (pa_config & 0xF0) | (power & 0x0F);
    _write_register(RFM96W_REG_PA_CONFIG, pa_config);
}

/**
 * @brief Configure sync word.
 */
static void _set_sync_word(uint8_t sync) {
    _write_register(RFM96W_REG_SYNC_WORD, sync);
}

/**
 * @brief Configure preamble length.
 */
static void _set_preamble(uint16_t len) {
    _write_register(RFM96W_REG_PREAMBLE_MSB, (len >> 8) & 0xFF);
    _write_register(RFM96W_REG_PREAMBLE_LSB, len & 0xFF);
}

/**
 * @brief Read current RSSI.
 */
static int16_t _read_rssi(void) {
    return -164 + _read_register(RFM96W_REG_RSSI_VALUE);
}

/**
 * @brief Read FIFO.
 */
static bool _read_fifo(char* buffer, size_t* len) {
    if (!buffer || !len || *len == 0) {
        return false;
    }

    memset(buffer, 0, *len);

    uint8_t current_addr = _read_register(RFM96W_REG_FIFO_RX_CURRENT_ADDR);
    _write_register(RFM96W_REG_FIFO_ADDR_PTR, current_addr);

    uint8_t rx_bytes = _read_register(RFM96W_REG_RX_NB_BYTES);
    if (rx_bytes == 0 || rx_bytes >= *len) {
        return false;
    }

    uint8_t tx_buf[1] = {RFM96W_REG_FIFO};
    uint8_t rx_buf[256] = {0};
    spi_transaction_t t = {
        .length = (rx_bytes + 1) * 8,
        .tx_buffer = tx_buf,
        .rx_buffer = rx_buf
    };
    esp_err_t ret = spi_device_polling_transmit(g_spi_handle, &t);
    if (ret != ESP_OK) {
        return false;
    }

    memcpy(buffer, &rx_buf[1], rx_bytes);
    buffer[rx_bytes] = '\0';
    *len = rx_bytes;
    return true;
}

/**
 * @brief Clear IRQ flags.
 */
static void _clear_irq(void) {
    uint8_t flags = _read_register(RFM96W_REG_IRQ_FLAGS);
    _write_register(RFM96W_REG_IRQ_FLAGS, flags);
}

static void _reset_rx_fifo_and_irq(void) {
    _write_register(RFM96W_REG_FIFO_RX_BASE_ADDR, 0x00);
    _write_register(RFM96W_REG_FIFO_ADDR_PTR, 0x00);
    _write_register(RFM96W_REG_IRQ_FLAGS, 0xFF);
}

// ============================================================================
// PUBLIC FUNCTIONS
// ============================================================================

bool lora_init(lora_handler_t* handler) {
    if (!handler) return false;
    memset(handler, 0, sizeof(lora_handler_t));
    if (!_init_gpio() || !_init_spi()) return false;
    _hardware_reset();
    vTaskDelay(pdMS_TO_TICKS(100));
    uint8_t version = _read_register(RFM96W_REG_VERSION);
    _lora_log(DEBUG_LEVEL_INFO, "RFM96W version: 0x%02X", version);
    _set_mode(RFM96W_MODE_SLEEP);
    _set_frequency(LORA_FREQUENCY);
    _set_spreading_factor(LORA_SPREADING_FACTOR);
    _set_bandwidth(LORA_BANDWIDTH);
    _set_coding_rate(LORA_CODING_RATE);
    _set_tx_power(LORA_TX_POWER);
    _set_sync_word(LORA_SYNC_WORD);
    _set_preamble(LORA_PREAMBLE_LENGTH);
    _write_register(RFM96W_REG_MAX_PAYLOAD_LENGTH, 0xFF);
    _write_register(RFM96W_REG_DIO_MAPPING1, 0x00);
    _set_mode(RFM96W_MODE_STDBY);
    _reset_rx_fifo_and_irq();
    _set_mode(RFM96W_MODE_RX_CONTINUOUS);
    _lora_log(DEBUG_LEVEL_INFO, "RFM96W initialized: %.1fMHz, SF%d, BW%.1fkHz, CR4/%d, %ddBm",
              LORA_FREQUENCY, LORA_SPREADING_FACTOR, LORA_BANDWIDTH,
              LORA_CODING_RATE, LORA_TX_POWER);
    handler->initialized = true;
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
}

bool lora_available(lora_handler_t* handler) {
    if (!handler || !handler->initialized) return false;

    uint8_t flags = _read_register(RFM96W_REG_IRQ_FLAGS);
    if (flags & RFM96W_IRQ_PAYLOAD_CRC_ERROR) {
        _write_register(RFM96W_REG_IRQ_FLAGS, flags);
        _reset_rx_fifo_and_irq();
        _set_mode(RFM96W_MODE_RX_CONTINUOUS);
        return false;
    }

    return (flags & RFM96W_IRQ_RX_DONE) != 0;
}

int lora_receive(lora_handler_t* handler, char* buffer, size_t buffer_size) {
    if (!handler || !handler->initialized || !buffer || buffer_size == 0) {
        if (handler) handler->receive_errors++;
        return 0;
    }

    memset(buffer, 0, buffer_size);

    if (!lora_available(handler)) {
        return 0;
    }

    size_t received_len = buffer_size;
    if (!_read_fifo(buffer, &received_len)) {
        handler->receive_errors++;
        _clear_irq();
        _set_mode(RFM96W_MODE_RX_CONTINUOUS);
        return 0;
    }

    if (received_len >= buffer_size) {
        received_len = buffer_size - 1;
    }
    buffer[received_len] = '\0';

    handler->messages_received++;
    _lora_log(DEBUG_LEVEL_VERBOSE, "Received %d bytes: %s", received_len, buffer);
    _clear_irq();
    _reset_rx_fifo_and_irq();
    _set_mode(RFM96W_MODE_RX_CONTINUOUS);
    return received_len;
}

bool lora_is_initialized(const lora_handler_t* handler) {
    return handler && handler->initialized;
}

uint32_t lora_get_test_counter(const lora_handler_t* handler) {
    return handler ? handler->messages_received : 0;
}
