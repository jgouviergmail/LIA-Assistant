/*
 * The companion's personal settings: your Wi-Fi networks, your LIA, your language and habits.
 *
 * Copy this file to user_config.h, in this folder, and fill it in. user_config.h is ignored by
 * git: your passwords and your key never leave your computer, except into the device itself.
 * Anything user_config.h leaves out takes the value written here, so a copy made from an older
 * version of this file keeps working.
 *
 * Every other value (timings, sizes, thresholds) is in constants.h.
 */
#pragma once

/* --- Wi-Fi -------------------------------------------------------------------------------
 * Up to three networks, the first preferred: the device joins the first one it can see, and
 * moves back to a preferred one when it comes back in reach (never during a conversation; how
 * often it looks and how strong the signal must be: NET_WIFI_PREFERRED_CHECK_MS and
 * NET_WIFI_MOVE_MIN_RSSI_DBM in constants.h).
 * Leave a name empty when there is no such network. Names and passwords as written on the box.
 * The device sees 2.4 GHz networks only, and never a hidden one (a network that does not show
 * its name). A phone's shared connection must offer 2.4 GHz — on an iPhone, Personal Hotspot ›
 * Maximize Compatibility — and an iPhone shows its hotspot only while that screen is open or
 * another device is connected to it. */
#ifndef COMPANION_WIFI_1_SSID
#define COMPANION_WIFI_1_SSID ""
#endif
#ifndef COMPANION_WIFI_1_PASSWORD
#define COMPANION_WIFI_1_PASSWORD ""
#endif
#ifndef COMPANION_WIFI_2_SSID
#define COMPANION_WIFI_2_SSID ""
#endif
#ifndef COMPANION_WIFI_2_PASSWORD
#define COMPANION_WIFI_2_PASSWORD ""
#endif
#ifndef COMPANION_WIFI_3_SSID
#define COMPANION_WIFI_3_SSID ""
#endif
#ifndef COMPANION_WIFI_3_PASSWORD
#define COMPANION_WIFI_3_PASSWORD ""
#endif

/* --- LIA ---------------------------------------------------------------------------------
 * The address of your LIA's API, ending in /api/v1 (for instance
 * "https://lia.example.org/api/v1"), and the key made for this device in LIA › Settings ›
 * External access (Audio Direct). Empty: the device never calls LIA. The key opens your voice
 * sessions: anyone holding the device can read it, so use a key made for the device alone,
 * which you can revoke. */
#ifndef LIA_API_BASE_URL
#define LIA_API_BASE_URL ""
#endif
#ifndef LIA_DEVICE_KEY
#define LIA_DEVICE_KEY ""
#endif
/* The discussion your conversations with the device go to: "" for the main one. */
#ifndef LIA_DISCUSSION
#define LIA_DISCUSSION ""
#endif
/* For a LIA whose certificate comes from your own certificate authority: that authority's
 * certificate, in PEM ("-----BEGIN CERTIFICATE-----\n...\n-----END CERTIFICATE-----\n").
 * Leave empty to trust the public authorities only. */
#ifndef LIA_PRIVATE_CA_PEM
#define LIA_PRIVATE_CA_PEM ""
#endif
/* 1 lets the device reach a LIA in plain HTTP, without encryption, on your local network only
 * (a private address such as 192.168.1.20, or a name such as nas.local). Never on the Internet. */
#ifndef LIA_ALLOW_PLAIN_HTTP_ON_LAN
#define LIA_ALLOW_PLAIN_HTTP_ON_LAN 0
#endif

/* --- You ---------------------------------------------------------------------------------
 * The language of the texts on screen: fr, en, de, es, it or zh. */
#ifndef COMPANION_LANGUAGE
#define COMPANION_LANGUAGE "fr"
#endif
/* Your time zone, as a POSIX TZ string. Paris, Brussels, Berlin, Rome, Madrid:
 * "CET-1CEST,M3.5.0,M10.5.0/3"; London: "GMT0BST,M3.5.0/1,M10.5.0"; New York:
 * "EST5EDT,M3.2.0,M11.1.0"; Shanghai: "CST-8". */
#ifndef COMPANION_TIME_ZONE
#define COMPANION_TIME_ZONE "CET-1CEST,M3.5.0,M10.5.0/3"
#endif

/* --- Sound -------------------------------------------------------------------------------
 * The loudspeaker's volume and the microphone's gain, from 0 to 100. */
#ifndef COMPANION_VOLUME_PERCENT
#define COMPANION_VOLUME_PERCENT 60
#endif
#ifndef COMPANION_MIC_GAIN_PERCENT
#define COMPANION_MIC_GAIN_PERCENT 60
#endif

/* --- Screen ------------------------------------------------------------------------------
 * The brightest the screen may be, from 10 to 100 % of the panel's maximum: a lower ceiling
 * spares the panel. */
#ifndef COMPANION_BRIGHTNESS_CEILING_PERCENT
#define COMPANION_BRIGHTNESS_CEILING_PERCENT 80
#endif
/* Night hours, "HH:MM" in your time zone: the eyes sleep and the screen is at its dimmest; a
 * touch, a move or a button wakes them for a moment. The same time twice, or "", for none. */
#ifndef COMPANION_NIGHT_START
#define COMPANION_NIGHT_START "23:00"
#endif
#ifndef COMPANION_NIGHT_END
#define COMPANION_NIGHT_END "07:00"
#endif
