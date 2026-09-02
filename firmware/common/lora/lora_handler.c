#include "lora_handler.h"

#include <string.h>

bool lora_init(lora_handler_t *handler, const lora_rfm96w_config_t *config)
{
    if (handler == NULL || config == NULL) {
        return false;
    }

    memset(handler, 0, sizeof(*handler));
    if (!lora_rfm96w_init(&handler->radio, config)) {
        return false;
    }

    handler->initialized = true;
    return true;
}

void lora_deinit(lora_handler_t *handler)
{
    if (handler == NULL) {
        return;
    }

    lora_rfm96w_deinit(&handler->radio);
    handler->initialized = false;
}

bool lora_ready(const lora_handler_t *handler)
{
    return handler != NULL && handler->initialized;
}

bool lora_available(lora_handler_t *handler)
{
    return lora_ready(handler) && lora_rfm96w_packet_available(&handler->radio);
}

int lora_transmit(lora_handler_t *handler, const char *message)
{
    if (!lora_ready(handler) || message == NULL) {
        if (handler != NULL) {
            handler->send_errors++;
        }
        return 0;
    }

    size_t length = strlen(message);
    if (!lora_rfm96w_transmit(&handler->radio, message, length)) {
        handler->send_errors++;
        return 0;
    }

    handler->messages_sent++;
    return (int)length;
}

int lora_receive(lora_handler_t *handler, char *buffer, size_t buffer_size)
{
    if (!lora_ready(handler) || buffer == NULL || buffer_size == 0) {
        if (handler != NULL) {
            handler->receive_errors++;
        }
        return 0;
    }

    size_t received_length = buffer_size;
    if (!lora_rfm96w_packet_available(&handler->radio) ||
        !lora_rfm96w_receive(&handler->radio, buffer, &received_length)) {
        return 0;
    }

    buffer[received_length] = '\0';
    handler->messages_received++;
    return (int)received_length;
}