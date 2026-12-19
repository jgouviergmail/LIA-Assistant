/* voice_link - the turns of a half-duplex conversation (see turn_gate.h). */
#include "voice_link/turn_gate.h"

#include "constants.h"

_Static_assert(VOICE_TURN_TAIL_MS > 0 && VOICE_TURN_GUARD_MS > 0, "a tail and a guard");
_Static_assert(VOICE_TURN_GUARD_MS < VOICE_TURN_MUTE_MAX_MS,
               "a cut answer is muted beyond the guard, while it lasts");
_Static_assert(VOICE_TURN_MUTE_MAX_MS < 60000, "windows of seconds, far below the clock's turn");

/* Whether `a` is strictly before `b`: the difference read signed, right across the clock wrapping
 * round (windows are seconds long, far below the half of the clock's turn). */
static bool before(uint32_t a, uint32_t b)
{
    return (int32_t)(b - a) > 0;
}

void turn_gate_init(turn_gate_t *gate, uint32_t now_ms)
{
    atomic_store(&gate->cut, false);
    atomic_store(&gate->cut_ms, now_ms);
    atomic_store(&gate->burst_ms, now_ms);
    atomic_store(&gate->voice_until_ms, now_ms);
    atomic_store(&gate->sound_until_ms, now_ms);
}

/* Whether the burst under way, at `now_ms`, is the answer the person cut short. */
static bool cut_answer(const turn_gate_t *gate, uint32_t now_ms)
{
    if (!atomic_load(&gate->cut)) {
        return false;
    }
    const uint32_t cut_ms = atomic_load(&gate->cut_ms);
    const uint32_t voice_until = atomic_load(&gate->voice_until_ms); /* the end, then its start */
    const uint32_t burst_ms = atomic_load(&gate->burst_ms);
    return !before(cut_ms + VOICE_TURN_GUARD_MS, burst_ms) && before(now_ms, voice_until) &&
           before(now_ms, cut_ms + VOICE_TURN_MUTE_MAX_MS);
}

bool turn_gate_play(turn_gate_t *gate, float dbfs, uint32_t now_ms)
{
    const bool voiced = dbfs >= VOICE_TURN_VOICE_DBFS;
    if (voiced) {
        if (!before(now_ms, atomic_load(&gate->voice_until_ms))) {
            atomic_store(&gate->burst_ms, now_ms); /* after a quiet gap: a burst begins */
        }
        /* Stored after the burst's start: a reader seeing this end sees that start. */
        atomic_store(&gate->voice_until_ms, now_ms + VOICE_TURN_TAIL_MS);
    }
    const bool muted = cut_answer(gate, now_ms);
    if (voiced && !muted) {
        atomic_store(&gate->sound_until_ms, now_ms + VOICE_TURN_TAIL_MS); /* it sounds */
    }
    return muted;
}

bool turn_gate_heard(const turn_gate_t *gate, uint32_t now_ms)
{
    return before(now_ms, atomic_load(&gate->sound_until_ms));
}

bool turn_gate_mic_open(const turn_gate_t *gate, uint32_t now_ms)
{
    return !turn_gate_heard(gate, now_ms);
}

bool turn_gate_interrupt(turn_gate_t *gate, uint32_t now_ms)
{
    const uint32_t sound_until = atomic_load(&gate->sound_until_ms);
    if (!before(now_ms, sound_until)) {
        return false; /* not heard: nothing to cut */
    }
    /* The link writes the cut alone: reading it back here races with nobody. */
    if (atomic_load(&gate->cut) &&
        !before(atomic_load(&gate->cut_ms), sound_until - VOICE_TURN_TAIL_MS)) {
        return false; /* nothing sounded since the last cut: its tail only */
    }
    atomic_store(&gate->cut_ms, now_ms);
    atomic_store(&gate->cut, true); /* after its time: a reader seeing the cut sees when */
    return true;
}
