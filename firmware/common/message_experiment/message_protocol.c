#include "message_protocol.h"

#include <string.h>
#include <stdio.h>

#define MESSAGE_MAGIC_0 0x4C
#define MESSAGE_MAGIC_1 0x52
#define MESSAGE_VERSION 2

_Static_assert(MESSAGE_HEADER_SIZE + 1 + MESSAGE_MAX_RESULT_BATCH_COUNT * MESSAGE_RESULT_BATCH_ENTRY_SIZE <=
               MESSAGE_MAX_PACKET_SIZE, "result batches must fit one LoRa packet");

static void write_u16(uint8_t *buffer, uint16_t value)
{
    buffer[0] = (uint8_t)(value >> 8);
    buffer[1] = (uint8_t)value;
}

static uint32_t read_u32(const uint8_t *buffer)
{
    return ((uint32_t)buffer[0] << 24) | ((uint32_t)buffer[1] << 16) |
           ((uint32_t)buffer[2] << 8) | buffer[3];
}

static uint16_t read_u16(const uint8_t *buffer)
{
    return ((uint16_t)buffer[0] << 8) | buffer[1];
}

static bool result_batch_payload_is_valid(const uint8_t *payload, size_t payload_length)
{
    if (payload == NULL || payload_length < 1) {
        return false;
    }
    const uint8_t count = payload[0];
    if (count == 0 || count > MESSAGE_MAX_RESULT_BATCH_COUNT ||
        payload_length != 1 + (size_t)count * MESSAGE_RESULT_BATCH_ENTRY_SIZE) {
        return false;
    }
    for (uint8_t i = 0; i < count; ++i) {
        const uint8_t *entry = &payload[1 + (size_t)i * MESSAGE_RESULT_BATCH_ENTRY_SIZE];
        if (entry[4] >= MESSAGE_IMAGEWOOF_CLASS_COUNT || read_u16(&entry[5]) > 1000) {
            return false;
        }
    }
    return true;
}

static void write_u32(uint8_t *buffer, uint32_t value)
{
    buffer[0] = (uint8_t)(value >> 24);
    buffer[1] = (uint8_t)(value >> 16);
    buffer[2] = (uint8_t)(value >> 8);
    buffer[3] = (uint8_t)value;
}

static bool encode_packet(uint8_t *packet, size_t packet_size, message_type_t type,
                          uint16_t message_id, uint16_t fragment_index, uint16_t fragment_count,
                          const uint8_t *payload, size_t payload_length, size_t *encoded_length)
{
    if (packet == NULL || (payload == NULL && payload_length != 0) || encoded_length == NULL ||
        payload_length > MESSAGE_MAX_PAYLOAD_SIZE ||
        packet_size < MESSAGE_HEADER_SIZE + payload_length || fragment_count == 0 || fragment_index >= fragment_count) {
        return false;
    }

    packet[0] = MESSAGE_MAGIC_0;
    packet[1] = MESSAGE_MAGIC_1;
    packet[2] = MESSAGE_VERSION;
    packet[3] = (uint8_t)type;
    write_u16(&packet[4], message_id);
    write_u16(&packet[6], fragment_index);
    write_u16(&packet[8], fragment_count);
    packet[10] = (uint8_t)payload_length;
    if (payload_length != 0) {
        memcpy(&packet[MESSAGE_HEADER_SIZE], payload, payload_length);
    }
    *encoded_length = MESSAGE_HEADER_SIZE + payload_length;
    return true;
}

bool message_encode_result(uint8_t *packet, size_t packet_size, uint16_t message_id,
                           const char *label, uint16_t confidence_per_mille,
                           size_t *encoded_length)
{
    if (label == NULL) {
        return false;
    }

    size_t label_length = strnlen(label, MESSAGE_MAX_RESULT_LABEL_LENGTH + 1);
    if (label_length == 0 || label_length > MESSAGE_MAX_RESULT_LABEL_LENGTH) {
        return false;
    }

    uint8_t payload[MESSAGE_MAX_RESULT_LABEL_LENGTH + 3];
    payload[0] = (uint8_t)label_length;
    memcpy(&payload[1], label, label_length);
    write_u16(&payload[label_length + 1], confidence_per_mille);
    return encode_packet(packet, packet_size, MESSAGE_TYPE_RESULT, message_id, 0, 1, payload,
                         label_length + 3, encoded_length);
}

