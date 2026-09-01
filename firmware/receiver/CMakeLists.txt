cmake_minimum_required(VERSION 3.22)

set(EXTRA_COMPONENT_DIRS
    ${CMAKE_CURRENT_LIST_DIR}/../common
    ${CMAKE_CURRENT_LIST_DIR}/../common/lora_config
    ${CMAKE_CURRENT_LIST_DIR}/../common/RadioLib
)

add_compile_definitions(RADIOLIB_RELAX_RTOS_TICK=1)

include($ENV{IDF_PATH}/tools/cmake/project.cmake)

project(receiver_firmware)