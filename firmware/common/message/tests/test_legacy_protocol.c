#include "message_protocol.h"

#include <assert.h>
#include <stdio.h>
#include <string.h>

int main(void)
{
    uint8_t packet[MESSAGE_MAX_PACKET_SIZE];
    size_t packet_length = 0;
    message_packet_t message;

    assert(message_encode_result(packet, sizeof(packet), 7, "Beagle", 873, &packet_length));
    assert(packet[2] == 1 && packet[3] == MESSAGE_TYPE_RESULT);
    assert(message_decode(packet, packet_length, &message));
    assert(message.type == MESSAGE_TYPE_RESULT);

    message_result_batch_entry_t entries[MESSAGE_MAX_RESULT_BATCH_COUNT];
    for (uint8_t i = 0; i < MESSAGE_MAX_RESULT_BATCH_COUNT; ++i) {
        entries[i].image_id = 0x01020304u + i;
        entries[i].class_index = (uint8_t)(i % MESSAGE_IMAGEWOOF_CLASS_COUNT);
        entries[i].confidence_per_mille = 1000;
    }
    assert(message_encode_result_batch(packet, sizeof(packet), 8, entries,
                                       MESSAGE_MAX_RESULT_BATCH_COUNT, &packet_length));
    assert(packet_length == 250);
    assert(message_decode(packet, packet_length, &message));
    message_result_batch_entry_t decoded[MESSAGE_MAX_RESULT_BATCH_COUNT];
    uint8_t count = 0;
    assert(message_decode_result_batch(&message, decoded, MESSAGE_MAX_RESULT_BATCH_COUNT, &count));
    assert(count == MESSAGE_MAX_RESULT_BATCH_COUNT);
    assert(decoded[33].image_id == entries[33].image_id);
    assert(decoded[33].class_index == entries[33].class_index);
    assert(decoded[33].confidence_per_mille == 1000);

    packet[MESSAGE_HEADER_SIZE + 5] = MESSAGE_IMAGEWOOF_CLASS_COUNT;
    assert(!message_decode(packet, packet_length, &message));
    puts("Legacy message protocol tests passed");
    return 0;
}
