/**
 * @file screen_layout.h
 * @brief The face and its layers laid out for the screen's shape: one door, read by the device
 *        (port/display_out.c), the simulator (tools/sim) and the tests, so that none lays a round
 *        screen out otherwise.
 *
 * A rectangle (the 1.8's) keeps every default. A round screen (the 1.75C's) has no corner: the dot
 * glows at its top and the face looks for its light there, the notice sits where the disc holds
 * every line whole, the status card keeps its rows and bars to the disc, and the eyes keep to the
 * disc and fall onto its arc.
 */
#pragma once

#include <stdbool.h>

#include "display_out/layer_card.h"
#include "display_out/layer_dot.h"
#include "display_out/layer_notice.h"
#include "eyes/eyes.h"

/**
 * @brief Lay out, for a round screen or not, configurations set to their defaults first: the
 *        face's (before eyes_init), the dot's, the notice's and the status card's (before their
 *        own init).
 */
void screen_layout_for(bool round, eyes_config_t *eyes, layer_dot_config_t *dot,
                       layer_notice_config_t *notice, layer_card_config_t *card);