bool message_encode_result_batch(uint8_t *packet, size_t packet_size, uint16_t message_id,
                                 const message_result_batch_entry_t *entries, uint8_t entry_count,
                                 size_t *encoded_length)
{
    if (entries == NULL || entry_count == 0 || entry_count > MESSAGE_MAX_RESULT_BATCH_COUNT) {
        return false;
    }

    uint8_t payload[MESSAGE_MAX_PAYLOAD_SIZE];
    payload[0] = entry_count;
    for (uint8_t i = 0; i < entry_count; ++i) {
        if (entries[i].class_index >= MESSAGE_IMAGEWOOF_CLASS_COUNT ||
            entries[i].confidence_per_mille > 1000) {
            return false;
        }
        uint8_t *entry = &payload[1 + (size_t)i * MESSAGE_RESULT_BATCH_ENTRY_SIZE];
        write_u32(entry, entries[i].image_id);
        entry[4] = entries[i].class_index;
        write_u16(&entry[5], entries[i].confidence_per_mille);
    }
    const size_t payload_length = 1 + (size_t)entry_count * MESSAGE_RESULT_BATCH_ENTRY_SIZE;
    return encode_packet(packet, packet_size, MESSAGE_TYPE_RESULT_BATCH, message_id, 0, 1, payload,
                         payload_length, encoded_length);
}

bool message_encode_image_fragment(uint8_t *packet, size_t packet_size, uint16_t message_id,
                                   uint16_t fragment_index, uint16_t fragment_count,
                                   const uint8_t *image_data, size_t image_data_length,
                                   size_t *encoded_length)
{
    return encode_packet(packet, packet_size, MESSAGE_TYPE_IMAGE, message_id, fragment_index,
                         fragment_count, image_data, image_data_length, encoded_length);
}

bool message_encode_image_metadata(uint8_t *packet, size_t packet_size, uint16_t message_id,
                                   const message_image_metadata_t *metadata, size_t *encoded_length)
{
    if (metadata == NULL || metadata->image_size == 0 || metadata->image_size > MESSAGE_MAX_IMAGE_SIZE ||
        (metadata->image_format != MESSAGE_IMAGE_FORMAT_RAW &&
         metadata->image_format != MESSAGE_IMAGE_FORMAT_JPEG) ||
        (metadata->image_format == MESSAGE_IMAGE_FORMAT_RAW && metadata->jpeg_quality != 0) ||
        (metadata->has_retry_metrics &&
         (metadata->ack_timeout_ms == 0 || metadata->data_ack_timeouts > metadata->data_retries)) ||
        (metadata->has_timing_metrics && !metadata->has_retry_metrics) ||
        (metadata->image_format == MESSAGE_IMAGE_FORMAT_JPEG &&
         (metadata->jpeg_quality < 2 || metadata->jpeg_quality > 100))) {
        return false;
    }

    uint8_t payload[MESSAGE_IMAGE_METADATA_TIMING_SIZE];
    write_u32(&payload[0], metadata->image_size);
    payload[4] = (uint8_t)metadata->image_format;
    payload[5] = metadata->jpeg_quality;
    write_u32(&payload[6], metadata->sender_elapsed_ms);
    write_u16(&payload[10], metadata->data_retries);
    write_u16(&payload[12], metadata->data_ack_timeouts);
    write_u32(&payload[14], metadata->ack_timeout_ms);
    write_u32(&payload[18], metadata->encode_us);
    write_u32(&payload[22], metadata->initial_wait_ms);
    write_u32(&payload[26], metadata->airtime_ms);
    write_u32(&payload[30], metadata->tx_busy_ms);
    write_u32(&payload[34], metadata->duty_wait_ms);
    write_u32(&payload[38], metadata->ack_wait_ms);
    const size_t payload_length = metadata->has_timing_metrics ? MESSAGE_IMAGE_METADATA_TIMING_SIZE :
                                  metadata->has_retry_metrics ? MESSAGE_IMAGE_METADATA_SIZE :
                                  MESSAGE_IMAGE_METADATA_LEGACY_SIZE;
    return encode_packet(packet, packet_size, MESSAGE_TYPE_IMAGE_METADATA, message_id, 0, 1, payload,
                         payload_length, encoded_length);
}

