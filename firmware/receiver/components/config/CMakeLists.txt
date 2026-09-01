# Config Component - Header only
# ESP-IDF will automatically discover this component

idf_component_register(
    INCLUDE_DIRS "include"
    REQUIRES esp_driver_gpio esp_driver_uart esp_driver_spi lora_config
)
