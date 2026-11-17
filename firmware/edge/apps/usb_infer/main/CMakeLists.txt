idf_component_register(
    SRCS "edge_main.c"
    REQUIRES usb_infer_protocol usb_infer_model
    PRIV_REQUIRES freertos log esp_psram heap
)
