# LoRa Component
# Handles LoRa communication via RFM96W

idf_component_register(
    SRCS "lora_handler.c"
    INCLUDE_DIRS "include"
    REQUIRES driver message config
)
