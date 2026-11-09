idf_component_register(
    SRCS "${CMAKE_CURRENT_LIST_DIR}/receiver_main.c"
    INCLUDE_DIRS "${CMAKE_CURRENT_LIST_DIR}"
    REQUIRES bridge_v2_usb_cdc lora_experiment message_experiment bridge_v2_config
        driver log esp_timer esp_driver_gpio bridge_v2_statistics
)
