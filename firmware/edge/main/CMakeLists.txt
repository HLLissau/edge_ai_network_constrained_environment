if(NOT DEFINED FIRMWARE_APP OR FIRMWARE_APP STREQUAL "")
    set(FIRMWARE_APP "infer_only")
endif()

set(app_component "${CMAKE_CURRENT_LIST_DIR}/../apps/${FIRMWARE_APP}/main/CMakeLists.txt")
if(NOT EXISTS "${app_component}")
    message(FATAL_ERROR "Unknown edge app '${FIRMWARE_APP}': ${app_component} does not exist")
endif()

include("${app_component}")
