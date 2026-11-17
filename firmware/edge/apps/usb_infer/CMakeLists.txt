cmake_minimum_required(VERSION 3.22)

set(USB_INFER_MODEL "${CMAKE_CURRENT_LIST_DIR}/../../../../ImageWoofTraining/gen/imagewoof_model.tflite"
    CACHE FILEPATH "int8 .tflite model embedded into the firmware (use an absolute path)")
if(NOT EXISTS "${USB_INFER_MODEL}" OR IS_DIRECTORY "${USB_INFER_MODEL}")
    message(FATAL_ERROR
        "USB_INFER_MODEL does not point to an existing file: '${USB_INFER_MODEL}'. "
        "Train/export the model into ImageWoofTraining/gen or pass an absolute path, "
        "e.g. idf.py -DUSB_INFER_MODEL=C:/path/to/imagewoof_model.tflite build")
endif()

include($ENV{IDF_PATH}/tools/cmake/project.cmake)

project(edge_usb_infer)
