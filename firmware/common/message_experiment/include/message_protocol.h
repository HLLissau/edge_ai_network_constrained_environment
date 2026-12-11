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
#define MESSAGE_RAW_IMAGE_WIDTH 224
#define MESSAGE_RAW_IMAGE_HEIGHT 224
#define MESSAGE_RAW_IMAGE_BYTES_PER_PIXEL 2
#define MESSAGE_RAW_IMAGE_SIZE (MESSAGE_RAW_IMAGE_WIDTH * MESSAGE_RAW_IMAGE_HEIGHT * MESSAGE_RAW_IMAGE_BYTES_PER_PIXEL)
#define MESSAGE_MAX_IMAGE_SIZE (MESSAGE_RAW_IMAGE_SIZE * 2)
#define MESSAGE_MAX_METADATA_SIZE 1024
#define MESSAGE_UART_IMAGE_HEADER_SIZE 20
#define MESSAGE_IMAGE_METADATA_LEGACY_SIZE 10
#define MESSAGE_IMAGE_METADATA_SIZE 18
#define MESSAGE_IMAGE_METADATA_TIMING_SIZE 42
#define MESSAGE_FORWARD_REPORT_SIZE 8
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
    // Receiver -> laptop only (USB): time spent forwarding one image record.
    MESSAGE_TYPE_FORWARD_REPORT = 7,
    MESSAGE_TYPE_RESULT_BATCH = 8,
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
    uint32_t image_id;
    uint8_t class_index;
    uint16_t confidence_per_mille;
} message_result_batch_entry_t;

typedef struct {
    uint32_t image_size;
    message_image_format_t image_format;
    uint8_t jpeg_quality;
    uint32_t sender_elapsed_ms;
    bool has_retry_metrics;
    uint16_t data_retries;
    uint16_t data_ack_timeouts;
    uint32_t ack_timeout_ms;
    // Edge timings; requires has_retry_metrics. The *_ms totals cover the data fragments
    // (the same window as sender_elapsed_ms) except initial_wait_ms, which is the time
    // from the image being ready to the first transmission (waiting for duty-cycle budget, if spent).
    bool has_timing_metrics;
    uint32_t encode_us;
    uint32_t initial_wait_ms;
    uint32_t airtime_ms;
    uint32_t tx_busy_ms;
    uint32_t duty_wait_ms;
    uint32_t ack_wait_ms;
} message_image_metadata_t;

typedef struct {
    uint32_t receive_duration_ms; // first to last data fragment received (reassembly window)
    bool has_timing;
    uint32_t metadata_wait_ms;    // last data fragment to metadata received
    uint32_t ack_duty_wait_ms;    // receiver ACKs delayed by its duty-cycle budget
    uint32_t ack_airtime_ms;      // calculated airtime of the receiver's ACKs
    uint16_t duplicate_fragments;
} message_receiver_measurements_t;

bool message_encode_result(uint8_t *packet, size_t packet_size, uint16_t message_id,
                           const char *label, uint16_t confidence_per_mille,
                           size_t *encoded_length);
bool message_encode_result_batch(uint8_t *packet, size_t packet_size, uint16_t message_id,
                                 const message_result_batch_entry_t *entries, uint8_t entry_count,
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
bool message_decode_result_batch(const message_packet_t *message,
                                 message_result_batch_entry_t *entries, uint8_t entries_capacity,
                                 uint8_t *entry_count);
bool message_decode_image_metadata(const message_packet_t *message, message_image_metadata_t *metadata);
bool message_image_fragment_is_valid(const message_packet_t *message);
bool message_format_image_measurements(char *json, size_t capacity, uint16_t message_id,
                                        const message_receiver_measurements_t *receiver,
                                        const message_image_metadata_t *metadata, size_t *json_length);
// Payload: forward_us u32 | forwarded_bytes u32 (big-endian).
bool message_encode_forward_report(uint8_t *packet, size_t packet_size, uint16_t message_id,
                                   uint32_t forward_us, uint32_t forwarded_bytes, size_t *encoded_length);
bool message_encode_uart_image_header(uint8_t header[MESSAGE_UART_IMAGE_HEADER_SIZE], uint16_t message_id,
                                      size_t image_size, message_image_format_t image_format,
                                      uint8_t jpeg_quality, size_t metadata_size);