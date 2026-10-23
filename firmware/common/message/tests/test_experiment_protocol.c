#include "message_protocol.h"

#include <assert.h>
#include <stdio.h>
#include <string.h>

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

    message_image_metadata_t metadata = {
        .image_size = 1745,
        .image_format = MESSAGE_IMAGE_FORMAT_JPEG,
        .jpeg_quality = 10,
        .sender_elapsed_ms = 2534,
        .has_retry_metrics = true,
        .data_retries = 1,
        .data_ack_timeouts = 1,
        .ack_timeout_ms = 5000,
    };
    message_image_metadata_t round_trip;
    assert(message_encode_image_metadata(packet, sizeof(packet), 12, &metadata, &length));
    assert(length == MESSAGE_HEADER_SIZE + MESSAGE_IMAGE_METADATA_SIZE);
    assert(packet[MESSAGE_HEADER_SIZE + 11] == 1);
    assert(packet[MESSAGE_HEADER_SIZE + 13] == 1);
    assert(packet[MESSAGE_HEADER_SIZE + 16] == 0x13 && packet[MESSAGE_HEADER_SIZE + 17] == 0x88);
    assert(message_decode(packet, length, &decoded));
    assert(message_decode_image_metadata(&decoded, &round_trip));
    assert(round_trip.image_size == 1745 && round_trip.sender_elapsed_ms == 2534);
    assert(round_trip.has_retry_metrics && round_trip.data_retries == 1);
    assert(round_trip.data_ack_timeouts == 1 && round_trip.ack_timeout_ms == 5000);

    metadata.data_retries = 0;
    assert(!message_encode_image_metadata(packet, sizeof(packet), 12, &metadata, &length));
    packet[MESSAGE_HEADER_SIZE + 11] = 0;
    assert(!message_decode_image_metadata(&decoded, &round_trip));
    metadata.data_ack_timeouts = 0;
    assert(message_encode_image_metadata(packet, sizeof(packet), 12, &metadata, &length));
    assert(message_decode(packet, length, &decoded));
    assert(message_decode_image_metadata(&decoded, &round_trip));
    assert(round_trip.has_retry_metrics && round_trip.data_retries == 0);
    assert(round_trip.data_ack_timeouts == 0);
    metadata.ack_timeout_ms = 0;
    assert(!message_encode_image_metadata(packet, sizeof(packet), 12, &metadata, &length));

    metadata.has_retry_metrics = false;
    assert(message_encode_image_metadata(packet, sizeof(packet), 12, &metadata, &length));
    assert(length == MESSAGE_HEADER_SIZE + MESSAGE_IMAGE_METADATA_LEGACY_SIZE);
    assert(message_decode(packet, length, &decoded));
    assert(message_decode_image_metadata(&decoded, &round_trip));
    assert(!round_trip.has_retry_metrics && round_trip.ack_timeout_ms == 0);
    decoded.payload_length = MESSAGE_IMAGE_METADATA_LEGACY_SIZE + 1;
    assert(!message_decode_image_metadata(&decoded, &round_trip));

    char json[MESSAGE_MAX_METADATA_SIZE];
    size_t json_length = 0;
    metadata.has_retry_metrics = true;
    metadata.data_retries = 1;
    metadata.data_ack_timeouts = 1;
    metadata.ack_timeout_ms = 5000;
    assert(message_format_image_measurements(json, sizeof(json), 12, 2329, &metadata, &json_length));
    assert(strcmp(json,
        "{\"image_number\":12,\"image_size_bytes\":1745,\"transfer_duration_ms\":2329,"
        "\"image_type\":\"JPEG\",\"jpeg_quality\":10,\"compression_ratio\":57.508309,"
        "\"raw_size_bytes\":100352,\"sender_elapsed_ms\":2534,\"data_retries\":1,"
        "\"data_ack_timeouts\":1,\"ack_timeout_ms\":5000,\"expected_retry_delay_ms\":5000}") == 0);
    assert(json_length == strlen(json));
    assert(!message_format_image_measurements(json, 8, 12, 2329, &metadata, &json_length));
    assert(!message_format_image_measurements(NULL, sizeof(json), 12, 2329, &metadata, &json_length));
    assert(!message_format_image_measurements(json, sizeof(json), 12, 2329, NULL, &json_length));
    assert(!message_format_image_measurements(json, sizeof(json), 12, 2329, &metadata, NULL));

    metadata.image_format = MESSAGE_IMAGE_FORMAT_RAW;
    metadata.image_size = MESSAGE_RAW_IMAGE_SIZE;
    metadata.jpeg_quality = 0;
    metadata.has_retry_metrics = false;
    assert(message_format_image_measurements(json, sizeof(json), 2, 83239, &metadata, &json_length));
    assert(strstr(json, "\"image_type\":\"RAW\",\"jpeg_quality\":null,\"compression_ratio\":1.000000"));
    assert(strstr(json, "\"data_retries\"") == NULL);

    metadata.has_retry_metrics = true;
    metadata.data_retries = UINT16_MAX;
    metadata.data_ack_timeouts = UINT16_MAX;
    metadata.ack_timeout_ms = UINT32_MAX;
    metadata.sender_elapsed_ms = UINT32_MAX;
    assert(message_format_image_measurements(json, sizeof(json), UINT16_MAX, UINT32_MAX,
                                             &metadata, &json_length));
    assert(strstr(json, "\"expected_retry_delay_ms\":281470681677825"));
    assert(json_length < MESSAGE_MAX_METADATA_SIZE);

    uint8_t image_data[MESSAGE_MAX_PAYLOAD_SIZE] = {0};
    assert(message_encode_image_fragment(packet, sizeof(packet), 2, 70, 412,
                                          image_data, sizeof(image_data), &length));
    assert(message_decode(packet, length, &decoded));
    assert(message_image_fragment_is_valid(&decoded));
    // Reproduce the diagnostic header corruption without accepting it as image data.
    packet[8] = 0xA1;
    packet[9] = 0x9C;
    assert(message_decode(packet, length, &decoded));
    assert(!message_image_fragment_is_valid(&decoded));
    packet[8] = 0x01;
    packet[9] = 0x9C;
    assert(message_decode(packet, length, &decoded));
    assert(message_image_fragment_is_valid(&decoded));
    decoded.payload_length--;
    assert(!message_image_fragment_is_valid(&decoded));
    decoded.fragment_index = 411;
    assert(message_image_fragment_is_valid(&decoded));
    decoded.payload_length = 0;
    assert(!message_image_fragment_is_valid(&decoded));
    assert(!message_image_fragment_is_valid(NULL));
    puts("Experiment protocol tests passed");
    return 0;
}