bool message_encode_ack(uint8_t *packet, size_t packet_size, uint16_t message_id,
                        uint16_t fragment_index, uint16_t fragment_count, size_t *encoded_length)
{
    return encode_packet(packet, packet_size, MESSAGE_TYPE_ACK, message_id, fragment_index,
                         fragment_count, NULL, 0, encoded_length);
}

bool message_encode_start(uint8_t *packet, size_t packet_size, uint16_t command_id, size_t *encoded_length)
{
    return encode_packet(packet, packet_size, MESSAGE_TYPE_START, command_id, 0, 1, NULL, 0, encoded_length);
}

bool message_encode_experiment_status(uint8_t *packet, size_t packet_size, uint16_t command_id,
                                      message_experiment_status_t status, size_t *encoded_length)
{
    if (status < MESSAGE_EXPERIMENT_ACCEPTED || status > MESSAGE_EXPERIMENT_UNREACHABLE) {
        return false;
    }
    uint8_t payload = (uint8_t)status;
    return encode_packet(packet, packet_size, MESSAGE_TYPE_EXPERIMENT_STATUS, command_id, 0, 1,
                         &payload, 1, encoded_length);
}

bool message_encode_forward_report(uint8_t *packet, size_t packet_size, uint16_t message_id,
                                   uint32_t forward_us, uint32_t forwarded_bytes, size_t *encoded_length)
{
    uint8_t payload[MESSAGE_FORWARD_REPORT_SIZE];
    write_u32(&payload[0], forward_us);
    write_u32(&payload[4], forwarded_bytes);
    return encode_packet(packet, packet_size, MESSAGE_TYPE_FORWARD_REPORT, message_id, 0, 1,
                         payload, sizeof(payload), encoded_length);
}

bool message_decode(const uint8_t *packet, size_t packet_length, message_packet_t *message)
{
    if (packet == NULL || message == NULL || packet_length < MESSAGE_HEADER_SIZE ||
        packet_length > MESSAGE_MAX_PACKET_SIZE ||
        packet[0] != MESSAGE_MAGIC_0 || packet[1] != MESSAGE_MAGIC_1 || packet[2] != MESSAGE_VERSION ||
        (packet[3] != MESSAGE_TYPE_RESULT && packet[3] != MESSAGE_TYPE_IMAGE &&
         packet[3] != MESSAGE_TYPE_ACK && packet[3] != MESSAGE_TYPE_IMAGE_METADATA &&
         packet[3] != MESSAGE_TYPE_START && packet[3] != MESSAGE_TYPE_EXPERIMENT_STATUS &&
         packet[3] != MESSAGE_TYPE_FORWARD_REPORT && packet[3] != MESSAGE_TYPE_RESULT_BATCH) ||
        packet[10] != packet_length - MESSAGE_HEADER_SIZE) {
        return false;
    }

    uint16_t fragment_index = read_u16(&packet[6]);
    uint16_t fragment_count = read_u16(&packet[8]);
    if (fragment_count == 0 || fragment_index >= fragment_count) {
        return false;
    }
    if (packet[3] == MESSAGE_TYPE_START &&
        (fragment_index != 0 || fragment_count != 1 || packet[10] != 0)) {
        return false;
    }
    if (packet[3] == MESSAGE_TYPE_EXPERIMENT_STATUS &&
        (fragment_index != 0 || fragment_count != 1 || packet[10] != 1 ||
         packet[MESSAGE_HEADER_SIZE] < MESSAGE_EXPERIMENT_ACCEPTED ||
         packet[MESSAGE_HEADER_SIZE] > MESSAGE_EXPERIMENT_UNREACHABLE)) {
        return false;
    }
    if (packet[3] == MESSAGE_TYPE_FORWARD_REPORT &&
        (fragment_index != 0 || fragment_count != 1 || packet[10] != MESSAGE_FORWARD_REPORT_SIZE)) {
        return false;
    }
    if (packet[3] == MESSAGE_TYPE_RESULT_BATCH &&
        (fragment_index != 0 || fragment_count != 1 ||
         !result_batch_payload_is_valid(&packet[MESSAGE_HEADER_SIZE], packet[10]))) {
        return false;
    }

    message->type = (message_type_t)packet[3];
    message->message_id = read_u16(&packet[4]);
    message->fragment_index = fragment_index;
    message->fragment_count = fragment_count;
    message->payload = &packet[MESSAGE_HEADER_SIZE];
    message->payload_length = packet[10];
    return true;
}

