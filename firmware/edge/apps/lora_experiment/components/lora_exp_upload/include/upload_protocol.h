#ifndef UPLOAD_PROTOCOL_H
#define UPLOAD_PROTOCOL_H

/*
 * Laptop -> edge image upload for the LoRa transfer-timing experiment (USB CDC port 1).
 * The laptop sends an IMG1 request (see usb_infer_protocol.h); the edge answers with the
 * records below. All integers are little-endian. Pure C: no ESP-IDF dependencies.
 *
 *   UPL1: "UPL1" | seq u32 | status u8 | variant_count u8 | reserved u16                (12 bytes)
 *         Sent once the frame is received. status != 0 means the upload was rejected and
 *         nothing is sent over LoRa.
 *   VAR1: "VAR1" | seq u32 | image_id u16 | format u8 | jpeg_quality u8 | status u8 |
 *         reserved u8[3] | image_size u32 | encode_us u32 | edge_total_ms u32           (28 bytes)
 *         One per variant (RAW, then every JPEG quality) after its LoRa transfer ends.
 *         image_id matches the LoRa/bridge image number; edge_total_ms runs from the start
 *         of encoding to the metadata ACK (or to the failure).
 *   END1: "END1" | seq u32 | status u8 | delivered u8 | reserved u16 | total_ms u32     (16 bytes)
 *         After the last variant; status 0 when every variant was delivered.
 */

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define UPLOAD_ACCEPT_SIZE 12
#define UPLOAD_VARIANT_SIZE 28
#define UPLOAD_END_SIZE 16

typedef enum {
    UPLOAD_STATUS_OK = 0,
    UPLOAD_STATUS_BAD_LENGTH = 1, /* same values as usb_infer_status_t */
    UPLOAD_STATUS_BAD_CRC = 2,
    UPLOAD_STATUS_FAILED = 3,     /* END1: at least one variant was not delivered */
    UPLOAD_STATUS_BUSY = 4,       /* UPL1: a camera experiment or another upload is running */
} upload_status_t;

typedef enum {
    UPLOAD_VARIANT_DELIVERED = 0,
    UPLOAD_VARIANT_ENCODE_FAILED = 1,
    UPLOAD_VARIANT_LORA_FAILED = 2,
} upload_variant_status_t;

typedef struct {
    uint16_t image_id;
    uint8_t format;       /* message_image_format_t: 1 RAW, 2 JPEG */
    uint8_t jpeg_quality; /* 0 for RAW */
    upload_variant_status_t status;
    uint32_t image_size;
    uint32_t encode_us;
    uint32_t edge_total_ms;
} upload_variant_report_t;

void upload_encode_accept(uint8_t out[UPLOAD_ACCEPT_SIZE], uint32_t seq, upload_status_t status,
                          uint8_t variant_count);
void upload_encode_variant(uint8_t out[UPLOAD_VARIANT_SIZE], uint32_t seq,
                           const upload_variant_report_t *report);
void upload_encode_end(uint8_t out[UPLOAD_END_SIZE], uint32_t seq, upload_status_t status,
                       uint8_t delivered, uint32_t total_ms);

#ifdef __cplusplus
}
#endif

#endif
