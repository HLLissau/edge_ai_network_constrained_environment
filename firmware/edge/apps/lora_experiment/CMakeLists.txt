cmake_minimum_required(VERSION 3.22)

set(EXTRA_COMPONENT_DIRS
    "${CMAKE_CURRENT_LIST_DIR}/../../components/camera"
    "${CMAKE_CURRENT_LIST_DIR}/../../../common/lora_experiment"
    "${CMAKE_CURRENT_LIST_DIR}/../../../common/message_experiment"
    "${CMAKE_CURRENT_LIST_DIR}/../../../common/lora_profile"
    "${CMAKE_CURRENT_LIST_DIR}/../usb_infer/components/usb_infer_protocol"
)

set(LORA_EXP_ONLY_QUALITY "" CACHE STRING
    "Send only one sweep variant: 0 = RAW, 1-100 = JPEG quality; empty = full sweep")
if(NOT "${LORA_EXP_ONLY_QUALITY}" STREQUAL "" AND
   (NOT LORA_EXP_ONLY_QUALITY MATCHES "^[0-9]+$" OR LORA_EXP_ONLY_QUALITY GREATER 100))
    message(FATAL_ERROR "LORA_EXP_ONLY_QUALITY must be empty, 0 (RAW) or a JPEG quality 1-100")
endif()

include($ENV{IDF_PATH}/tools/cmake/project.cmake)

project(edge_lora_experiment)
