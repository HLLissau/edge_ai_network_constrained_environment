idf_component_register(
    SRCS
        "inference.cpp"
        "image_preprocess.cpp"
        "models.c"
        "face_id_inference.cpp"
        "inference_wrapper.cpp"
    INCLUDE_DIRS "include"
    PRIV_REQUIRES camera espressif__esp-tflite-micro nvs_flash esp_driver_usb_serial_jtag esp_timer
)