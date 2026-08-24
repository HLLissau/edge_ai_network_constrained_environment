# LoRa Component
# Handles LoRa communication via RFM96W using direct SPI

idf_component_register(
    SRCS "lora_handler.c"
    INCLUDE_DIRS "include"
    REQUIRES driver message config esp_timer
)