bool message_decode_result_batch(const message_packet_t *message,
                                 message_result_batch_entry_t *entries, uint8_t entries_capacity,
                                 uint8_t *entry_count)
{
    if (message == NULL || entries == NULL || entry_count == NULL ||
        message->type != MESSAGE_TYPE_RESULT_BATCH || message->fragment_index != 0 ||
        message->fragment_count != 1 ||
        !result_batch_payload_is_valid(message->payload, message->payload_length)) {
        return false;
    }
    const uint8_t count = message->payload[0];
    if (entries_capacity < count) {
        return false;
    }
    for (uint8_t i = 0; i < count; ++i) {
        const uint8_t *entry = &message->payload[1 + (size_t)i * MESSAGE_RESULT_BATCH_ENTRY_SIZE];
        entries[i].image_id = read_u32(entry);
        entries[i].class_index = entry[4];
        entries[i].confidence_per_mille = read_u16(&entry[5]);
    }
    *entry_count = count;
    return true;
}

bool message_decode_image_metadata(const message_packet_t *message, message_image_metadata_t *metadata)
{
    if (message == NULL || metadata == NULL || message->type != MESSAGE_TYPE_IMAGE_METADATA ||
        message->fragment_index != 0 || message->fragment_count != 1 ||
        (message->payload_length != MESSAGE_IMAGE_METADATA_SIZE &&
         message->payload_length != MESSAGE_IMAGE_METADATA_LEGACY_SIZE &&
         message->payload_length != MESSAGE_IMAGE_METADATA_TIMING_SIZE)) {
        return false;
    }

    metadata->image_size = read_u32(&message->payload[0]);
    metadata->image_format = (message_image_format_t)message->payload[4];
    metadata->jpeg_quality = message->payload[5];
    metadata->sender_elapsed_ms = read_u32(&message->payload[6]);
    metadata->has_retry_metrics = message->payload_length >= MESSAGE_IMAGE_METADATA_SIZE;
    metadata->data_retries = metadata->has_retry_metrics ? read_u16(&message->payload[10]) : 0;
    metadata->data_ack_timeouts = metadata->has_retry_metrics ? read_u16(&message->payload[12]) : 0;
    metadata->ack_timeout_ms = metadata->has_retry_metrics ? read_u32(&message->payload[14]) : 0;
    metadata->has_timing_metrics = message->payload_length == MESSAGE_IMAGE_METADATA_TIMING_SIZE;
    metadata->encode_us = metadata->has_timing_metrics ? read_u32(&message->payload[18]) : 0;
    metadata->initial_wait_ms = metadata->has_timing_metrics ? read_u32(&message->payload[22]) : 0;
    metadata->airtime_ms = metadata->has_timing_metrics ? read_u32(&message->payload[26]) : 0;
    metadata->tx_busy_ms = metadata->has_timing_metrics ? read_u32(&message->payload[30]) : 0;
    metadata->duty_wait_ms = metadata->has_timing_metrics ? read_u32(&message->payload[34]) : 0;
    metadata->ack_wait_ms = metadata->has_timing_metrics ? read_u32(&message->payload[38]) : 0;
    if (metadata->has_retry_metrics &&
        (metadata->ack_timeout_ms == 0 || metadata->data_ack_timeouts > metadata->data_retries)) {
        return false;
    }
    return metadata->image_size > 0 && metadata->image_size <= MESSAGE_MAX_IMAGE_SIZE &&
           ((metadata->image_format == MESSAGE_IMAGE_FORMAT_RAW && metadata->jpeg_quality == 0) ||
            (metadata->image_format == MESSAGE_IMAGE_FORMAT_JPEG &&
             metadata->jpeg_quality >= 2 && metadata->jpeg_quality <= 100));
}

