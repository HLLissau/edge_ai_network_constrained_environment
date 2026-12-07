cmake_minimum_required(VERSION 3.22)

set(EXTRA_COMPONENT_DIRS
    "${CMAKE_CURRENT_LIST_DIR}/../../components/camera"
    "${CMAKE_CURRENT_LIST_DIR}/../../../common/lora_experiment"
    "${CMAKE_CURRENT_LIST_DIR}/../../../common/message_experiment"
    "${CMAKE_CURRENT_LIST_DIR}/../../../common/lora_profile"
    "${CMAKE_CURRENT_LIST_DIR}/../usb_infer/components/usb_infer_protocol"
)

include($ENV{IDF_PATH}/tools/cmake/project.cmake)

project(edge_lora_experiment)
