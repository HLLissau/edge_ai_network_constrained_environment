idf_component_register(
    SRCS "lora_rfm96w.c" "lora_handler.c"
    INCLUDE_DIRS "include"
    REQUIRES driver esp_driver_spi esp_driver_gpio esp_timer freertos lora_profile
)