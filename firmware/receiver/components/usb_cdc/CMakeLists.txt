# USB CDC Handler Component
# Provides two CDC-ACM virtual COM ports over the native ESP32S3 USB peripheral:
# interface 0 for console output, interface 1 for binary protocol data.

idf_component_register(
    SRCS "usb_cdc_handler.c"
    INCLUDE_DIRS "include"
    REQUIRES log
)
