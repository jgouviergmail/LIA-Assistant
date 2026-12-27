/*
 * The person's settings, as the firmware reads them: config/user_config.h when it exists
 * (ignored by git), then config/user_config.example.h for anything it leaves out. The values
 * that can be checked when the firmware is built are checked here.
 */
#pragma once

#if __has_include("user_config.h")
#include "user_config.h"
/** The person wrote their own settings. */
#define USER_SETTINGS_WRITTEN 1
#else
#define USER_SETTINGS_WRITTEN 0
#endif
#include "user_config.example.h"

/* The build says whether the file is there (components/app_config), so that its arrival
 * compiles again what reads it; it must say what the compiler sees. */
#if defined(USER_CONFIG_FILE_PRESENT) && USER_CONFIG_FILE_PRESENT != USER_SETTINGS_WRITTEN
#error "config/user_config.h appeared or went since CMake last ran: run the build again"
#endif

_Static_assert(COMPANION_VOLUME_PERCENT >= 0 && COMPANION_VOLUME_PERCENT <= 100,
               "COMPANION_VOLUME_PERCENT: from 0 to 100");
_Static_assert(COMPANION_MIC_GAIN_PERCENT >= 0 && COMPANION_MIC_GAIN_PERCENT <= 100,
               "COMPANION_MIC_GAIN_PERCENT: from 0 to 100");
_Static_assert(COMPANION_BATTERY_MAH >= 0 && COMPANION_BATTERY_MAH <= 10000,
               "COMPANION_BATTERY_MAH: the cell's capacity in mAh, 0 when not known");
_Static_assert(COMPANION_BRIGHTNESS_CEILING_PERCENT >= 10 &&
                   COMPANION_BRIGHTNESS_CEILING_PERCENT <= 100,
               "COMPANION_BRIGHTNESS_CEILING_PERCENT: from 10 to 100");
_Static_assert(LIA_ALLOW_PLAIN_HTTP_ON_LAN == 0 || LIA_ALLOW_PLAIN_HTTP_ON_LAN == 1,
               "LIA_ALLOW_PLAIN_HTTP_ON_LAN: 0 or 1");
/* A Wi-Fi name has 32 bytes at most, a password 63 (sizeof counts the terminator). */
_Static_assert(sizeof(COMPANION_WIFI_1_SSID) <= 33 && sizeof(COMPANION_WIFI_2_SSID) <= 33 &&
                   sizeof(COMPANION_WIFI_3_SSID) <= 33,
               "a Wi-Fi name has 32 characters at most");
_Static_assert(sizeof(COMPANION_WIFI_1_PASSWORD) <= 64 && sizeof(COMPANION_WIFI_2_PASSWORD) <= 64 &&
                   sizeof(COMPANION_WIFI_3_PASSWORD) <= 64,
               "a Wi-Fi password has 63 characters at most");
