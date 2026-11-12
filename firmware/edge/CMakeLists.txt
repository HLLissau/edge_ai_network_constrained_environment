cmake_minimum_required(VERSION 3.22)

set(FIRMWARE_APP "infer_only" CACHE STRING "Edge firmware app to build")

set(EXTRA_COMPONENT_DIRS
	"${CMAKE_CURRENT_LIST_DIR}/../common/lora"
	"${CMAKE_CURRENT_LIST_DIR}/../common/message"
	"${CMAKE_CURRENT_LIST_DIR}/../common/lora_profile"
)

include($ENV{IDF_PATH}/tools/cmake/project.cmake)

project(edge_firmware)
