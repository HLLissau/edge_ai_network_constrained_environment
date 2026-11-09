idf_component_register(
    SRCS "camera.cpp" "image_resize.c"
    INCLUDE_DIRS "include"
    PRIV_REQUIRES espressif__esp32-camera esp_driver_ledc heap
)