idf_component_register(
    SRCS
        "inference.cpp"
        "image_preprocess.c"
        "models.c"
        "inference_wrapper.cpp"
    INCLUDE_DIRS "include"
    PRIV_REQUIRES lora_exp_camera espressif__esp-tflite-micro nvs_flash esp_driver_usb_serial_jtag esp_timer heap
)