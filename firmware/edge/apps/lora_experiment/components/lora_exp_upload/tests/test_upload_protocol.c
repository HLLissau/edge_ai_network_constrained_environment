#include "upload_protocol.h"

#include <assert.h>
#include <stdio.h>
#include <string.h>

int main(void)
{
    uint8_t accept[UPLOAD_ACCEPT_SIZE];
    upload_encode_accept(accept, 0x01020304u, UPLOAD_STATUS_BAD_CRC, 15);
    static const uint8_t expected_accept[UPLOAD_ACCEPT_SIZE] = {
        'U', 'P', 'L', '1', 0x04, 0x03, 0x02, 0x01, 2, 15, 0, 0};
    assert(memcmp(accept, expected_accept, sizeof(expected_accept)) == 0);

    const upload_variant_report_t report = {
        .image_id = 0xBEEF,
        .format = 2,
        .jpeg_quality = 90,
        .status = UPLOAD_VARIANT_LORA_FAILED,
        .image_size = 100352,
        .encode_us = 0x11223344u,
        .edge_total_ms = 0xA0B0C0D0u,
    };
    uint8_t variant[UPLOAD_VARIANT_SIZE];
    memset(variant, 0xFF, sizeof(variant));
    upload_encode_variant(variant, 7, &report);
    static const uint8_t expected_variant[UPLOAD_VARIANT_SIZE] = {
        'V', 'A', 'R', '1', 7, 0, 0, 0, 0xEF, 0xBE, 2, 90, 2, 0, 0, 0,
        0x00, 0x88, 0x01, 0x00, 0x44, 0x33, 0x22, 0x11, 0xD0, 0xC0, 0xB0, 0xA0};
    assert(memcmp(variant, expected_variant, sizeof(expected_variant)) == 0);

    uint8_t end[UPLOAD_END_SIZE];
    memset(end, 0xFF, sizeof(end));
    upload_encode_end(end, 7, UPLOAD_STATUS_FAILED, 14, 900000);
    static const uint8_t expected_end[UPLOAD_END_SIZE] = {
        'E', 'N', 'D', '1', 7, 0, 0, 0, 3, 14, 0, 0, 0xA0, 0xBB, 0x0D, 0x00};
    assert(memcmp(end, expected_end, sizeof(expected_end)) == 0);

    puts("Upload protocol tests passed");
    return 0;
}
