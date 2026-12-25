#ifndef USB_INFER_PROTOCOL_H
#define USB_INFER_PROTOCOL_H

/*
 * Binary request/response protocol between the laptop and the board over USB CDC.
 * All integers are little-endian. Pure C: no ESP-IDF dependencies, no time source.
 *
 *   IMG1 request : "IMG1" | seq u32 | payload_len u32 | payload_crc32 u32 | payload
 *   IMG2 request : same as IMG1, but requests logits as well as probabilities
 *   INF1 request : "INF1" | seq u32
 *   RES1 response: "RES1" | seq u32 | status u8 | top_class u8 | reserved u16 |
 *                  preprocess_us u32 | invoke_us u32 | scores float32[10]       (60 bytes)
 *   RES2 response: RES1 fields with magic "RES2", then logits float32[10]      (100 bytes)
 *   NFO1 response: "NFO1" | seq u32 | frame_bytes u32 | model_bytes u32 |
 *                  model_crc32 u32 | num_classes u8 | features u8 | reserved u8[2] (24 bytes)
 */

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define USB_INFER_FRAME_WIDTH 224
#define USB_INFER_FRAME_HEIGHT 224
#define USB_INFER_BYTES_PER_PIXEL 2 /* RGB565, big-endian (high byte first) */
#define USB_INFER_FRAME_BYTES (USB_INFER_FRAME_WIDTH * USB_INFER_FRAME_HEIGHT * USB_INFER_BYTES_PER_PIXEL)
#define USB_INFER_NUM_CLASSES 10

#define USB_INFER_IMG_HEADER_SIZE 16
#define USB_INFER_INFO_REQUEST_SIZE 8
#define USB_INFER_RESULT_SIZE 60
#define USB_INFER_RESULT_V2_SIZE 100
#define USB_INFER_INFO_RESPONSE_SIZE 24
#define USB_INFER_FEATURE_LOGITS 1

/* A partial request is abandoned after this long without new bytes. */
#define USB_INFER_IDLE_TIMEOUT_MS 2000

typedef enum {
    USB_INFER_STATUS_OK = 0,
    USB_INFER_STATUS_BAD_LENGTH = 1,
    USB_INFER_STATUS_BAD_CRC = 2,
    USB_INFER_STATUS_INFERENCE_FAILED = 3,
} usb_infer_status_t;

typedef struct {
    uint8_t top_class;
    uint32_t preprocess_us;
    uint32_t invoke_us;
    float scores[USB_INFER_NUM_CLASSES];
    float logits[USB_INFER_NUM_CLASSES];
} usb_infer_result_t;

/* Standard zlib CRC-32. Pass 0 to start, or the previous return value to continue. */
uint32_t usb_infer_crc32(uint32_t crc, const uint8_t *data, size_t len);

typedef enum {
    USB_INFER_EVENT_NONE,
    USB_INFER_EVENT_IMAGE,    /* a complete, CRC-checked frame is in the frame buffer */
    USB_INFER_EVENT_INFO,     /* an INF1 request */
    USB_INFER_EVENT_REJECTED, /* an IMG1 request that failed; `status` says why */
} usb_infer_event_type_t;

typedef struct {
    usb_infer_event_type_t type;
    uint32_t seq;
    usb_infer_status_t status;
    bool include_logits;
} usb_infer_event_t;

typedef enum {
    USB_INFER_STATE_SCAN,
    USB_INFER_STATE_IMG_HEADER,
    USB_INFER_STATE_INFO_HEADER,
    USB_INFER_STATE_PAYLOAD,
} usb_infer_state_t;

typedef struct {
    uint8_t *frame;
    usb_infer_state_t state;
    uint32_t window; /* last four bytes seen while scanning for a magic */
    uint8_t header[USB_INFER_IMG_HEADER_SIZE - 4]; /* header bytes after the magic */
    uint32_t header_len;
    uint32_t seq;
    uint32_t expected_crc;
    uint32_t received;
    uint32_t crc;
    bool include_logits;
} usb_infer_parser_t;

/* `frame` must hold USB_INFER_FRAME_BYTES; it receives the payload of an IMG1 request. */
void usb_infer_parser_init(usb_infer_parser_t *parser, uint8_t *frame);

/*
 * Consumes bytes from `data` and returns how many it used. It stops right after a
 * request finishes, so call it again with the remaining bytes. `event->type` stays
 * USB_INFER_EVENT_NONE until then. The frame buffer is only written while an IMG1
 * payload is being received.
 */
size_t usb_infer_parser_feed(usb_infer_parser_t *parser, const uint8_t *data, size_t len,
                             usb_infer_event_t *event);

/*
 * Call with the time since the last received byte. Once it reaches the idle timeout the
 * parser drops any partial request and starts scanning again. Returns true if a request
 * was abandoned.
 */
bool usb_infer_parser_idle(usb_infer_parser_t *parser, uint32_t idle_ms);

void usb_infer_encode_result(uint8_t out[USB_INFER_RESULT_SIZE], uint32_t seq,
                             const usb_infer_result_t *result);
/* Every field after the seq is zero except the status. */
void usb_infer_encode_error(uint8_t out[USB_INFER_RESULT_SIZE], uint32_t seq,
                            usb_infer_status_t status);
void usb_infer_encode_result_v2(uint8_t out[USB_INFER_RESULT_V2_SIZE], uint32_t seq,
                                const usb_infer_result_t *result);
void usb_infer_encode_error_v2(uint8_t out[USB_INFER_RESULT_V2_SIZE], uint32_t seq,
                               usb_infer_status_t status);
void usb_infer_encode_info(uint8_t out[USB_INFER_INFO_RESPONSE_SIZE], uint32_t seq,
                           uint32_t model_bytes, uint32_t model_crc32);

#ifdef __cplusplus
}
#endif

#endif
