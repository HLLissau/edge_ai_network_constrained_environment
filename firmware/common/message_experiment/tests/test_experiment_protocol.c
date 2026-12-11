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

    // Type 1 is kept byte-for-byte compatible with the original label result format.
    const uint8_t result_golden[] = {
        'L', 'R', 2, 1, 0x12, 0x34, 0, 0, 0, 1, 9,
        6, 'B', 'e', 'a', 'g', 'l', 'e', 0x03, 0x69,
    };
    assert(message_encode_result(packet, sizeof(packet), 0x1234, "Beagle", 873, &length));
    assert(length == sizeof(result_golden) && memcmp(packet, result_golden, length) == 0);

    message_result_batch_entry_t batch[MESSAGE_MAX_RESULT_BATCH_COUNT];
    for (uint8_t i = 0; i < MESSAGE_MAX_RESULT_BATCH_COUNT; ++i) {
        batch[i].image_id = 0x01020304u + i;
        batch[i].class_index = (uint8_t)(i % MESSAGE_IMAGEWOOF_CLASS_COUNT);
        batch[i].confidence_per_mille = (uint16_t)(1000 - i);
    }
    assert(message_encode_result_batch(packet, sizeof(packet), 0x1234, batch, 1, &length));
    assert(length == MESSAGE_HEADER_SIZE + 8);
    assert(packet[3] == MESSAGE_TYPE_RESULT_BATCH && packet[10] == 8 && packet[11] == 1);
    assert(packet[12] == 1 && packet[13] == 2 && packet[14] == 3 && packet[15] == 4);
    assert(packet[16] == 0 && packet[17] == 3 && packet[18] == 0xE8);
    assert(message_decode(packet, length, &decoded));
    message_result_batch_entry_t decoded_batch[MESSAGE_MAX_RESULT_BATCH_COUNT];
    uint8_t decoded_count = 0;
    assert(message_decode_result_batch(&decoded, decoded_batch, MESSAGE_MAX_RESULT_BATCH_COUNT, &decoded_count));
    assert(decoded_count == 1 && decoded_batch[0].image_id == 0x01020304u);
    assert(decoded_batch[0].class_index == 0 && decoded_batch[0].confidence_per_mille == 1000);
    assert(!message_decode_result_batch(&decoded, decoded_batch, 0, &decoded_count));

    assert(message_encode_result_batch(packet, sizeof(packet), 0x1234, batch,
                                       MESSAGE_MAX_RESULT_BATCH_COUNT, &length));
    assert(length == MESSAGE_HEADER_SIZE + 1 + MESSAGE_MAX_RESULT_BATCH_COUNT * 7);
    assert(length == 250 && packet[10] == 239 && packet[11] == MESSAGE_MAX_RESULT_BATCH_COUNT);
    assert(message_decode(packet, length, &decoded));
    assert(message_decode_result_batch(&decoded, decoded_batch, MESSAGE_MAX_RESULT_BATCH_COUNT, &decoded_count));
    assert(decoded_count == MESSAGE_MAX_RESULT_BATCH_COUNT);
    assert(decoded_batch[33].image_id == batch[33].image_id);
    assert(decoded_batch[33].class_index == batch[33].class_index);
    assert(decoded_batch[33].confidence_per_mille == batch[33].confidence_per_mille);
    uint8_t oversized_packet[MESSAGE_MAX_PACKET_SIZE + 1] = {0};
    memcpy(oversized_packet, packet, MESSAGE_MAX_PACKET_SIZE);
    oversized_packet[3] = MESSAGE_TYPE_IMAGE;
    oversized_packet[10] = MESSAGE_MAX_PAYLOAD_SIZE + 1;
    assert(!message_decode(oversized_packet, sizeof(oversized_packet), &decoded));
    assert(!message_encode_result_batch(packet, sizeof(packet), 1, batch, 0, &length));
    batch[0].class_index = MESSAGE_IMAGEWOOF_CLASS_COUNT;
    assert(!message_encode_result_batch(packet, sizeof(packet), 1, batch, 1, &length));
    batch[0].class_index = 0;
    batch[0].confidence_per_mille = 1001;
    assert(!message_encode_result_batch(packet, sizeof(packet), 1, batch, 1, &length));
    batch[0].confidence_per_mille = 1000;
    assert(message_encode_result_batch(packet, sizeof(packet), 1, batch, 1, &length));
    packet[MESSAGE_HEADER_SIZE] = 0;
    assert(!message_decode(packet, length, &decoded));
    assert(message_encode_result_batch(packet, sizeof(packet), 1, batch, 1, &length));
    packet[MESSAGE_HEADER_SIZE + 5] = MESSAGE_IMAGEWOOF_CLASS_COUNT;
    assert(!message_decode(packet, length, &decoded));
    assert(message_encode_result_batch(packet, sizeof(packet), 1, batch, 1, &length));
    packet[MESSAGE_HEADER_SIZE + 5] = 0x03;
    packet[MESSAGE_HEADER_SIZE + 6] = 0xE9;
    assert(!message_decode(packet, length, &decoded));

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
    message_receiver_measurements_t receiver = {.receive_duration_ms = 2329};
    metadata.has_retry_metrics = true;
    metadata.data_retries = 1;
    metadata.data_ack_timeouts = 1;
    metadata.ack_timeout_ms = 5000;
    assert(message_format_image_measurements(json, sizeof(json), 12, &receiver, &metadata, &json_length));
    assert(strcmp(json,
        "{\"image_number\":12,\"image_size_bytes\":1745,\"transfer_duration_ms\":2329,"
        "\"image_type\":\"JPEG\",\"jpeg_quality\":10,\"compression_ratio\":57.508309,"
        "\"raw_size_bytes\":100352,\"sender_elapsed_ms\":2534,\"data_retries\":1,"
        "\"data_ack_timeouts\":1,\"ack_timeout_ms\":5000,\"expected_retry_delay_ms\":5000}") == 0);
    assert(json_length == strlen(json));
    assert(!message_format_image_measurements(json, 8, 12, &receiver, &metadata, &json_length));
    assert(!message_format_image_measurements(NULL, sizeof(json), 12, &receiver, &metadata, &json_length));
    assert(!message_format_image_measurements(json, sizeof(json), 12, &receiver, NULL, &json_length));
    assert(!message_format_image_measurements(json, sizeof(json), 12, &receiver, &metadata, NULL));
    assert(!message_format_image_measurements(json, sizeof(json), 12, NULL, &metadata, &json_length));

    // Timing block round trip and JSON fields.
    metadata.has_timing_metrics = true;
    metadata.encode_us = 41234;
    metadata.initial_wait_ms = 812;
    metadata.airtime_ms = 1043;
    metadata.tx_busy_ms = 1060;
    metadata.duty_wait_ms = 10412;
    metadata.ack_wait_ms = 6120;
    assert(message_encode_image_metadata(packet, sizeof(packet), 12, &metadata, &length));
    assert(length == MESSAGE_HEADER_SIZE + MESSAGE_IMAGE_METADATA_TIMING_SIZE);
    assert(message_decode(packet, length, &decoded));
    assert(message_decode_image_metadata(&decoded, &round_trip));
    assert(round_trip.has_timing_metrics && round_trip.encode_us == 41234);
    assert(round_trip.initial_wait_ms == 812 && round_trip.airtime_ms == 1043);
    assert(round_trip.tx_busy_ms == 1060 && round_trip.duty_wait_ms == 10412);
    assert(round_trip.ack_wait_ms == 6120 && round_trip.data_retries == 1);
    receiver.has_timing = true;
    receiver.metadata_wait_ms = 2600;
    receiver.ack_duty_wait_ms = 120;
    receiver.ack_airtime_ms = 113;
    receiver.duplicate_fragments = 2;
    assert(message_format_image_measurements(json, sizeof(json), 12, &receiver, &metadata, &json_length));
    assert(strstr(json, "\"expected_retry_delay_ms\":5000,\"edge_encode_us\":41234,"
                        "\"edge_initial_wait_ms\":812,\"edge_airtime_ms\":1043,"
                        "\"edge_tx_busy_ms\":1060,\"edge_duty_wait_ms\":10412,"
                        "\"edge_ack_wait_ms\":6120,\"receiver_metadata_wait_ms\":2600,"
                        "\"receiver_ack_duty_wait_ms\":120,\"receiver_ack_airtime_ms\":113,"
                        "\"duplicate_fragments\":2}"));
    metadata.has_retry_metrics = false;
    assert(!message_encode_image_metadata(packet, sizeof(packet), 12, &metadata, &length));
    metadata.has_retry_metrics = true;
    metadata.has_timing_metrics = false;
    receiver.has_timing = false;

    assert(message_encode_forward_report(packet, sizeof(packet), 77, 123456, 100700, &length));
    assert(length == MESSAGE_HEADER_SIZE + MESSAGE_FORWARD_REPORT_SIZE);
    assert(message_decode(packet, length, &decoded));
    assert(decoded.type == MESSAGE_TYPE_FORWARD_REPORT && decoded.message_id == 77);
    assert(decoded.payload[0] == 0x00 && decoded.payload[1] == 0x01 &&
           decoded.payload[2] == 0xE2 && decoded.payload[3] == 0x40);
    packet[10] = MESSAGE_FORWARD_REPORT_SIZE - 1;
    assert(!message_decode(packet, length - 1, &decoded));

    metadata.image_format = MESSAGE_IMAGE_FORMAT_RAW;
    metadata.image_size = MESSAGE_RAW_IMAGE_SIZE;
    metadata.jpeg_quality = 0;
    metadata.has_retry_metrics = false;
    assert(message_format_image_measurements(json, sizeof(json), 2, &receiver, &metadata, &json_length));
    assert(strstr(json, "\"image_type\":\"RAW\",\"jpeg_quality\":null,\"compression_ratio\":1.000000"));
    assert(strstr(json, "\"data_retries\"") == NULL);

    metadata.has_retry_metrics = true;
    metadata.data_retries = UINT16_MAX;
    metadata.data_ack_timeouts = UINT16_MAX;
    metadata.ack_timeout_ms = UINT32_MAX;
    metadata.sender_elapsed_ms = UINT32_MAX;
    metadata.has_timing_metrics = true;
    metadata.encode_us = metadata.initial_wait_ms = metadata.airtime_ms = UINT32_MAX;
    metadata.tx_busy_ms = metadata.duty_wait_ms = metadata.ack_wait_ms = UINT32_MAX;
    receiver.receive_duration_ms = UINT32_MAX;
    receiver.has_timing = true;
    receiver.metadata_wait_ms = receiver.ack_duty_wait_ms = receiver.ack_airtime_ms = UINT32_MAX;
    receiver.duplicate_fragments = UINT16_MAX;
    assert(message_format_image_measurements(json, sizeof(json), UINT16_MAX, &receiver,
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
