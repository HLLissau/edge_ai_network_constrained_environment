set(model_source "${CMAKE_CURRENT_BINARY_DIR}/models_generated.c")

# Component CMakeLists also run in script mode during early expansion, where commands cannot be added.
if(NOT CMAKE_BUILD_EARLY_EXPANSION)
    add_custom_command(
        OUTPUT "${model_source}"
        COMMAND ${PYTHON} "${CMAKE_CURRENT_LIST_DIR}/embed_model.py" "${USB_INFER_MODEL}" "${model_source}"
        DEPENDS "${USB_INFER_MODEL}" "${CMAKE_CURRENT_LIST_DIR}/embed_model.py"
        COMMENT "Embedding ${USB_INFER_MODEL}"
        VERBATIM
    )
endif()

idf_component_register(
    SRCS
        "inference.cpp"
        "image_preprocess.c"
        "output_postprocess.c"
        "${model_source}"
    INCLUDE_DIRS "include"
    REQUIRES usb_infer_protocol
    PRIV_REQUIRES espressif__esp-tflite-micro esp_timer heap
)
