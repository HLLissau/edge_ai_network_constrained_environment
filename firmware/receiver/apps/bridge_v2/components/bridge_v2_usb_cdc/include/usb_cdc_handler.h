/**
 * USB CDC Handler
 * ESP-IDF Version
 *
 * Presents the ESP32S3's native USB peripheral as two CDC-ACM virtual COM
 * ports over a single USB-C cable (via the espressif/esp_tinyusb component):
 *   - Interface 0: console (esp_log / printf), same as before.
 *   - Interface 1: binary LR/LU protocol data forwarded to the laptop.
 *
 * This replaces the previous approach of sharing UART0 between the console
 * and the forwarded protocol data, which meant application writes on UART0
 * never actually reached the laptop (UART0/GPIO43-44 is not the pin pair
 * wired to the board's native USB port on the ESP32S3 Xiao).
 */

#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

/**
 * @brief Install the TinyUSB stack and initialize both CDC-ACM interfaces.
 *
 * Must be called once during startup, after basic logging is available.
 * Redirects the console (stdout/esp_log) to CDC-ACM interface 0.
 *
 * @return true if both interfaces were initialized successfully.
 */
bool usb_cdc_init(void);

/**
 * @brief Send bytes on the binary data CDC-ACM interface (interface 1).
 *
 * @param data Pointer to the bytes to send.
 * @param length Number of bytes to send.
 * @return true if all bytes were queued and flushed successfully.
 */
bool usb_cdc_send_bytes(const uint8_t *data, size_t length);
bool usb_cdc_read_bytes(uint8_t *data, size_t capacity, size_t *length);

/**
 * @brief Flush any buffered output on the binary data CDC-ACM interface.
 */
void usb_cdc_flush(void);
