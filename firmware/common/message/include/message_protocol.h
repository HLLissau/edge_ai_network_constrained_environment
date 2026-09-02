#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define MESSAGE_MAX_PACKET_SIZE 255
#define MESSAGE_HEADER_SIZE 11
#define MESSAGE_MAX_PAYLOAD_SIZE (MESSAGE_MAX_PACKET_SIZE - MESSAGE_HEADER_SIZE)
#define MESSAGE_MAX_RESULT_LABEL_LENGTH 63

typedef enum {
    MESSAGE_TYPE_RESULT = 1,
    MESSAGE_TYPE_RAW_IMAGE = 2,
} message_type_t;

typedef struct {
    message_type_t type;
    uint16_t message_id;
    uint16_t fragment_index;
    uint16_t fragment_count;
    const uint8_t *payload;
    uint8_t payload_length;
} message_packet_t;

bool message_encode_result(uint8_t *packet, size_t packet_size, uint16_t message_id,
                           const char *label, uint16_t confidence_per_mille,
                           size_t *encoded_length);
bool message_encode_raw_image_fragment(uint8_t *packet, size_t packet_size, uint16_t message_id,
                                       uint16_t fragment_index, uint16_t fragment_count,
                                       const uint8_t *image_data, size_t image_data_length,
                                       size_t *encoded_length);
bool message_decode(const uint8_t *packet, size_t packet_length, message_packet_t *message);