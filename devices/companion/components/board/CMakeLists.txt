# The board, whichever it is: one binary recognises it at start (include/board/board_models.h).
# src/ is portable (which board, its facts, what a touch report says, what the power manager's
# registers mean, how a bus a chip still holds is freed, whether the changes of the tearing line
# are a panel's, which pads a board leaves unused) and runs in the host tests; port/ is the ESP-IDF side; boards/ holds each
# board's profile (pins, panel start, audio wiring).
idf_component_register(
    SRCS
        "src/axp2101.c"
        "src/board_models.c"
        "src/board_pads.c"
        "src/i2c_bus_clear.c"
        "src/mic_level.c"
        "src/record_format.c"
        "src/sync_watch.c"
        "src/touch_report.c"
        "port/audio.c"
        "port/board.c"
        "port/i2c_reg.c"
        "port/imu_qmi8658.c"
        "port/io_expander.c"
        "port/panel_sync.c"
        "port/pmu_axp2101.c"
        "port/rtc_pcf85063.c"
        "port/touch.c"
        "boards/waveshare_amoled_1_8.c"
        "boards/waveshare_amoled_1_75c.c"
    INCLUDE_DIRS "include"
    PRIV_INCLUDE_DIRS "priv_include"
    REQUIRES esp_lcd esp_driver_i2c espressif__esp_codec_dev
    PRIV_REQUIRES app_config esp_driver_spi esp_driver_gpio esp_driver_i2s
                  espressif__esp_lcd_co5300
)
