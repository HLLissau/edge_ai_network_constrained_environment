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

    g_radio->standby();
    handler->initialized = true;
    ESP_LOGI(TAG, "RadioLib TX initialized: %.1fMHz SF%d BW%.1fkHz CR4/%d",
             LORA_FREQUENCY, LORA_SPREADING_FACTOR, LORA_BANDWIDTH, LORA_CODING_RATE);
    return true;
}

extern "C" void lora_deinit(lora_handler_t* handler) {
    if (handler) handler->initialized = false;
    if (g_radio) { delete g_radio; g_radio = nullptr; }
    if (g_hal) { delete g_hal; g_hal = nullptr; }
}

extern "C" bool lora_ready(lora_handler_t* handler) {
    return handler && handler->initialized && ensure_radio_ready();
}

extern "C" int lora_transmit(lora_handler_t* handler, const char* message) {
    if (!handler || !handler->initialized || !message || !ensure_radio_ready()) {
        if (handler) handler->send_errors++;
        return 0;
    }

    size_t len = strlen(message);
    if (len == 0 || len > 255) {
        handler->send_errors++;
        ESP_LOGE(TAG, "Invalid payload size: %zu", len);
        return 0;
    }

    int16_t state = g_radio->transmit(reinterpret_cast<const uint8_t*>(message), len);
    
    if (state == RADIOLIB_ERR_NONE) {
        handler->messages_sent++;
        ESP_LOGI(TAG, "TX OK: %zu bytes", len);
        return static_cast<int>(len);
    } else {
        handler->send_errors++;
        ESP_LOGE(TAG, "TX failed: %d", state);
        return 0;
    }
}

extern "C" bool lora_is_initialized(const lora_handler_t* handler) {
    return handler && handler->initialized;
}

extern "C" uint32_t lora_get_messages_sent(const lora_handler_t* handler) {
    return handler ? handler->messages_sent : 0;
}

extern "C" uint32_t lora_get_send_errors(const lora_handler_t* handler) {
    return handler ? handler->send_errors : 0;
}

extern "C" void lora_print_stats(const lora_handler_t* handler) {
    if (!handler) return;
    ESP_LOGI(TAG, "=== LoRa Statistics ===");
    ESP_LOGI(TAG, "Messages sent: %lu", (unsigned long)handler->messages_sent);
    ESP_LOGI(TAG, "Send errors: %lu", (unsigned long)handler->send_errors);
    if (handler->messages_sent > 0) {
        float rate = 100.0f * handler->messages_sent / (handler->messages_sent + handler->send_errors);
        ESP_LOGI(TAG, "Success rate: %.1f%%", rate);
    }
    ESP_LOGI(TAG, "=======================");
}
