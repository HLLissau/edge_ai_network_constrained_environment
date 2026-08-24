# Statistics Component
# Centralized statistics tracking for the receiver firmware

idf_component_register(
    SRCS "statistics.c"
    INCLUDE_DIRS "include"
    REQUIRES freertos config esp_timer
)
