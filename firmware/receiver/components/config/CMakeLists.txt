# Config Component - Header only
# ESP-IDF will automatically discover this component

idf_component_register(
    INCLUDE_DIRS "include"
    REQUIRES driver esp_driver_gpio lora_profile
)
