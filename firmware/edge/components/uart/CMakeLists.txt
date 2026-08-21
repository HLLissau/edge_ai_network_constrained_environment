# UART Component
# Handles UART communication for the edge device

idf_component_register(
    SRCS "uart_handler.c"
    INCLUDE_DIRS "include"
    REQUIRES driver config esp_driver_uart
)
