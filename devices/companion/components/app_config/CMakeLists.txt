# Header-only component: exposes config/ to every component (constants.h, user_settings.h, the
# person's user_config.h and its template).
idf_component_register(INCLUDE_DIRS "../../config")

# The person's settings may appear, or go, after a first build. A source compiled without them
# does not depend on them, so their arrival alone would rebuild nothing: the folder is watched
# (CMake runs again when a file appears in it), and whether the file is there is a definition
# of every component that reads config/, so that they are all compiled again when it changes.
set(config_dir "${CMAKE_CURRENT_LIST_DIR}/../../config")
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${config_dir}")
if(EXISTS "${config_dir}/user_config.h")
    target_compile_definitions(${COMPONENT_LIB} INTERFACE USER_CONFIG_FILE_PRESENT=1)
else()
    target_compile_definitions(${COMPONENT_LIB} INTERFACE USER_CONFIG_FILE_PRESENT=0)
    message(STATUS "LIA companion: config/user_config.h not found; the template's settings are "
                   "used (no Wi-Fi). Copy config/user_config.example.h to config/user_config.h "
                   "and fill it in.")
endif()
