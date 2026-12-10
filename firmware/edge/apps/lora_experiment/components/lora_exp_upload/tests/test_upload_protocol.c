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

    const upload_local_report_t local = {
        .result_id = 0x1234,
        .status = UPLOAD_LOCAL_LORA_FAILED,
        .class_index = 9,
        .confidence_per_mille = 873,
        .retries = 1,
        .ack_timeouts = 2,
        .preprocess_us = 0x01020304u,
        .invoke_us = 0x05060708u,
        .initial_wait_us = 10,
        .airtime_us = 19264,
        .duty_wait_us = 0,
        .ack_wait_us = 5000123,
        .total_us = 0xA0B0C0D0u,
        .capture_us = 123456,
        .resize_us = UPLOAD_NOT_MEASURED,
    };
    uint8_t local_record[UPLOAD_LOCAL_SIZE];
    memset(local_record, 0xFF, sizeof(local_record));
    upload_encode_local(local_record, 7, &local);
    static const uint8_t expected_local[UPLOAD_LOCAL_SIZE] = {
        'L', 'O', 'C', '1', 7, 0, 0, 0, 0x34, 0x12, 2, 9, 0x69, 0x03, 1, 2,
        0x04, 0x03, 0x02, 0x01, 0x08, 0x07, 0x06, 0x05, 0x0A, 0x00, 0x00, 0x00,
        0x40, 0x4B, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0xBB, 0x4B, 0x4C, 0x00,
        0xD0, 0xC0, 0xB0, 0xA0, 0x40, 0xE2, 0x01, 0x00, 0xFF, 0xFF, 0xFF, 0xFF};
    assert(memcmp(local_record, expected_local, sizeof(expected_local)) == 0);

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
