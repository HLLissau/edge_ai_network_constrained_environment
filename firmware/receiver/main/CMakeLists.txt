# Main Component CMakeLists.txt
# Receiver Firmware - ESP-IDF

idf_component_register(
    SRCS "receiver_main.c"
    INCLUDE_DIRS "."
    REQUIRES usb_cdc lora message config driver log esp_timer esp_driver_gpio statistics
)
