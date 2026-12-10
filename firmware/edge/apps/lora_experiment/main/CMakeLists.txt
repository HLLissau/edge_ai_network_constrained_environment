idf_component_register(
    SRCS "${CMAKE_CURRENT_LIST_DIR}/edge_main.c"
    INCLUDE_DIRS "${CMAKE_CURRENT_LIST_DIR}"
    REQUIRES camera lora_experiment message_experiment lora_exp_config lora_exp_camera lora_exp_inference
        lora_exp_upload usb_infer_protocol
        driver log esp_timer esp_driver_gpio esp_psram freertos
)

if(NOT "${LORA_EXP_ONLY_QUALITY}" STREQUAL "")
    target_compile_definitions(${COMPONENT_LIB} PRIVATE LORA_EXP_ONLY_QUALITY=${LORA_EXP_ONLY_QUALITY})
endif()
