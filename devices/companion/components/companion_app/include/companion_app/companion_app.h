/*
 * companion_app - the listening on the device: one task and its queue join the BOOT button, the
 * network, LIA's door (lia_client) and the voice link (voice_link) to the screen (the green dot,
 * the notices, the eyes' conversation states and levels). The rules are listening.h's, the
 * eyes' eye_mapping.h's; this is their wiring.
 */
#pragma once

#include <stdbool.h>
#include <stddef.h>

#include "esp_err.h"
#include "texts/texts.h"

#ifdef __cplusplus
extern "C" {
#endif

/**
 * @brief Make the door's client and the voice link, then start the task.
 *
 * @param language The language the notices are said in.
 * @return ESP_ERR_INVALID_STATE when the settings name no LIA or no key, or when called twice;
 *         the door's or the link's own errors otherwise.
 */
esp_err_t companion_app_start(texts_language_t language);

/** @brief The BOOT button was pressed: listening on, or off. */
void companion_app_button(void);

/** @brief The screen was knocked on (inputs/knock.h): listening on; nothing when it is on, or on
 *         its way on or off (listening.h). */
void companion_app_knock(void);

/**
 * @brief The person touched the screen. While a session is under way and the agent is heard, it is
 *        cut short and the microphone opens (half duplex: the person's way to take the turn,
 *        voice_link_interrupt); nothing otherwise. From any task.
 */
void companion_app_interrupt(void);

/** @brief The person's volume, 0 to 100 %. */
void companion_app_set_volume(int percent);

/** @brief Whether a session is under way: the eyes' state is then the listening's, not the
 *  day's. */
bool companion_app_active(void);

/**
 * @brief The status card's « Last session » (last_session.h), from any task: how the last press
 *        that opened ended and how long the voice was there, since the device started.
 * @return The length written; 0 before any press that opened (the card then shows a dash).
 */
size_t companion_app_last_session(texts_language_t language, char *out, size_t size);

#ifdef __cplusplus
}
#endif
