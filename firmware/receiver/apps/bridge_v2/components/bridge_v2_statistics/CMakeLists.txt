# Statistics Component
# Centralized statistics tracking for the receiver firmware

idf_component_register(
    SRCS "statistics.c"
    INCLUDE_DIRS "include"
    REQUIRES freertos bridge_v2_config esp_timer
)
