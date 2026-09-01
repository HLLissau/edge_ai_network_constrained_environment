# LoRa Component - RadioLib TX

idf_component_register(
    SRCS "lora_handler.cpp"
    INCLUDE_DIRS "include"
    REQUIRES RadioLib config
    PRIV_REQUIRES esp_driver_spi esp_driver_gpio
)
