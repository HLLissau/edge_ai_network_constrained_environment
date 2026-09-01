extern "C" {
#include "lora_handler.h"
}

#include <cstring>
#include "config.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "RadioLib.h"

static const char* TAG = TAG_LORA;

namespace {
EspHal* g_hal = nullptr;
SX1276* g_radio = nullptr;
}

lora_handler_t g_lora = {};

bool ensure_radio_ready() {
    if (!g_radio) {
        ESP_LOGE(TAG, "LoRa radio not initialized");
        return false;
    }
    return true;
}

extern "C" bool lora_init(lora_handler_t* handler) {
    if (!handler) return false;
    memset(handler, 0, sizeof(*handler));

    if (g_radio) {
        delete g_radio;
        g_radio = nullptr;
    }
    if (g_hal) {
        delete g_hal;
        g_hal = nullptr;
    }

    g_hal = new EspHal(LORA_SCK_PIN, LORA_MISO_PIN, LORA_MOSI_PIN, LORA_SPI_HOST, LORA_SPI_CLOCK_SPEED);
    if (!g_hal) {
        ESP_LOGE(TAG, "Failed to allocate RadioLib HAL");
        return false;
    }

    g_radio = new SX1276(new Module(g_hal, LORA_CS_PIN, LORA_IRQ_PIN, LORA_RST_PIN));
    if (!g_radio) {
        ESP_LOGE(TAG, "Failed to allocate SX1276");
        delete g_hal;
        g_hal = nullptr;
        return false;
    }

    ConfigLoRa_t config;
    config.frequency = LORA_FREQUENCY;
    config.bandwidth = LORA_BANDWIDTH;
    config.spreadingFactor = LORA_SPREADING_FACTOR;
    config.codingRate = LORA_CODING_RATE;
    config.syncWord = LORA_SYNC_WORD;
    config.power = LORA_TX_POWER;
    config.preambleLength = LORA_PREAMBLE_LENGTH;

    int16_t state = g_radio->begin(config);
    if (state != RADIOLIB_ERR_NONE) {
        ESP_LOGE(TAG, "RadioLib begin failed: %d", state);
        delete g_radio;
        g_radio = nullptr;
        delete g_hal;
        g_hal = nullptr;
        return false;
    }

    g_radio->startReceive();
    handler->initialized = true;
    ESP_LOGI(TAG, "RadioLib RX initialized: %.1fMHz SF%d BW%.1fkHz CR4/%d",
             LORA_FREQUENCY, LORA_SPREADING_FACTOR, LORA_BANDWIDTH, LORA_CODING_RATE);
    return true;
}

extern "C" void lora_deinit(lora_handler_t* handler) {
    if (handler) handler->initialized = false;
    if (g_radio) { delete g_radio; g_radio = nullptr; }
    if (g_hal) { delete g_hal; g_hal = nullptr; }
}

extern "C" bool lora_available(lora_handler_t* handler) {
    if (!handler || !handler->initialized || !ensure_radio_ready()) return false;

    size_t packet_length = g_radio->getPacketLength();
    if (packet_length == 0) {
        g_radio->startReceive();
        return false;
    }
    return true;
}

extern "C" int lora_receive(lora_handler_t* handler, char* buffer, size_t buffer_size) {
    if (!handler || !handler->initialized || !buffer || buffer_size == 0 || !ensure_radio_ready()) {
        if (handler) handler->receive_errors++;
        return 0;
    }

    size_t length = g_radio->getPacketLength();
    if (length == 0) {
        g_radio->startReceive();
        return 0;
    }

    if (length >= buffer_size) length = buffer_size - 1;

    uint8_t* rx = new uint8_t[length + 1];
    memset(rx, 0, length + 1);

    int16_t state = g_radio->readData(rx, length);
    if (state != RADIOLIB_ERR_NONE && state != RADIOLIB_ERR_CRC_MISMATCH) {
        handler->receive_errors++;
        delete[] rx;
        g_radio->startReceive();
        return 0;
    }

    memcpy(buffer, rx, length);
    buffer[length] = '\0';
    delete[] rx;

    handler->messages_received++;
    ESP_LOGI(TAG, "RX OK: %s", buffer);
    g_radio->startReceive();
    return static_cast<int>(length);
}

extern "C" bool lora_is_initialized(const lora_handler_t* handler) {
    return handler && handler->initialized;
}

extern "C" uint32_t lora_get_test_counter(const lora_handler_t* handler) {
    return handler ? handler->messages_received : 0;
}