bool message_image_fragment_is_valid(const message_packet_t *message)
{
    const size_t maximum_fragments =
        (MESSAGE_MAX_IMAGE_SIZE + MESSAGE_MAX_PAYLOAD_SIZE - 1) / MESSAGE_MAX_PAYLOAD_SIZE;
    if (message == NULL || message->type != MESSAGE_TYPE_IMAGE ||
        message->fragment_count == 0 || message->fragment_count > maximum_fragments ||
        message->fragment_index >= message->fragment_count ||
        message->payload == NULL || message->payload_length == 0 ||
        message->payload_length > MESSAGE_MAX_PAYLOAD_SIZE) {
        return false;
    }
    const size_t offset = (size_t)message->fragment_index * MESSAGE_MAX_PAYLOAD_SIZE;
    return offset + message->payload_length <= MESSAGE_MAX_IMAGE_SIZE &&
           (message->fragment_index + 1 == message->fragment_count ||
            message->payload_length == MESSAGE_MAX_PAYLOAD_SIZE);
}

bool message_format_image_measurements(char *json, size_t capacity, uint16_t message_id,
                                        const message_receiver_measurements_t *receiver,
                                        const message_image_metadata_t *metadata, size_t *json_length)
{
    if (json == NULL || capacity == 0 || receiver == NULL || metadata == NULL || json_length == NULL ||
        metadata->image_size == 0 || metadata->image_size > MESSAGE_MAX_IMAGE_SIZE ||
        (metadata->image_format != MESSAGE_IMAGE_FORMAT_RAW &&
         metadata->image_format != MESSAGE_IMAGE_FORMAT_JPEG) ||
        (metadata->has_retry_metrics &&
         (metadata->ack_timeout_ms == 0 || metadata->data_ack_timeouts > metadata->data_retries))) {
        return false;
    }

    const bool is_raw = metadata->image_format == MESSAGE_IMAGE_FORMAT_RAW;
    char quality[4] = "0";
    if (!is_raw) {
        snprintf(quality, sizeof(quality), "%u", metadata->jpeg_quality);
    }
    char retry_fields[192] = "";
    if (metadata->has_retry_metrics) {
        const int length = snprintf(retry_fields, sizeof(retry_fields),
                                    ",\"data_retries\":%u,\"data_ack_timeouts\":%u,"
                                    "\"ack_timeout_ms\":%lu,\"expected_retry_delay_ms\":%llu",
                                    metadata->data_retries, metadata->data_ack_timeouts,
                                    (unsigned long)metadata->ack_timeout_ms,
                                    (unsigned long long)metadata->data_ack_timeouts *
                                        metadata->ack_timeout_ms);
        if (length < 0 || (size_t)length >= sizeof(retry_fields)) {
            return false;
        }
    }
    char timing_fields[256] = "";
    if (metadata->has_timing_metrics) {
        const int length = snprintf(timing_fields, sizeof(timing_fields),
                                    ",\"edge_encode_us\":%lu,\"edge_initial_wait_ms\":%lu,"
                                    "\"edge_airtime_ms\":%lu,\"edge_tx_busy_ms\":%lu,"
                                    "\"edge_duty_wait_ms\":%lu,\"edge_ack_wait_ms\":%lu",
                                    (unsigned long)metadata->encode_us,
                                    (unsigned long)metadata->initial_wait_ms,
                                    (unsigned long)metadata->airtime_ms,
                                    (unsigned long)metadata->tx_busy_ms,
                                    (unsigned long)metadata->duty_wait_ms,
                                    (unsigned long)metadata->ack_wait_ms);
        if (length < 0 || (size_t)length >= sizeof(timing_fields)) {
            return false;
        }
    }
    char receiver_fields[192] = "";
    if (receiver->has_timing) {
        const int length = snprintf(receiver_fields, sizeof(receiver_fields),
                                    ",\"receiver_metadata_wait_ms\":%lu,"
                                    "\"receiver_ack_duty_wait_ms\":%lu,"
                                    "\"receiver_ack_airtime_ms\":%lu,\"duplicate_fragments\":%u",
                                    (unsigned long)receiver->metadata_wait_ms,
                                    (unsigned long)receiver->ack_duty_wait_ms,
                                    (unsigned long)receiver->ack_airtime_ms,
                                    receiver->duplicate_fragments);
        if (length < 0 || (size_t)length >= sizeof(receiver_fields)) {
            return false;
        }
    }
    const int length = snprintf(json, capacity,
                                "{\"image_number\":%u,\"image_size_bytes\":%lu,"
                                "\"transfer_duration_ms\":%lu,\"image_type\":\"%s\","
                                "\"jpeg_quality\":%s,\"compression_ratio\":%.6f,"
                                "\"raw_size_bytes\":%u,\"sender_elapsed_ms\":%lu%s%s%s}",
                                message_id, (unsigned long)metadata->image_size,
                                (unsigned long)receiver->receive_duration_ms, is_raw ? "RAW" : "JPEG",
                                is_raw ? "null" : quality,
                                (double)MESSAGE_RAW_IMAGE_SIZE / metadata->image_size,
                                MESSAGE_RAW_IMAGE_SIZE, (unsigned long)metadata->sender_elapsed_ms,
                                retry_fields, timing_fields, receiver_fields);
    if (length < 0 || (size_t)length >= capacity) {
        return false;
    }
    *json_length = (size_t)length;
    return true;
}

