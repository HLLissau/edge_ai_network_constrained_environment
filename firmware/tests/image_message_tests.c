#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "message.h"

static void require_true(int condition, const char* message) {
    if (!condition) {
        fprintf(stderr, "FAIL: %s\n", message);
        exit(1);
    }
}

int main(void) {
    uint8_t data[8] = {0x00, 0x01, 0x10, 0x20, 0x7f, 0x80, 0xff, 0xaa};
    image_message_t msg = {
        .timestamp = "2026-09-01T00:00:00Z",
        .width = 2,
        .height = 4,
        .encoding = "hex",
        .data = data,
        .data_len = sizeof(data)
    };

    char* json = message_generate_image(&msg);
    require_true(json != NULL, "image message generation should succeed");
    require_true(message_validate_image(json), "image message validation should succeed");

    free(json);
    printf("Image message tests passed.\n");
    return 0;
}
