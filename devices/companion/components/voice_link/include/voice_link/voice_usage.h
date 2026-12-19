/*
 * voice_link - what a provider reports it counted of a session (Gemini Live's usageMetadata), by
 * modality: the person's meter prices it (design 2026-12-17). Portable C.
 */
#pragma once

#include <stdint.h>

/** One usage report: tokens to add to the session's (a cached share is counted in its own). */
typedef struct {
    uint64_t text_in;
    uint64_t audio_in;
    uint64_t cached_text_in;
    uint64_t cached_audio_in;
    uint64_t text_out;
    uint64_t audio_out;
    uint64_t thoughts; /**< Billed at the text output's rate. */
} voice_usage_t;
