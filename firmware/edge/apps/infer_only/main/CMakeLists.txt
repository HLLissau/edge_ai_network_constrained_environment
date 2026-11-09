idf_component_register(
    SRCS "${CMAKE_CURRENT_LIST_DIR}/edge_main.c"
    INCLUDE_DIRS "${CMAKE_CURRENT_LIST_DIR}"
    REQUIRES lora message config camera inference driver log esp_timer esp_driver_gpio esp_psram
)
