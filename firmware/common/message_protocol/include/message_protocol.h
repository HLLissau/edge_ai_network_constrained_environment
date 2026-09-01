#pragma once

#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    uint32_t message_id;
    uint32_t index;
    uint32_t total;
    char* packet;
} message_protocol_fragment_t;

size_t message_protocol_data_capacity(size_t max_payload_size);

bool message_protocol_fits_lora(const char* json, size_t max_payload_size);

bool message_protocol_split_lora(const char* message,
                                size_t max_payload_size,
                                uint32_t message_id,
                                message_protocol_fragment_t** fragments,
                                size_t* fragment_count);

bool message_protocol_is_fragment_packet(const char* json);

bool message_protocol_parse_fragment(const char* json,
                                    message_protocol_fragment_t* fragment);

bool message_protocol_reassemble_lora(const message_protocol_fragment_t* fragments,
                                     size_t fragment_count,
                                     char** out_message);

void message_protocol_free_fragment_packets(message_protocol_fragment_t* fragments,
                                           size_t fragment_count);

#ifdef __cplusplus
}
#endif
