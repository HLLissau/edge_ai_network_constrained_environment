idf_component_register(
    SRCS "experiment_frame.cpp" "image_resize.c"
    INCLUDE_DIRS "include"
    REQUIRES camera
    PRIV_REQUIRES espressif__esp32-camera heap
)