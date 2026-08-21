# LoRa Component
# Handles LoRa transmission for the edge device

idf_component_register(
    SRCS "lora_handler.c"
    INCLUDE_DIRS "include"
    REQUIRES config driver message
)
