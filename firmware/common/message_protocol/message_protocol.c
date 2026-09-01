#include "message_protocol.h"

#include <stdlib.h>
#include <string.h>

#include "cJSON.h"

static char* _message_protocol_build_fragment_packet(uint32_t message_id,
                                                   uint32_t index,
                                                   uint32_t total,
                                                   const char* data) {
    if (!data) {
        return NULL;
    }

    cJSON* root = cJSON_CreateObject();
    if (!root) {
        return NULL;
    }

    cJSON_AddNumberToObject(root, "message_id", (double)message_id);
    cJSON_AddNumberToObject(root, "fragment_index", (double)index);
    cJSON_AddNumberToObject(root, "fragment_total", (double)total);
    cJSON_AddStringToObject(root, "data", data);

    char* packet = cJSON_PrintUnformatted(root);
    cJSON_Delete(root);
    return packet;
}

static int _message_protocol_compare_fragment_indices(const void* lhs,
                                                    const void* rhs) {
    const message_protocol_fragment_t* left = *(const message_protocol_fragment_t* const*)lhs;
    const message_protocol_fragment_t* right = *(const message_protocol_fragment_t* const*)rhs;
    if (left->index < right->index) {
        return -1;
    }
    if (left->index > right->index) {
        return 1;
    }
    return 0;
}

size_t message_protocol_data_capacity(size_t max_payload_size) {
    return max_payload_size > 128 ? (max_payload_size - 128) : 16;
}

bool message_protocol_fits_lora(const char* json, size_t max_payload_size) {
    return json != NULL && strlen(json) <= max_payload_size;
}

bool message_protocol_split_lora(const char* message,
                                size_t max_payload_size,
                                uint32_t message_id,
                                message_protocol_fragment_t** fragments,
                                size_t* fragment_count) {
    if (!message || !fragments || !fragment_count || max_payload_size == 0) {
        return false;
    }

    *fragments = NULL;
    *fragment_count = 0;

    size_t message_len = strlen(message);
    if (message_len == 0) {
        return false;
    }

    if (message_len <= max_payload_size) {
        message_protocol_fragment_t* single = calloc(1, sizeof(*single));
        if (!single) {
            return false;
        }

        char* packet = _message_protocol_build_fragment_packet(message_id, 0, 1, message);
        if (!packet) {
            free(single);
            return false;
        }

        single->message_id = message_id;
        single->index = 0;
        single->total = 1;
        single->packet = packet;
        *fragments = single;
        *fragment_count = 1;
        return true;
    }

    size_t data_capacity = message_protocol_data_capacity(max_payload_size);
    size_t total_fragments = (message_len + data_capacity - 1) / data_capacity;
    message_protocol_fragment_t* packet_list = calloc(total_fragments, sizeof(*packet_list));
    if (!packet_list) {
        return false;
    }

    for (size_t i = 0; i < total_fragments; ++i) {
        size_t offset = i * data_capacity;
        size_t remaining = message_len - offset;
        size_t chunk_len = remaining < data_capacity ? remaining : data_capacity;

        while (chunk_len > 0) {
            char* chunk = malloc(chunk_len + 1);
            if (!chunk) {
                message_protocol_free_fragment_packets(packet_list, i);
                free(packet_list);
                return false;
            }

            memcpy(chunk, message + offset, chunk_len);
            chunk[chunk_len] = '\0';

            char* packet = _message_protocol_build_fragment_packet(
                message_id, (uint32_t)i, (uint32_t)total_fragments, chunk);
            free(chunk);

            if (packet && strlen(packet) <= max_payload_size) {
                packet_list[i].message_id = message_id;
                packet_list[i].index = (uint32_t)i;
                packet_list[i].total = (uint32_t)total_fragments;
                packet_list[i].packet = packet;
                break;
            }

            if (packet) {
                free(packet);
            }

            if (chunk_len == 1) {
                message_protocol_free_fragment_packets(packet_list, i);
                free(packet_list);
                return false;
            }

            chunk_len--;
        }

        if (chunk_len == 0) {
            message_protocol_free_fragment_packets(packet_list, i + 1);
            free(packet_list);
            return false;
        }
    }

    *fragments = packet_list;
    *fragment_count = total_fragments;
    return true;
}

bool message_protocol_is_fragment_packet(const char* json) {
    if (!json) {
        return false;
    }

    cJSON* root = cJSON_Parse(json);
    if (!root) {
        return false;
    }

    bool is_fragment = cJSON_HasObjectItem(root, "message_id") &&
                       cJSON_HasObjectItem(root, "fragment_index") &&
                       cJSON_HasObjectItem(root, "fragment_total") &&
                       cJSON_HasObjectItem(root, "data");

    cJSON_Delete(root);
    return is_fragment;
}