bool message_encode_uart_image_header(uint8_t header[MESSAGE_UART_IMAGE_HEADER_SIZE], uint16_t message_id,
                                      size_t image_size, message_image_format_t image_format,
                                      uint8_t jpeg_quality, size_t metadata_size)
{
    if (header == NULL || image_size == 0 || image_size > MESSAGE_MAX_IMAGE_SIZE ||
        metadata_size == 0 || metadata_size > MESSAGE_MAX_METADATA_SIZE ||
        (image_format != MESSAGE_IMAGE_FORMAT_RAW && image_format != MESSAGE_IMAGE_FORMAT_JPEG) ||
        (image_format == MESSAGE_IMAGE_FORMAT_RAW && jpeg_quality != 0) ||
        (image_format == MESSAGE_IMAGE_FORMAT_JPEG && (jpeg_quality < 2 || jpeg_quality > 100))) {
        return false;
    }

    header[0] = 0x4C;
    header[1] = 0x55;
    header[2] = MESSAGE_VERSION;
    header[3] = MESSAGE_TYPE_IMAGE;
    write_u16(&header[4], message_id);
    write_u16(&header[6], MESSAGE_RAW_IMAGE_WIDTH);
    write_u16(&header[8], MESSAGE_RAW_IMAGE_HEIGHT);
    header[10] = (uint8_t)image_format;
    header[11] = jpeg_quality;
    write_u32(&header[12], (uint32_t)image_size);
    write_u32(&header[16], (uint32_t)metadata_size);
    return true;
}