/* companion_app - the status card's « Last session » (see last_session.h). */
#include "companion_app/last_session.h"

#include <string.h>

#include "companion_app/refusals.h"

/* The word: bit 31 known, bit 30 the voice came, bits 24-29 the notice, bits 0-23 the seconds. */
#define KNOWN_BIT (1u << 31)
#define LIVE_BIT (1u << 30)
#define NOTICE_SHIFT 24u
#define NOTICE_MASK 0x3Fu
_Static_assert(NOTICE_COUNT <= (int)NOTICE_MASK + 1, "every notice fits the word");

/* Between the time and how it ended: « 2:07 — Connection lost ». */
#define SEPARATOR " \xE2\x80\x94 "

uint32_t last_session_pack(const last_session_t *last)
{
    if (!last->known) {
        return 0u;
    }
    const uint32_t seconds = last->listened_s < LAST_SESSION_LISTENED_MAX_S
                                 ? last->listened_s
                                 : LAST_SESSION_LISTENED_MAX_S;
    return KNOWN_BIT | (last->was_live ? LIVE_BIT : 0u) |
           (((uint32_t)last->notice & NOTICE_MASK) << NOTICE_SHIFT) | seconds;
}

last_session_t last_session_unpack(uint32_t word)
{
    const uint32_t notice = (word >> NOTICE_SHIFT) & NOTICE_MASK;
    if ((word & KNOWN_BIT) == 0u || notice >= (uint32_t)NOTICE_COUNT) {
        return (last_session_t){.notice = NOTICE_NONE};
    }
    return (last_session_t){
        .known = true,
        .notice = (notice_t)notice,
        .was_live = (word & LIVE_BIT) != 0u,
        .listened_s = word & LAST_SESSION_LISTENED_MAX_S,
    };
}

/* How many bytes the character starting at `lead` takes (a stray byte counts as one). */
static size_t character_bytes(unsigned char lead)
{
    return lead >= 0xF0u ? 4u : lead >= 0xE0u ? 3u : lead >= 0xC0u ? 2u : 1u;
}

/* Appends `text` to the `*used` bytes of `out`, whole characters only, as many as `size` keeps
 * with its terminator; false once one did not fit. */
static bool append(char *out, size_t size, size_t *used, const char *text)
{
    for (size_t at = 0; text[at] != '\0';) {
        const size_t bytes = character_bytes((unsigned char)text[at]);
        if (*used + bytes >= size) {
            return false;
        }
        memcpy(out + *used, text + at, bytes);
        *used += bytes;
        at += bytes;
    }
    return true;
}

size_t last_session_line(const last_session_t *last, const char *clock, texts_language_t language,
                         char *out, size_t size)
{
    if (size == 0u) {
        return 0u;
    }
    size_t used = 0u;
    const char *ended = last->known && last->notice != NOTICE_NONE && last->notice < NOTICE_COUNT
                            ? texts_get(notice_text(last->notice), language)
                            : NULL;
    if (last->known && last->was_live) {
        if (append(out, size, &used, clock) && ended != NULL &&
            append(out, size, &used, SEPARATOR)) {
            (void)append(out, size, &used, ended);
        }
    } else if (ended != NULL) {
        (void)append(out, size, &used, ended);
    }
    out[used] = '\0';
    return used;
}
