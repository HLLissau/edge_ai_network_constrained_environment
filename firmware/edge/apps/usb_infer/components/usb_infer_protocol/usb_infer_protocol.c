#include "usb_infer_protocol.h"

#include <string.h>

_Static_assert(sizeof(float) == 4, "scores are sent as IEEE-754 binary32");

#define MAGIC_IMAGE 0x494D4731u /* "IMG1", as accumulated by the scanner (first byte highest) */
#define MAGIC_IMAGE_V2 0x494D4732u /* "IMG2" */
#define MAGIC_INFO 0x494E4631u  /* "INF1" */

uint32_t usb_infer_crc32(uint32_t crc, const uint8_t *data, size_t len)
{
    /* Reflected polynomial 0xEDB88320, one nibble at a time. */
    static const uint32_t table[16] = {
        0x00000000, 0x1DB71064, 0x3B6E20C8, 0x26D930AC, 0x76DC4190, 0x6B6B51F4, 0x4DB26158, 0x5005713C,
        0xEDB88320, 0xF00F9344, 0xD6D6A3E8, 0xCB61B38C, 0x9B64C2B0, 0x86D3D2D4, 0xA00AE278, 0xBDBDF21C,
    };
    crc = ~crc;
    for (size_t i = 0; i < len; ++i) {
        crc ^= data[i];
        crc = (crc >> 4) ^ table[crc & 0xF];
        crc = (crc >> 4) ^ table[crc & 0xF];
    }
    return ~crc;
}

