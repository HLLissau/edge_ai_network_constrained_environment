cmake_minimum_required(VERSION 3.22)

set(EXTRA_COMPONENT_DIRS
    ${CMAKE_CURRENT_LIST_DIR}/../common
    ${CMAKE_CURRENT_LIST_DIR}/../common/lora_config
)

include($ENV{IDF_PATH}/tools/cmake/project.cmake)

project(receiver_firmware)