bool message_protocol_parse_fragment(const char* json,
                                    message_protocol_fragment_t* fragment) {
    if (!json || !fragment) {
        return false;
    }

    memset(fragment, 0, sizeof(*fragment));

    cJSON* root = cJSON_Parse(json);
    if (!root) {
        return false;
    }

    cJSON* message_id = cJSON_GetObjectItemCaseSensitive(root, "message_id");
    cJSON* index = cJSON_GetObjectItemCaseSensitive(root, "fragment_index");
    cJSON* total = cJSON_GetObjectItemCaseSensitive(root, "fragment_total");
    cJSON* data = cJSON_GetObjectItemCaseSensitive(root, "data");

    if (!message_id || !cJSON_IsNumber(message_id) ||
        !index || !cJSON_IsNumber(index) ||
        !total || !cJSON_IsNumber(total) ||
        !data || !cJSON_IsString(data)) {
        cJSON_Delete(root);
        return false;
    }

    uint32_t parsed_message_id = (uint32_t)message_id->valueint;
    uint32_t parsed_index = (uint32_t)index->valueint;
    uint32_t parsed_total = (uint32_t)total->valueint;

    if (parsed_total == 0 || parsed_index >= parsed_total) {
        cJSON_Delete(root);
        return false;
    }

    fragment->message_id = parsed_message_id;
    fragment->index = parsed_index;
    fragment->total = parsed_total;
    fragment->packet = malloc(strlen(json) + 1);
    if (!fragment->packet) {
        cJSON_Delete(root);
        return false;
    }

    memcpy(fragment->packet, json, strlen(json) + 1);
    cJSON_Delete(root);
    return true;
}

bool message_protocol_reassemble_lora(const message_protocol_fragment_t* fragments,
                                     size_t fragment_count,
                                     char** out_message) {
    if (!fragments || !out_message || fragment_count == 0) {
        return false;
    }

    *out_message = NULL;

    uint32_t expected_total = 0;
    uint32_t expected_message_id = 0;
    bool have_expected_total = false;
    bool have_message_id = false;

    for (size_t i = 0; i < fragment_count; ++i) {
        const message_protocol_fragment_t* fragment = &fragments[i];
        if (!fragment->packet || fragment->index >= fragment->total || fragment->total == 0) {
            return false;
        }

        cJSON* root = cJSON_Parse(fragment->packet);
        if (!root) {
            return false;
        }

        cJSON* message_id = cJSON_GetObjectItemCaseSensitive(root, "message_id");
        cJSON* index = cJSON_GetObjectItemCaseSensitive(root, "fragment_index");
        cJSON* total = cJSON_GetObjectItemCaseSensitive(root, "fragment_total");
        cJSON* data = cJSON_GetObjectItemCaseSensitive(root, "data");
        if (!message_id || !cJSON_IsNumber(message_id) ||
            !index || !cJSON_IsNumber(index) ||
            !total || !cJSON_IsNumber(total) ||
            !data || !cJSON_IsString(data)) {
            cJSON_Delete(root);
            return false;
        }

        if (!have_message_id) {
            expected_message_id = (uint32_t)message_id->valueint;
            have_message_id = true;
        } else if (expected_message_id != (uint32_t)message_id->valueint) {
            cJSON_Delete(root);
            return false;
        }

        if (!have_expected_total) {
            expected_total = (uint32_t)total->valueint;
            have_expected_total = true;
        } else if (expected_total != (uint32_t)total->valueint) {
            cJSON_Delete(root);
            return false;
        }

        if ((uint32_t)index->valueint != fragment->index ||
            (uint32_t)total->valueint != fragment->total) {
            cJSON_Delete(root);
            return false;
        }

        cJSON_Delete(root);
    }

    if (!have_expected_total || expected_total != fragment_count) {
        return false;
    }

    const message_protocol_fragment_t** ordered = calloc(fragment_count, sizeof(*ordered));
    if (!ordered) {
        return false;
    }

    for (size_t i = 0; i < fragment_count; ++i) {
        ordered[i] = &fragments[i];
    }
    qsort(ordered, fragment_count, sizeof(*ordered), _message_protocol_compare_fragment_indices);

    size_t total_length = 0;
    for (size_t i = 0; i < fragment_count; ++i) {
        const message_protocol_fragment_t* fragment = ordered[i];
        cJSON* root = cJSON_Parse(fragment->packet);
        if (!root) {
            free(ordered);
            return false;
        }

        cJSON* data = cJSON_GetObjectItemCaseSensitive(root, "data");
        if (!data || !cJSON_IsString(data)) {
            cJSON_Delete(root);
            free(ordered);
            return false;
        }

        total_length += strlen(data->valuestring);
        cJSON_Delete(root);
    }

    char* reassembled = malloc(total_length + 1);
    if (!reassembled) {
        free(ordered);
        return false;
    }
    reassembled[0] = '\0';

    for (size_t i = 0; i < fragment_count; ++i) {
        const message_protocol_fragment_t* fragment = ordered[i];
        cJSON* root = cJSON_Parse(fragment->packet);
        if (!root) {
            free(reassembled);
            free(ordered);
            return false;
        }

        cJSON* data = cJSON_GetObjectItemCaseSensitive(root, "data");
        if (!data || !cJSON_IsString(data)) {
            cJSON_Delete(root);
            free(reassembled);
            free(ordered);
            return false;
        }

        strcat(reassembled, data->valuestring);
        cJSON_Delete(root);
    }

    free(ordered);
    *out_message = reassembled;
    return true;
}

void message_protocol_free_fragment_packets(message_protocol_fragment_t* fragments,
                                           size_t fragment_count) {
    if (!fragments) {
        return;
    }

    for (size_t i = 0; i < fragment_count; ++i) {
        if (fragments[i].packet) {
            free(fragments[i].packet);
            fragments[i].packet = NULL;
        }
    }
}