static uint32_t get_le32(const uint8_t *p)
{
    return (uint32_t)p[0] | (uint32_t)p[1] << 8 | (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24;
}

static void put_le32(uint8_t *p, uint32_t value)
{
    p[0] = (uint8_t)value;
    p[1] = (uint8_t)(value >> 8);
    p[2] = (uint8_t)(value >> 16);
    p[3] = (uint8_t)(value >> 24);
}

static void put_f32(uint8_t *p, float value)
{
    uint32_t bits;
    memcpy(&bits, &value, sizeof(bits));
    put_le32(p, bits);
}

void usb_infer_parser_init(usb_infer_parser_t *parser, uint8_t *frame)
{
    memset(parser, 0, sizeof(*parser));
    parser->frame = frame;
    parser->state = USB_INFER_STATE_SCAN;
}

static void finish(usb_infer_parser_t *parser, usb_infer_event_t *event, usb_infer_event_type_t type,
                   usb_infer_status_t status)
{
    event->type = type;
    event->seq = parser->seq;
    event->status = status;
    event->include_logits = parser->include_logits;
    parser->state = USB_INFER_STATE_SCAN;
    parser->window = 0;
}

static void scan(usb_infer_parser_t *parser, uint8_t byte)
{
    parser->window = (parser->window << 8) | byte;
    if (parser->window == MAGIC_IMAGE || parser->window == MAGIC_IMAGE_V2) {
        parser->include_logits = parser->window == MAGIC_IMAGE_V2;
        parser->state = USB_INFER_STATE_IMG_HEADER;
    } else if (parser->window == MAGIC_INFO) {
        parser->include_logits = false;
        parser->state = USB_INFER_STATE_INFO_HEADER;
    } else {
        return;
    }
    parser->header_len = 0;
}

static void header_byte(usb_infer_parser_t *parser, uint8_t byte, usb_infer_event_t *event)
{
    const bool is_image = parser->state == USB_INFER_STATE_IMG_HEADER;
    const uint32_t header_size = is_image ? USB_INFER_IMG_HEADER_SIZE - 4 : USB_INFER_INFO_REQUEST_SIZE - 4;

    parser->header[parser->header_len++] = byte;
    if (parser->header_len < header_size) {
        return;
    }
    parser->seq = get_le32(parser->header);
    if (!is_image) {
        finish(parser, event, USB_INFER_EVENT_INFO, USB_INFER_STATUS_OK);
    } else if (get_le32(parser->header + 4) != USB_INFER_FRAME_BYTES) {
        finish(parser, event, USB_INFER_EVENT_REJECTED, USB_INFER_STATUS_BAD_LENGTH);
    } else {
        parser->expected_crc = get_le32(parser->header + 8);
        parser->received = 0;
        parser->crc = 0;
        parser->state = USB_INFER_STATE_PAYLOAD;
    }
}

static size_t payload_bytes(usb_infer_parser_t *parser, const uint8_t *data, size_t len,
                            usb_infer_event_t *event)
{
    const size_t missing = USB_INFER_FRAME_BYTES - parser->received;
    const size_t count = len < missing ? len : missing;

    memcpy(parser->frame + parser->received, data, count);
    parser->crc = usb_infer_crc32(parser->crc, data, count);
    parser->received += (uint32_t)count;
    if (parser->received == USB_INFER_FRAME_BYTES) {
        if (parser->crc == parser->expected_crc) {
            finish(parser, event, USB_INFER_EVENT_IMAGE, USB_INFER_STATUS_OK);
        } else {
            finish(parser, event, USB_INFER_EVENT_REJECTED, USB_INFER_STATUS_BAD_CRC);
        }
    }
    return count;
}

size_t usb_infer_parser_feed(usb_infer_parser_t *parser, const uint8_t *data, size_t len,
                             usb_infer_event_t *event)
{
    size_t used = 0;

    event->type = USB_INFER_EVENT_NONE;
    event->seq = 0;
    event->status = USB_INFER_STATUS_OK;
    event->include_logits = false;
    while (used < len && event->type == USB_INFER_EVENT_NONE) {
        switch (parser->state) {
        case USB_INFER_STATE_SCAN:
            scan(parser, data[used++]);
            break;
        case USB_INFER_STATE_IMG_HEADER:
        case USB_INFER_STATE_INFO_HEADER:
            header_byte(parser, data[used++], event);
            break;
        case USB_INFER_STATE_PAYLOAD:
            used += payload_bytes(parser, data + used, len - used, event);
            break;
        }
    }
    return used;
}

bool usb_infer_parser_idle(usb_infer_parser_t *parser, uint32_t idle_ms)
{
    if (idle_ms < USB_INFER_IDLE_TIMEOUT_MS) {
        return false;
    }
    const bool abandoned = parser->state != USB_INFER_STATE_SCAN;
    usb_infer_parser_init(parser, parser->frame);
    return abandoned;
}

void usb_infer_encode_result(uint8_t out[USB_INFER_RESULT_SIZE], uint32_t seq,
                             const usb_infer_result_t *result)
{
    memset(out, 0, USB_INFER_RESULT_SIZE);
    memcpy(out, "RES1", 4);
    put_le32(out + 4, seq);
    out[8] = USB_INFER_STATUS_OK;
    out[9] = result->top_class;
    put_le32(out + 12, result->preprocess_us);
    put_le32(out + 16, result->invoke_us);
    for (int i = 0; i < USB_INFER_NUM_CLASSES; ++i) {
        put_f32(out + 20 + 4 * i, result->scores[i]);
    }
}

void usb_infer_encode_error(uint8_t out[USB_INFER_RESULT_SIZE], uint32_t seq, usb_infer_status_t status)
{
    memset(out, 0, USB_INFER_RESULT_SIZE);
    memcpy(out, "RES1", 4);
    put_le32(out + 4, seq);
    out[8] = (uint8_t)status;
}

void usb_infer_encode_result_v2(uint8_t out[USB_INFER_RESULT_V2_SIZE], uint32_t seq,
                                const usb_infer_result_t *result)
{
    usb_infer_encode_result(out, seq, result);
    out[3] = '2';
    for (int i = 0; i < USB_INFER_NUM_CLASSES; ++i) {
        put_f32(out + USB_INFER_RESULT_SIZE + 4 * i, result->logits[i]);
    }
}

void usb_infer_encode_error_v2(uint8_t out[USB_INFER_RESULT_V2_SIZE], uint32_t seq,
                               usb_infer_status_t status)
{
    memset(out, 0, USB_INFER_RESULT_V2_SIZE);
    usb_infer_encode_error(out, seq, status);
    out[3] = '2';
}

void usb_infer_encode_info(uint8_t out[USB_INFER_INFO_RESPONSE_SIZE], uint32_t seq,
                           uint32_t model_bytes, uint32_t model_crc32)
{
    memset(out, 0, USB_INFER_INFO_RESPONSE_SIZE);
    memcpy(out, "NFO1", 4);
    put_le32(out + 4, seq);
    put_le32(out + 8, USB_INFER_FRAME_BYTES);
    put_le32(out + 12, model_bytes);
    put_le32(out + 16, model_crc32);
    out[20] = USB_INFER_NUM_CLASSES;
    out[21] = USB_INFER_FEATURE_LOGITS;
}
