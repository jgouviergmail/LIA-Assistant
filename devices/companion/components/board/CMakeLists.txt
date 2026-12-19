# One implementation per board, under boards/<name>/, selected by LIA_COMPANION_BOARD
# (set in the project's CMakeLists.txt). The fallback covers CMake's early script pass, where
# the project's cache is not loaded.
if(NOT LIA_COMPANION_BOARD)
    set(LIA_COMPANION_BOARD "waveshare_s3_amoled_1_8")
endif()
set(board_dir "boards/${LIA_COMPANION_BOARD}")

idf_component_register(
    SRCS
        "${board_dir}/audio.c"
        "${board_dir}/board.c"
        "${board_dir}/imu_qmi8658.c"
        "${board_dir}/io_expander.c"
        "${board_dir}/pmu_axp2101.c"
        "${board_dir}/rtc_pcf85063.c"
        "${board_dir}/touch.c"
        "src/i2c_reg.c"
    INCLUDE_DIRS "include"
    PRIV_INCLUDE_DIRS "${board_dir}" "priv_include"
    REQUIRES esp_lcd esp_driver_i2c espressif__esp_codec_dev
    PRIV_REQUIRES app_config esp_driver_spi esp_driver_gpio esp_driver_i2s
                  espressif__esp_lcd_co5300
)
