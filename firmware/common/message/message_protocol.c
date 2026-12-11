#include "message_protocol.h"

#include <string.h>

#define MESSAGE_MAGIC_0 0x4C
#define MESSAGE_MAGIC_1 0x52
#define MESSAGE_VERSION 1

_Static_assert(MESSAGE_HEADER_SIZE + 1 + MESSAGE_MAX_RESULT_BATCH_COUNT * MESSAGE_RESULT_BATCH_ENTRY_SIZE <=
               MESSAGE_MAX_PACKET_SIZE, "result batches must fit one LoRa packet");

static void write_u16(uint8_t *buffer, uint16_t value)
{
    buffer[0] = (uint8_t)(value >> 8);
    buffer[1] = (uint8_t)value;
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

bool message_encode_raw_image_fragment(uint8_t *packet, size_t packet_size, uint16_t message_id,
                                       uint16_t fragment_index, uint16_t fragment_count,
                                       const uint8_t *image_data, size_t image_data_length,
                                       size_t *encoded_length)
{
    return encode_packet(packet, packet_size, MESSAGE_TYPE_RAW_IMAGE, message_id, fragment_index,
                         fragment_count, image_data, image_data_length, encoded_length);
}

bool message_encode_ack(uint8_t *packet, size_t packet_size, uint16_t message_id,
                        uint16_t fragment_index, uint16_t fragment_count, size_t *encoded_length)
{
    return encode_packet(packet, packet_size, MESSAGE_TYPE_ACK, message_id, fragment_index,
                         fragment_count, NULL, 0, encoded_length);
}

bool message_decode(const uint8_t *packet, size_t packet_length, message_packet_t *message)
{
    if (packet == NULL || message == NULL || packet_length < MESSAGE_HEADER_SIZE ||
        packet_length > MESSAGE_MAX_PACKET_SIZE ||
        packet[0] != MESSAGE_MAGIC_0 || packet[1] != MESSAGE_MAGIC_1 || packet[2] != MESSAGE_VERSION ||
        (packet[3] != MESSAGE_TYPE_RESULT && packet[3] != MESSAGE_TYPE_RAW_IMAGE &&
         packet[3] != MESSAGE_TYPE_ACK && packet[3] != MESSAGE_TYPE_RESULT_BATCH) ||
        packet[10] != packet_length - MESSAGE_HEADER_SIZE) {
        return false;
    }

    uint16_t fragment_index = read_u16(&packet[6]);
    uint16_t fragment_count = read_u16(&packet[8]);
    if (fragment_count == 0 || fragment_index >= fragment_count) {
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
        entries[i].image_id = ((uint32_t)entry[0] << 24) | ((uint32_t)entry[1] << 16) |
                              ((uint32_t)entry[2] << 8) | entry[3];
        entries[i].class_index = entry[4];
        entries[i].confidence_per_mille = read_u16(&entry[5]);
    }
    *entry_count = count;
    return true;
}

bool message_encode_uart_image_header(uint8_t header[MESSAGE_UART_IMAGE_HEADER_SIZE], uint16_t message_id,
                                      size_t image_size)
{
    if (header == NULL || image_size > UINT32_MAX) {
        return false;
    }

    header[0] = 0x4C;
    header[1] = 0x55;
    header[2] = MESSAGE_VERSION;
    header[3] = MESSAGE_TYPE_RAW_IMAGE;
    write_u16(&header[4], message_id);
    write_u16(&header[6], MESSAGE_RAW_IMAGE_WIDTH);
    write_u16(&header[8], MESSAGE_RAW_IMAGE_HEIGHT);
    header[10] = MESSAGE_PIXEL_FORMAT_RGB565;
    header[11] = 0;
    write_u32(&header[12], (uint32_t)image_size);
    return true;
}