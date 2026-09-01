# Message Component
# Handles message serialization, validation, and parsing

idf_component_register(
    SRCS "message.c"
    INCLUDE_DIRS "include"
    REQUIRES config cjson message_protocol
)
