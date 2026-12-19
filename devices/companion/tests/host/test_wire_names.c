/* sources: components/voice_link/src components/lia_client/src components/json_lite/src */
/* The wires the device declares are LIA's names (`LiveProvider.wires`), held to the list LIA
 * itself writes (tools/door_fixtures.py: `device_wire_names`): a name LIA does not know would
 * be ignored at the opening, and the provider it stands for refused as unsupported. The answer of
 * a server of before (no `wire`) reads as the Fish Audio agent's wire, the voice link's name. */
#include <stdbool.h>
#include <stdio.h>
#include <string.h>

#include "json_lite/json_read.h"
#include "lia_client/door.h"
#include "test.h"
#include "voice_link/wire_names.h"

static char text[16384];
static lia_session_t session;

/* A recorded answer, terminated; its length. */
static size_t fixture(const char *name)
{
    char path[256];
    snprintf(path, sizeof(path), "%s/%s.json", HOST_FIXTURES_DIR, name);
    FILE *file = fopen(path, "rb");
    CHECK(file != NULL);
    if (file == NULL) {
        text[0] = '\0';
        return 0;
    }
    const size_t length = fread(text, 1, sizeof(text) - 1, file);
    fclose(file);
    text[length] = '\0';
    return length;
}

/* Whether LIA lists `name` among the wires a device may declare. */
static bool lia_knows(const char *name)
{
    const size_t length = fixture("device_wires");
    json_value_t doc;
    if (!json_read_document(text, length, &doc)) {
        return false;
    }
    const json_value_t wires = json_read_member(&doc, "wires");
    for (size_t i = 0;; i++) {
        const json_value_t wire = json_read_element(&wires, i);
        if (wire.kind != JSON_STRING) {
            return false;
        }
        char word[64];
        size_t kept = 0;
        if (json_read_string(&wire, word, sizeof(word), &kept) && strcmp(word, name) == 0) {
            return true;
        }
    }
}

static void every_wire_the_device_declares_is_one_lia_knows(void)
{
    const char *const wires[] = {VOICE_WIRE_NAME_FISH_AGENT, VOICE_WIRE_NAME_FISH_REALTIME,
                                 VOICE_WIRE_NAME_GEMINI, VOICE_WIRE_NAME_ELEVENLABS};
    for (size_t i = 0; i < sizeof(wires) / sizeof(wires[0]); i++) {
        CHECK(lia_knows(wires[i]));
    }
    CHECK(!lia_knows("a-wire-nobody-declares")); /* the list is read, not assumed */
}

static void a_server_of_before_answers_the_fish_agents_wire(void)
{
    const size_t length = fixture("door_start");
    char *wire = strstr(text, ",\"wire\":\"" VOICE_WIRE_NAME_FISH_AGENT "\"");
    CHECK(wire != NULL);
    if (wire == NULL) {
        return;
    }
    const size_t cut = strlen(",\"wire\":\"" VOICE_WIRE_NAME_FISH_AGENT "\"");
    memmove(wire, wire + cut, strlen(wire + cut) + 1); /* the answer without its wire */
    CHECK(door_read_start(text, length - cut, &session) == DOOR_READ_OK);
    CHECK(strcmp(session.wire, VOICE_WIRE_NAME_FISH_AGENT) == 0);
}

int main(void)
{
    RUN(every_wire_the_device_declares_is_one_lia_knows);
    RUN(a_server_of_before_answers_the_fish_agents_wire);
    return test_summary("wire_names");
}
