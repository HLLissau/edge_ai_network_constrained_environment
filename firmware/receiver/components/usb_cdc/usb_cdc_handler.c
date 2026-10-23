/**
 * USB CDC Handler Implementation
 * ESP-IDF Version
 */

#include "usb_cdc_handler.h"

#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "tinyusb.h"
#include "tinyusb_cdc_acm.h"
#include "tinyusb_console.h"
#include "tinyusb_default_config.h"

#define TAG_USB_CDC "USB_CDC"

// Interface 0 carries the console (esp_log/printf); interface 1 carries the
// binary LR/LU protocol data forwarded to the laptop receiver.
#define USB_CDC_CONSOLE_ITF TINYUSB_CDC_ACM_0
#define USB_CDC_DATA_ITF    TINYUSB_CDC_ACM_1

static bool s_initialized = false;

static bool init_cdc_interface(tinyusb_cdcacm_itf_t itf) {
    const tinyusb_config_cdcacm_t acm_cfg = {
        .cdc_port = itf,
        .callback_rx = NULL,
        .callback_rx_wanted_char = NULL,
        .callback_line_state_changed = NULL,
        .callback_line_coding_changed = NULL,
    };

    esp_err_t err = tinyusb_cdcacm_init(&acm_cfg);
    if (err != ESP_OK) {
        ESP_LOGE(TAG_USB_CDC, "Failed to init CDC-ACM interface %d: %s", (int)itf, esp_err_to_name(err));
        return false;
    }
    return true;
}

bool usb_cdc_init(void) {
    // Zero-initializing tinyusb_config_t leaves task.size == 0, which the driver
    // now rejects; use the component's own default-config macro instead.
    const tinyusb_config_t tusb_cfg = TINYUSB_DEFAULT_CONFIG();

    esp_err_t err = tinyusb_driver_install(&tusb_cfg);
    if (err != ESP_OK) {
        ESP_LOGE(TAG_USB_CDC, "tinyusb_driver_install failed: %s", esp_err_to_name(err));
        return false;
    }

    if (!init_cdc_interface(USB_CDC_CONSOLE_ITF) || !init_cdc_interface(USB_CDC_DATA_ITF)) {
        return false;
    }

    // Redirect stdout/esp_log to the console CDC-ACM interface from this point on.
    esp_err_t console_err = tinyusb_console_init(USB_CDC_CONSOLE_ITF);
    if (console_err != ESP_OK) {
        ESP_LOGE(TAG_USB_CDC, "Failed to redirect console to CDC-ACM: %s", esp_err_to_name(console_err));
        return false;
    }

    s_initialized = true;
    ESP_LOGI(TAG_USB_CDC, "USB CDC ready: interface 0 = console, interface 1 = binary protocol data");
    return true;
}

bool usb_cdc_send_bytes(const uint8_t *data, size_t length) {
    if (!s_initialized || data == NULL || length == 0) {
        return false;
    }

    // The CDC TX buffer (CONFIG_TINYUSB_CDC_TX_BUFSIZE) is far smaller than a full
    // image record, so queue and flush in chunks until everything has been sent.
    size_t sent = 0;
    while (sent < length) {
        size_t queued = tinyusb_cdcacm_write_queue(USB_CDC_DATA_ITF, data + sent, length - sent);
        if (queued == 0) {
            ESP_LOGE(TAG_USB_CDC, "Failed to queue bytes on data CDC interface (%u/%u sent)",
                     (unsigned)sent, (unsigned)length);
            return false;
        }

        esp_err_t flush_err = tinyusb_cdcacm_write_flush(USB_CDC_DATA_ITF, pdMS_TO_TICKS(1000));
        if (flush_err != ESP_OK) {
            ESP_LOGE(TAG_USB_CDC, "Failed to flush data CDC interface: %s", esp_err_to_name(flush_err));
            return false;
        }

        sent += queued;
    }

    return true;
}

bool usb_cdc_read_bytes(uint8_t *data, size_t capacity, size_t *length) {
    if (!s_initialized || data == NULL || capacity == 0 || length == NULL) {
        ESP_LOGE(TAG_USB_CDC, "Invalid USB data read");
        return false;
    }
    esp_err_t err = tinyusb_cdcacm_read(USB_CDC_DATA_ITF, data, capacity, length);
    if (err != ESP_OK) {
        ESP_LOGE(TAG_USB_CDC, "Failed to read data CDC interface: %s", esp_err_to_name(err));
        return false;
    }
    return true;
}

void usb_cdc_flush(void) {
    if (!s_initialized) {
        return;
    }
    tinyusb_cdcacm_write_flush(USB_CDC_DATA_ITF, pdMS_TO_TICKS(1000));
}
