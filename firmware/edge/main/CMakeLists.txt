# Main Component CMakeLists.txt
# Edge Device Firmware - ESP-IDF

idf_component_register(
    SRCS "edge_main.c"
    INCLUDE_DIRS "."
    REQUIRES lora message config camera inference driver log esp_timer esp_driver_gpio esp_psram esp_console
)
