#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "message_protocol.h"

static void require_true(bool condition, const char* message) {
    if (!condition) {
        fprintf(stderr, "FAIL: %s\n", message);
        exit(1);
    }
}

static void test_single_packet_reassembles(void) {
    const char* payload = "{\"timestamp\":\"2026-09-01T00:00:00Z\",\"result\":{\"Name\":\"test\",\"accuracy\":0.92}}";
    message_protocol_fragment_t* fragments = NULL;
    size_t count = 0;

    require_true(message_protocol_split_lora(payload, 255, 1001, &fragments, &count),
                 "single packet split should succeed");
    require_true(count == 1, "single packet count should be 1");

    char* out = NULL;
    require_true(message_protocol_reassemble_lora(fragments, count, &out),
                 "single packet reassembly should succeed");
    require_true(strcmp(out, payload) == 0, "single packet should reassemble exactly");

    free(out);
    message_protocol_free_fragment_packets(fragments, count);
    free(fragments);
}

static void test_large_payload_reassembles_out_of_order(void) {
    const size_t payload_size = 700;
    char* payload = malloc(payload_size + 1);
    require_true(payload != NULL, "payload allocation");

    for (size_t i = 0; i < payload_size; ++i) {
        payload[i] = (char)('A' + (i % 26));
    }
    payload[payload_size] = '\0';

    message_protocol_fragment_t* fragments = NULL;
    size_t count = 0;
    require_true(message_protocol_split_lora(payload, 255, 2024, &fragments, &count),
                 "large payload should split");
    require_true(count > 1, "large payload should produce multiple fragments");

    for (size_t i = 0; i < count; ++i) {
        require_true(fragments[i].packet != NULL, "fragment packet should exist");
        require_true(fragments[i].message_id == 2024, "fragment message_id should match");
        require_true(fragments[i].index < fragments[i].total, "fragment index should be valid");
        require_true(fragments[i].total == count, "fragment total should match count");
    }

    for (size_t i = 0; i < count / 2; ++i) {
        message_protocol_fragment_t tmp = fragments[i];
        fragments[i] = fragments[count - 1 - i];
        fragments[count - 1 - i] = tmp;
    }

    char* out = NULL;
    require_true(message_protocol_reassemble_lora(fragments, count, &out),
                 "reassembly should work even when fragments are out of order");
    require_true(strcmp(out, payload) == 0, "large payload should reassemble exactly");

    free(out);
    message_protocol_free_fragment_packets(fragments, count);
    free(fragments);
    free(payload);
}

static void test_incomplete_fragment_set_is_rejected(void) {
    const size_t payload_size = 900;
    char* payload = malloc(payload_size + 1);
    require_true(payload != NULL, "payload allocation");

    for (size_t i = 0; i < payload_size; ++i) {
        payload[i] = (char)('a' + (i % 26));
    }
    payload[payload_size] = '\0';

    message_protocol_fragment_t* all = NULL;
    size_t count = 0;
    require_true(message_protocol_split_lora(payload, 255, 3030, &all, &count),
                 "large payload should split");
    require_true(count > 1, "fragment count should be > 1");

    message_protocol_fragment_t* partial = malloc(sizeof(*partial) * (count - 1));
    require_true(partial != NULL, "partial allocation");
    for (size_t i = 0; i < count - 1; ++i) {
        partial[i] = all[i];
    }

    char* out = NULL;
    require_true(!message_protocol_reassemble_lora(partial, count - 1, &out),
                 "incomplete fragment set should not reassemble");

    free(out);
    free(partial);
    message_protocol_free_fragment_packets(all, count);
    free(all);
    free(payload);
}

static void test_invalid_fragment_metadata_is_rejected(void) {
    const char* invalid_json =
        "{\"message_id\": 99, \"fragment_index\": 5, \"fragment_total\": 3, \"data\": \"abc\"}";

    message_protocol_fragment_t fragment = {0};
    require_true(!message_protocol_parse_fragment(invalid_json, &fragment),
                 "fragment with invalid total/index should be rejected");

    require_true(!message_protocol_is_fragment_packet("{\"message_id\": 1, \"data\": 42}"),
                 "packet missing required fields should not count as fragment");
}

int main(void) {
    test_single_packet_reassembles();
    test_large_payload_reassembles_out_of_order();
    test_incomplete_fragment_set_is_rejected();
    test_invalid_fragment_metadata_is_rejected();

    printf("All message protocol tests passed.\n");
    return 0;
}
