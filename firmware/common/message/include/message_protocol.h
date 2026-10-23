#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define MESSAGE_MAX_PACKET_SIZE 255
#define MESSAGE_HEADER_SIZE 11
#define MESSAGE_MAX_PAYLOAD_SIZE (MESSAGE_MAX_PACKET_SIZE - MESSAGE_HEADER_SIZE)
#define MESSAGE_MAX_RESULT_LABEL_LENGTH 63
#define MESSAGE_RAW_IMAGE_WIDTH 224
#define MESSAGE_RAW_IMAGE_HEIGHT 224
#define MESSAGE_RAW_IMAGE_BYTES_PER_PIXEL 2
#define MESSAGE_RAW_IMAGE_SIZE (MESSAGE_RAW_IMAGE_WIDTH * MESSAGE_RAW_IMAGE_HEIGHT * MESSAGE_RAW_IMAGE_BYTES_PER_PIXEL)
#define MESSAGE_MAX_IMAGE_SIZE (MESSAGE_RAW_IMAGE_SIZE * 2)
#define MESSAGE_MAX_METADATA_SIZE 512
#define MESSAGE_UART_IMAGE_HEADER_SIZE 20
#define MESSAGE_IMAGE_METADATA_LEGACY_SIZE 10
#define MESSAGE_IMAGE_METADATA_SIZE 18
#define MESSAGE_CONTROL_ACK_FRAGMENT_COUNT UINT16_MAX

typedef enum {
    MESSAGE_IMAGE_FORMAT_RAW = 1,
    MESSAGE_IMAGE_FORMAT_JPEG = 2,
} message_image_format_t;

typedef enum {
    MESSAGE_TYPE_RESULT = 1,
    MESSAGE_TYPE_IMAGE = 2,
    MESSAGE_TYPE_ACK = 3,
    MESSAGE_TYPE_IMAGE_METADATA = 4,
    MESSAGE_TYPE_START = 5,
    MESSAGE_TYPE_EXPERIMENT_STATUS = 6,
} message_type_t;

typedef enum {
    MESSAGE_EXPERIMENT_ACCEPTED = 1,
    MESSAGE_EXPERIMENT_COMPLETE = 2,
    MESSAGE_EXPERIMENT_FAILED = 3,
    MESSAGE_EXPERIMENT_BUSY = 4,
    MESSAGE_EXPERIMENT_UNREACHABLE = 5,
} message_experiment_status_t;

typedef struct {
    message_type_t type;
    uint16_t message_id;
    uint16_t fragment_index;
    uint16_t fragment_count;
    const uint8_t *payload;
    uint8_t payload_length;
} message_packet_t;

typedef struct {
    uint32_t image_size;
    message_image_format_t image_format;
    uint8_t jpeg_quality;
    uint32_t sender_elapsed_ms;
    bool has_retry_metrics;
    uint16_t data_retries;
    uint16_t data_ack_timeouts;
    uint32_t ack_timeout_ms;
} message_image_metadata_t;

bool message_encode_result(uint8_t *packet, size_t packet_size, uint16_t message_id,
                           const char *label, uint16_t confidence_per_mille,
                           size_t *encoded_length);
bool message_encode_image_fragment(uint8_t *packet, size_t packet_size, uint16_t message_id,
                                   uint16_t fragment_index, uint16_t fragment_count,
                                   const uint8_t *image_data, size_t image_data_length,
                                   size_t *encoded_length);
bool message_encode_image_metadata(uint8_t *packet, size_t packet_size, uint16_t message_id,
                                   const message_image_metadata_t *metadata, size_t *encoded_length);
bool message_encode_ack(uint8_t *packet, size_t packet_size, uint16_t message_id,
                        uint16_t fragment_index, uint16_t fragment_count, size_t *encoded_length);
bool message_encode_start(uint8_t *packet, size_t packet_size, uint16_t command_id, size_t *encoded_length);
bool message_encode_experiment_status(uint8_t *packet, size_t packet_size, uint16_t command_id,
                                      message_experiment_status_t status, size_t *encoded_length);
bool message_decode(const uint8_t *packet, size_t packet_length, message_packet_t *message);
bool message_decode_image_metadata(const message_packet_t *message, message_image_metadata_t *metadata);
bool message_image_fragment_is_valid(const message_packet_t *message);
bool message_format_image_measurements(char *json, size_t capacity, uint16_t message_id,
                                        uint32_t receive_duration_ms,
                                        const message_image_metadata_t *metadata, size_t *json_length);
bool message_encode_uart_image_header(uint8_t header[MESSAGE_UART_IMAGE_HEADER_SIZE], uint16_t message_id,
                                      size_t image_size, message_image_format_t image_format,
                                      uint8_t jpeg_quality, size_t metadata_size);