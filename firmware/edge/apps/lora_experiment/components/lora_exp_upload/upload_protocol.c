#include "upload_protocol.h"

#include <string.h>

static void write_u16(uint8_t *out, uint16_t value)
{
    out[0] = (uint8_t)value;
    out[1] = (uint8_t)(value >> 8);
}

static void write_u32(uint8_t *out, uint32_t value)
{
    for (int i = 0; i < 4; ++i) {
        out[i] = (uint8_t)(value >> (8 * i));
    }
}

void upload_encode_accept(uint8_t out[UPLOAD_ACCEPT_SIZE], uint32_t seq, upload_status_t status,
                          uint8_t variant_count)
{
    memset(out, 0, UPLOAD_ACCEPT_SIZE);
    memcpy(out, "UPL1", 4);
    write_u32(&out[4], seq);
    out[8] = (uint8_t)status;
    out[9] = variant_count;
}

void upload_encode_variant(uint8_t out[UPLOAD_VARIANT_SIZE], uint32_t seq,
                           const upload_variant_report_t *report)
{
    memset(out, 0, UPLOAD_VARIANT_SIZE);
    memcpy(out, "VAR1", 4);
    write_u32(&out[4], seq);
    write_u16(&out[8], report->image_id);
    out[10] = report->format;
    out[11] = report->jpeg_quality;
    out[12] = (uint8_t)report->status;
    write_u32(&out[16], report->image_size);
    write_u32(&out[20], report->encode_us);
    write_u32(&out[24], report->edge_total_ms);
}

void upload_encode_end(uint8_t out[UPLOAD_END_SIZE], uint32_t seq, upload_status_t status,
                       uint8_t delivered, uint32_t total_ms)
{
    memset(out, 0, UPLOAD_END_SIZE);
    memcpy(out, "END1", 4);
    write_u32(&out[4], seq);
    out[8] = (uint8_t)status;
    out[9] = delivered;
    write_u32(&out[12], total_ms);
}
