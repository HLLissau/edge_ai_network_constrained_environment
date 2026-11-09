idf_component_register(
    SRCS "${CMAKE_CURRENT_LIST_DIR}/receiver_main.c"
    INCLUDE_DIRS "${CMAKE_CURRENT_LIST_DIR}"
    REQUIRES usb_cdc lora message config driver log esp_timer esp_driver_gpio statistics
)
