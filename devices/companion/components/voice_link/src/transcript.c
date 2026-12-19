/* voice_link - the conversation's turns, from the transcription streams (see transcript.h). */
#include "voice_link/transcript.h"

#include <ctype.h>
#include <string.h>

/* Appends what fits of `text`, never ending in the middle of a UTF-8 character. */
static void append(char *buffer, size_t *length, size_t max, const char *text, size_t len)
{
    const size_t room = max - 1 - *length;
    size_t take = len < room ? len : room;
    if (take < len) {
        while (take > 0 && ((unsigned char)text[take] & 0xC0) == 0x80) {
            take--; /* text[take] continues a character begun before it */
        }
    }
    memcpy(buffer + *length, text, take);
    *length += take;
    buffer[*length] = '\0';
}

static bool word_byte(char c)
{
    const unsigned char byte = (unsigned char)c;
    return isalnum(byte) || byte >= 0x80;
}

/* The first word: letters, digits and non-ASCII characters, after what precedes them. */
static size_t first_word(const char *text, const char **word)
{
    while (*text != '\0' && !word_byte(*text)) {
        text++;
    }
    *word = text;
    size_t length = 0;
    while (word_byte(text[length])) {
        length++;
    }
    return length;
}

/* Two versions of one utterance begin with the same word (letter case aside). */
static bool same_utterance(const char *older, const char *newer)
{
    const char *a = NULL;
    const char *b = NULL;
    const size_t length = first_word(older, &a);
    if (length == 0 || length != first_word(newer, &b)) {
        return false;
    }
    for (size_t i = 0; i < length; i++) {
        if (tolower((unsigned char)a[i]) != tolower((unsigned char)b[i])) {
            return false;
        }
    }
    return true;
}

static transcript_stream_t *find(transcript_t *t, const char *stream_id)
{
    for (int i = 0; i < VOICE_TRANSCRIPT_STREAMS; i++) {
        if (t->streams[i].used && strcmp(t->streams[i].id, stream_id) == 0) {
            return &t->streams[i];
        }
    }
    return NULL;
}

/* The turn under way, handed over and started afresh; false when nothing was heard. */
static bool take_turn(transcript_t *t, transcript_turn_t *turn)
{
    if (t->person_length == 0 && t->agent_length == 0) {
        return false;
    }
    memcpy(turn->person, t->person, t->person_length + 1);
    memcpy(turn->agent, t->agent, t->agent_length + 1);
    t->person[0] = t->agent[0] = '\0';
    t->person_length = t->agent_length = t->utterance = 0;
    t->turn++; /* the streams still open belong to the turn handed over */
    return true;
}

void transcript_reset(transcript_t *t)
{
    memset(t, 0, sizeof(*t));
}

bool transcript_open(transcript_t *t, const char *stream_id, bool from_agent,
                     transcript_turn_t *turn)
{
    transcript_stream_t *slot = NULL;
    for (int i = 0; i < VOICE_TRANSCRIPT_STREAMS && slot == NULL; i++) {
        slot = t->streams[i].used ? NULL : &t->streams[i];
    }
    if (slot == NULL || strlen(stream_id) >= sizeof(slot->id)) {
        return false;
    }
    /* The person speaking again after the agent spoke: the turn is complete. */
    const bool completed = !from_agent && t->agent_length > 0 && take_turn(t, turn);
    slot->used = true;
    slot->from_agent = from_agent;
    slot->space_before = from_agent && t->agent_length > 0;
    slot->turn = t->turn;
    slot->length = 0;
    slot->text[0] = '\0';
    memcpy(slot->id, stream_id, strlen(stream_id) + 1);
    return completed;
}

void transcript_chunk(transcript_t *t, const char *stream_id, const char *text, size_t len)
{
    transcript_stream_t *slot = find(t, stream_id);
    if (slot == NULL || slot->turn != t->turn || len == 0) {
        return;
    }
    if (!slot->from_agent) {
        append(slot->text, &slot->length, sizeof(slot->text), text, len);
        return;
    }
    if (slot->space_before) {
        slot->space_before = false;
        const bool spaced = t->agent[t->agent_length - 1] == ' ' || text[0] == ' ';
        if (!spaced) {
            append(t->agent, &t->agent_length, sizeof(t->agent), " ", 1);
        }
    }
    append(t->agent, &t->agent_length, sizeof(t->agent), text, len);
}

void transcript_close(transcript_t *t, const char *stream_id)
{
    transcript_stream_t *slot = find(t, stream_id);
    if (slot == NULL) {
        return;
    }
    slot->used = false;
    if (slot->from_agent || slot->turn != t->turn || slot->length == 0) {
        return;
    }
    /* A newer version of the current utterance replaces it; a new utterance follows it. */
    if (t->person_length > 0 && !same_utterance(t->person + t->utterance, slot->text)) {
        append(t->person, &t->person_length, sizeof(t->person), " ", 1);
        t->utterance = t->person_length;
    }
    t->person_length = t->utterance;
    t->person[t->person_length] = '\0';
    append(t->person, &t->person_length, sizeof(t->person), slot->text, slot->length);
}

bool transcript_flush(transcript_t *t, transcript_turn_t *turn)
{
    return take_turn(t, turn);
}
