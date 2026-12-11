#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define MESSAGE_MAX_PACKET_SIZE 255
#define MESSAGE_HEADER_SIZE 11
#define MESSAGE_MAX_PAYLOAD_SIZE (MESSAGE_MAX_PACKET_SIZE - MESSAGE_HEADER_SIZE)
#define MESSAGE_IMAGEWOOF_CLASS_COUNT 10
#define MESSAGE_RESULT_BATCH_ENTRY_SIZE 7
#define MESSAGE_MAX_RESULT_BATCH_COUNT ((MESSAGE_MAX_PAYLOAD_SIZE - 1) / MESSAGE_RESULT_BATCH_ENTRY_SIZE)
#define MESSAGE_MAX_RESULT_LABEL_LENGTH 63
#define MESSAGE_RAW_IMAGE_WIDTH 320
#define MESSAGE_RAW_IMAGE_HEIGHT 240
#define MESSAGE_RAW_IMAGE_BYTES_PER_PIXEL 2
#define MESSAGE_RAW_IMAGE_SIZE (MESSAGE_RAW_IMAGE_WIDTH * MESSAGE_RAW_IMAGE_HEIGHT * MESSAGE_RAW_IMAGE_BYTES_PER_PIXEL)
#define MESSAGE_RAW_IMAGE_FRAGMENT_COUNT \
    ((MESSAGE_RAW_IMAGE_SIZE + MESSAGE_MAX_PAYLOAD_SIZE - 1) / MESSAGE_MAX_PAYLOAD_SIZE)
#define MESSAGE_UART_IMAGE_HEADER_SIZE 16

typedef enum {
    MESSAGE_PIXEL_FORMAT_RGB565 = 1,
} message_pixel_format_t;

typedef enum {
    MESSAGE_TYPE_RESULT = 1,
    MESSAGE_TYPE_RAW_IMAGE = 2,
    MESSAGE_TYPE_ACK = 3,
    MESSAGE_TYPE_RESULT_BATCH = 8,
} message_type_t;

typedef struct {
    message_type_t type;
    uint16_t message_id;
    uint16_t fragment_index;
    uint16_t fragment_count;
    const uint8_t *payload;
    uint8_t payload_length;
} message_packet_t;

typedef struct {
    uint32_t image_id;
    uint8_t class_index;
    uint16_t confidence_per_mille;
} message_result_batch_entry_t;

bool message_encode_result(uint8_t *packet, size_t packet_size, uint16_t message_id,
                           const char *label, uint16_t confidence_per_mille,
                           size_t *encoded_length);
bool message_encode_result_batch(uint8_t *packet, size_t packet_size, uint16_t message_id,
                                 const message_result_batch_entry_t *entries, uint8_t entry_count,
                                 size_t *encoded_length);
bool message_encode_raw_image_fragment(uint8_t *packet, size_t packet_size, uint16_t message_id,
                                       uint16_t fragment_index, uint16_t fragment_count,
                                       const uint8_t *image_data, size_t image_data_length,
                                       size_t *encoded_length);
bool message_encode_ack(uint8_t *packet, size_t packet_size, uint16_t message_id,
                        uint16_t fragment_index, uint16_t fragment_count, size_t *encoded_length);
bool message_decode(const uint8_t *packet, size_t packet_length, message_packet_t *message);
bool message_decode_result_batch(const message_packet_t *message,
                                 message_result_batch_entry_t *entries, uint8_t entries_capacity,
                                 uint8_t *entry_count);
bool message_encode_uart_image_header(uint8_t header[MESSAGE_UART_IMAGE_HEADER_SIZE], uint16_t message_id,
                                      size_t image_size);