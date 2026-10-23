#include "message_protocol.h"

#include <assert.h>
#include <stdio.h>

int main(void)
{
    uint8_t packet[MESSAGE_MAX_PACKET_SIZE];
    size_t length = 0;
    message_packet_t decoded;
    assert(MESSAGE_CONTROL_ACK_FRAGMENT_COUNT >
           (MESSAGE_MAX_IMAGE_SIZE + MESSAGE_MAX_PAYLOAD_SIZE - 1) / MESSAGE_MAX_PAYLOAD_SIZE);
    assert(message_encode_start(packet, sizeof(packet), 0x1234, &length));
    assert(length == MESSAGE_HEADER_SIZE);
    assert(packet[0] == 'L' && packet[1] == 'R' && packet[2] == 2 && packet[3] == MESSAGE_TYPE_START);
    assert(packet[4] == 0x12 && packet[5] == 0x34);
    assert(message_decode(packet, length, &decoded));
    assert(decoded.type == MESSAGE_TYPE_START && decoded.message_id == 0x1234);
    assert(decoded.fragment_index == 0 && decoded.fragment_count == 1 && decoded.payload_length == 0);
    assert(!message_decode(packet, length - 1, &decoded));
    packet[10] = 1;
    assert(!message_decode(packet, length + 1, &decoded));

    for (int status = MESSAGE_EXPERIMENT_ACCEPTED; status <= MESSAGE_EXPERIMENT_UNREACHABLE; ++status) {
        assert(message_encode_experiment_status(packet, sizeof(packet), 42,
                                                (message_experiment_status_t)status, &length));
        assert(length == MESSAGE_HEADER_SIZE + 1);
        assert(message_decode(packet, length, &decoded));
        assert(decoded.type == MESSAGE_TYPE_EXPERIMENT_STATUS && decoded.message_id == 42);
        assert(decoded.payload[0] == status);
        assert(message_encode_ack(packet, sizeof(packet), 42, (uint16_t)status,
                                  MESSAGE_CONTROL_ACK_FRAGMENT_COUNT, &length));
        assert(message_decode(packet, length, &decoded));
        assert(decoded.type == MESSAGE_TYPE_ACK && decoded.fragment_index == status);
        assert(decoded.fragment_count == MESSAGE_CONTROL_ACK_FRAGMENT_COUNT);
    }
    assert(!message_encode_experiment_status(packet, sizeof(packet), 42, 0, &length));
    assert(!message_encode_experiment_status(packet, sizeof(packet), 42, 6, &length));
    assert(!message_encode_start(packet, MESSAGE_HEADER_SIZE - 1, 42, &length));
    assert(message_encode_experiment_status(packet, sizeof(packet), 42, MESSAGE_EXPERIMENT_COMPLETE, &length));
    packet[MESSAGE_HEADER_SIZE] = 255;
    assert(!message_decode(packet, length, &decoded));
    puts("Experiment protocol tests passed");
    return 0;
}
