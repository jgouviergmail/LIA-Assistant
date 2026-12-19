/* voice_link - the exchanges of a WebSocket wire's conversation (see voice_turns.h). */
#include "voice_link/voice_turns.h"

#include <string.h>

void voice_turns_reset(voice_turns_t *t)
{
    memset(t, 0, sizeof(*t));
}

/* `text` after what `side` holds (a space before whole words), cut where no character is split
 * once the side is full; a space goes only before something. */
static void append(char *side, size_t *length, const char *text, bool fragment)
{
    const size_t max = LIA_TURN_TEXT_MAX_BYTES - 1;
    const size_t space = *length > 0 && !fragment ? 1 : 0;
    if (*length + space >= max) {
        return;
    }
    size_t take = strlen(text);
    if (take > max - *length - space) {
        take = max - *length - space;
        /* The cut falls inside a character: back to where that character starts. */
        while (take > 0 && ((unsigned char)text[take] & 0xC0) == 0x80) {
            take--;
        }
    }
    if (take == 0) {
        return;
    }
    if (space > 0) {
        side[(*length)++] = ' ';
    }
    memcpy(side + *length, text, take);
    *length += take;
    side[*length] = '\0';
}

void voice_turns_heard(voice_turns_t *t, bool voice, const char *text, bool fragment)
{
    if (text == NULL || text[0] == '\0') {
        return;
    }
    if (voice) {
        append(t->turn.agent, &t->voice_length, text, fragment);
    } else {
        append(t->turn.person, &t->person_length, text, fragment);
    }
}

bool voice_turns_done(voice_turns_t *t, transcript_turn_t *out)
{
    if (t->person_length == 0 && t->voice_length == 0) {
        return false;
    }
    memcpy(out, &t->turn, sizeof(*out));
    voice_turns_reset(t);
    return true;
}
