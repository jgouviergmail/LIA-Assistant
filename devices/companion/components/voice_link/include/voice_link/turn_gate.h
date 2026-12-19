/*
 * voice_link - the turns of a half-duplex conversation (the owner's decision, 2026-12-17: no echo
 * cancelling for now; the device's processor cannot afford it beside the eyes, measured).
 *
 * The microphone follows the speaker: it is closed while the speaker sounds the agent's voice (a
 * frame at VOICE_TURN_VOICE_DBFS or louder, played) and VOICE_TURN_TAIL_MS after its last sound
 * (what the speaker's DMA still held, the room's echo): the agent never hears itself.
 *
 * The voice comes in bursts: a voiced frame begins one or carries it on, VOICE_TURN_TAIL_MS
 * without one ends it. A touch while the agent is heard cuts its answer short: every burst begun
 * before VOICE_TURN_GUARD_MS after the touch is that answer, still on its way, and is played as
 * silence (VOICE_TURN_MUTE_MAX_MS at most: an agent that never stops is heard again). A burst begun
 * later is a new answer: it is heard, and closes the microphone again.
 *
 * Pure code, lock-free: the speaker's task plays, the feeding's asks for the microphone, the
 * link's alone cuts, and makes the gate again for each session (the speaker silent by then). Each
 * field has one writer; a pair written by one task is stored, then read, in an order that never
 * shows a reader a burst's end with another burst's start. Times are 32-bit milliseconds that may
 * wrap round: the windows are seconds long, the sessions minutes.
 */
#pragma once

#include <stdatomic.h>
#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    atomic_uint voice_until_ms; /**< The speaker's: the agent's burst, heard or cut, until then. */
    atomic_uint burst_ms;       /**< The speaker's: when that burst began. */
    atomic_uint sound_until_ms; /**< The speaker's: the microphone is closed until then. */
    atomic_uint cut_ms;         /**< The link's: when the person last cut the agent short. */
    atomic_bool cut;            /**< The link's: whether they did, in this session. */
} turn_gate_t;

/** @brief A gate for a new session, at `now_ms`: the microphone open, nothing cut. */
void turn_gate_init(turn_gate_t *gate, uint32_t now_ms);

/**
 * @brief A frame of the agent's voice, at `dbfs`, is about to be played (the speaker's task).
 * @return true when it is a cut answer's: to be played as silence.
 */
bool turn_gate_play(turn_gate_t *gate, float dbfs, uint32_t now_ms);

/** @brief Whether the agent is heard now: its voice sounds, or its tail. */
bool turn_gate_heard(const turn_gate_t *gate, uint32_t now_ms);

/** @brief Whether the microphone may send what it hears now (else: silence). */
bool turn_gate_mic_open(const turn_gate_t *gate, uint32_t now_ms);

/**
 * @brief A touch (the link's task): true when it cuts the agent short, the agent being heard and
 *        having sounded since the last cut; false, and nothing changes, otherwise.
 */
bool turn_gate_interrupt(turn_gate_t *gate, uint32_t now_ms);

#ifdef __cplusplus
}
#endif
