# LoRa Component
# Handles LoRa communication via RFM96W using direct SPI

idf_component_register(
    SRCS "lora_handler.c"
    INCLUDE_DIRS "include"
    REQUIRES driver message config esp_timer
    PRIV_REQUIRES esp_driver_uart esp_driver_spi esp_driver_gpio
)
