/* sources: components/lia_client/src components/json_lite/src */
/*
 * The Live door's words: the answers it sends (recorded from LIA's own response models by
 * tools/door_fixtures.py) read whole or refused, and the bodies the device sends built only when
 * the door would take them.
 */
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "lia_client/door.h"
#include "json_lite/json_read.h"
#include "test.h"

/* The structures are large (a lookup's text is 12 KB): kept out of the stack. */
static lia_session_t session;
static lia_tool_answer_t tool;
static lia_extend_answer_t extend;
static lia_end_answer_t end_answer;
static char text[16384];
static char body[16384];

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

/* The recorded answer with `from` (which it holds once) replaced by `to`; its length. */
static size_t variant(const char *name, const char *from, const char *to)
{
    fixture(name);
    char *at = strstr(text, from);
    CHECK(at != NULL && strstr(at + 1, from) == NULL);
    if (at == NULL) {
        return strlen(text);
    }
    char rest[16384];
    snprintf(rest, sizeof(rest), "%s", at + strlen(from));
    snprintf(at, sizeof(text) - (size_t)(at - text), "%s%s", to, rest);
    return strlen(text);
}

static void an_opening_is_read_whole(void)
{
    const size_t length = fixture("door_start");
    CHECK(door_read_start(text, length, &session) == DOOR_READ_OK);
    CHECK(strcmp(session.session_id, "0123456789abcdef0123456789abcdef") == 0);
    CHECK(strcmp(session.provider, "fishaudio") == 0);
    CHECK(strcmp(session.connection, "token") == 0);
    CHECK(strcmp(session.audio_transport, "webrtc") == 0);
    CHECK(session.connect_within_s == 299 && session.expires_in_s == 1799);
    CHECK(session.session_max_minutes == 30 && session.extension_minutes == 15);
    CHECK(session.extension_prompt_s == 60 && session.turn_text_max_chars == 4000);
    CHECK(session.tool_wait_s == 25);
    CHECK(strcmp(session.lookup_failed_line, "Je n\xe2\x80\x99"
                                             "arrive pas \xc3\xa0 joindre LIA pour "
                                             "l\xe2\x80\x99instant.") == 0);
    /* The provider's credential, whole and unescaped: the voice link reads it as JSON. */
    json_value_t credential;
    CHECK(json_read_document(session.credential, strlen(session.credential), &credential));
    json_value_t url = json_read_member(&credential, "livekit_url");
    char host[64];
    CHECK(json_read_string(&url, host, sizeof(host), NULL));
    CHECK(strcmp(host, "wss://fish-agent-dn1z7qaf.livekit.cloud") == 0);
}

static void a_provider_that_names_no_wait_gets_the_default(void)
{
    const size_t length = fixture("door_start_no_wait");
    CHECK(door_read_start(text, length, &session) == DOOR_READ_OK);
    CHECK(session.tool_wait_s == LIA_TOOL_DEFAULT_WAIT_S);
    CHECK(session.session_max_minutes == 0);
    CHECK(strcmp(session.credential, "single-use-token") == 0);
    /* A wait outside what a voice would hold is no wait. */
    size_t changed = variant("door_start", "\"client_tool_timeout_seconds\":25",
                             "\"client_tool_timeout_seconds\":0");
    CHECK(door_read_start(text, changed, &session) == DOOR_READ_OK);
    CHECK(session.tool_wait_s == LIA_TOOL_DEFAULT_WAIT_S);
    changed = variant("door_start", "\"client_tool_timeout_seconds\":25",
                      "\"client_tool_timeout_seconds\":\"25\"");
    CHECK(door_read_start(text, changed, &session) == DOOR_READ_OK);
    CHECK(session.tool_wait_s == LIA_TOOL_DEFAULT_WAIT_S);
}

static void an_opening_that_is_not_the_doors_is_refused(void)
{
    const char *broken[][2] = {
        {"\"session_id\":\"0123456789abcdef0123456789abcdef\",", ""},
        {"\"0123456789abcdef0123456789abcdef\"", "\"../../etc\""},
        {"\"0123456789abcdef0123456789abcdef\"", "\"\""},
        {"\"expires_in_seconds\":1799", "\"expires_in_seconds\":\"1799\""},
        {"\"expires_in_seconds\":1799", "\"expires_in_seconds\":-1"},
        {"\"expires_in_seconds\":1799", "\"expires_in_seconds\":17.5"},
        {"\"connect_within_seconds\":299,", ""},
        {"\"credential\":", "\"credentials\":"},
        {"\"setup\":{\"client_tool_timeout_seconds\":25}", "\"setup\":[]"},
        {"\"lookup_failed_line\":", "\"lookup_line\":"},
        {"\"provider\":\"fishaudio\"", "\"provider\":null"},
    };
    for (size_t i = 0; i < sizeof(broken) / sizeof(broken[0]); i++) {
        const size_t length = variant("door_start", broken[i][0], broken[i][1]);
        CHECK(door_read_start(text, length, &session) == DOOR_READ_MALFORMED);
    }
    const size_t length = fixture("door_start");
    CHECK(door_read_start(text, length - 1, &session) == DOOR_READ_MALFORMED);
    CHECK(door_read_start("", 0, &session) == DOOR_READ_MALFORMED);
    CHECK(door_read_start("Not the door", 12, &session) == DOOR_READ_MALFORMED);
    CHECK(door_read_start("[]", 2, &session) == DOOR_READ_MALFORMED);
}

/* `count` times `ch`, quoted: a JSON string value of that many bytes. */
static const char *quoted_run(char ch, size_t count)
{
    static char run[LIA_TOOL_TEXT_MAX + 8];
    run[0] = '"';
    memset(run + 1, ch, count);
    run[count + 1] = '"';
    run[count + 2] = '\0';
    return run;
}

static void a_value_longer_than_the_device_keeps_is_refused(void)
{
    /* The recorded credential replaced by one a byte too long to keep with its terminator. */
    fixture("door_start");
    char *value = strstr(text, "\"credential\":\"") + strlen("\"credential\":");
    char *after = strstr(text, "\",\"connect_within_seconds\"");
    CHECK(value != NULL && after != NULL);
    static char rest[2048];
    snprintf(rest, sizeof(rest), "%s", after + 1);
    snprintf(value, sizeof(text) - (size_t)(value - text), "%s%s",
             quoted_run('x', LIA_CREDENTIAL_MAX), rest);
    CHECK(door_read_start(text, strlen(text), &session) == DOOR_READ_TOO_LONG);
    /* One byte less: it fits. */
    fixture("door_start");
    value = strstr(text, "\"credential\":\"") + strlen("\"credential\":");
    after = strstr(text, "\",\"connect_within_seconds\"");
    snprintf(rest, sizeof(rest), "%s", after + 1);
    snprintf(value, sizeof(text) - (size_t)(value - text), "%s%s",
             quoted_run('x', LIA_CREDENTIAL_MAX - 1), rest);
    CHECK(door_read_start(text, strlen(text), &session) == DOOR_READ_OK);
    CHECK(strlen(session.credential) == LIA_CREDENTIAL_MAX - 1);

    const size_t length = variant(
        "door_start",
        "\"Je n\xe2\x80\x99" "arrive pas \xc3\xa0 joindre LIA pour l\xe2\x80\x99instant.\"",
        quoted_run('y', LIA_LINE_MAX));
    CHECK(door_read_start(text, length, &session) == DOOR_READ_TOO_LONG);
}

static void a_lookup_answer_is_read_with_its_activity(void)
{
    size_t length = fixture("door_tool");
    CHECK(door_read_tool(text, length, &tool) == DOOR_READ_OK);
    CHECK(tool.ok && tool.has_activity);
    CHECK(strcmp(tool.family, "reading") == 0 && strcmp(tool.outcome, "succeeded") == 0);
    CHECK(strstr(tool.text, "Deux \xc3\xa9v\xc3\xa9nements demain") == tool.text);
    CHECK(strstr(tool.text, "\nRien d\xe2\x80\x99" "autre.") != NULL);

    length = fixture("door_tool_refused");
    CHECK(door_read_tool(text, length, &tool) == DOOR_READ_OK);
    CHECK(!tool.ok && !tool.has_activity);
    CHECK(strcmp(tool.text, "Je ne peux pas consulter cela.") == 0);

    length = fixture("door_tool_unknown_outcome");
    CHECK(door_read_tool(text, length, &tool) == DOOR_READ_OK);
    CHECK(tool.has_activity && strcmp(tool.family, "exploring") == 0 && tool.outcome[0] == '\0');

    /* No activity member at all: none. */
    const char *bare = "{\"text\":\"Fait.\",\"ok\":true}";
    CHECK(door_read_tool(bare, strlen(bare), &tool) == DOOR_READ_OK && !tool.has_activity);
    const char *broken[] = {
        "{\"text\":\"Fait.\"}",
        "{\"ok\":true}",
        "{\"text\":3,\"ok\":true}",
        "{\"text\":\"Fait.\",\"ok\":\"true\"}",
        "{\"text\":\"Fait.\",\"ok\":true,\"activity\":{\"outcome\":\"succeeded\"}}",
    };
    for (size_t i = 0; i < sizeof(broken) / sizeof(broken[0]); i++) {
        CHECK(door_read_tool(broken[i], strlen(broken[i]), &tool) == DOOR_READ_MALFORMED);
    }
}

static void a_lookup_text_longer_than_the_device_keeps_is_refused(void)
{
    static char longer[LIA_TOOL_TEXT_MAX + 64];
    strcpy(longer, "{\"text\":\"");
    const size_t at = strlen(longer);
    memset(longer + at, 'z', LIA_TOOL_TEXT_MAX);
    strcpy(longer + at + LIA_TOOL_TEXT_MAX, "\",\"ok\":true}");
    CHECK(door_read_tool(longer, strlen(longer), &tool) == DOOR_READ_TOO_LONG);
    /* One byte less, with the terminator: it fits. */
    strcpy(longer + at + LIA_TOOL_TEXT_MAX - 1, "\",\"ok\":true}");
    CHECK(door_read_tool(longer, strlen(longer), &tool) == DOOR_READ_OK);
    CHECK(strlen(tool.text) == LIA_TOOL_TEXT_MAX - 1);
}

static void an_extension_and_an_end_are_read(void)
{
    size_t length = fixture("door_extend");
    CHECK(door_read_extend(text, length, &extend) == DOOR_READ_OK);
    CHECK(extend.expires_in_s == 899 && !extend.has_credential);
    length = fixture("door_extend_credential");
    CHECK(door_read_extend(text, length, &extend) == DOOR_READ_OK);
    CHECK(extend.has_credential && strcmp(extend.credential, "fresh-single-use-token") == 0);
    CHECK(extend.connect_within_s == 59);
    const char *broken_extend = "{\"credential\":null}";
    CHECK(door_read_extend(broken_extend, strlen(broken_extend), &extend) == DOOR_READ_MALFORMED);

    length = fixture("door_end");
    CHECK(door_read_end(text, length, &end_answer) == DOOR_READ_OK);
    CHECK(strcmp(end_answer.relay, "scheduled") == 0 && end_answer.duration_s == 42);
    length = fixture("door_end_nothing");
    CHECK(door_read_end(text, length, &end_answer) == DOOR_READ_OK);
    CHECK(end_answer.relay[0] == '\0' && end_answer.duration_s == 0);
    const char *broken_end = "{\"relay\":\"scheduled\"}";
    CHECK(door_read_end(broken_end, strlen(broken_end), &end_answer) == DOOR_READ_MALFORMED);
}

static void an_opening_names_its_wire_its_setup_and_the_persons_meter(void)
{
    const size_t length = fixture("door_start_no_wait");
    CHECK(door_read_start(text, length, &session) == DOOR_READ_OK);
    CHECK(strcmp(session.wire, "gemini-live") == 0);
    /* The setup as LIA wrote it: the bytes of its object in the answer, never unescaped. */
    const char *from = strstr(text, "\"setup\":") + strlen("\"setup\":");
    const char *after = strstr(text, ",\"session_id\"");
    CHECK(session.setup == from && session.setup_len == (size_t)(after - from));
    CHECK(session.setup[0] == '{' && session.setup[session.setup_len - 1] == '}');
    /* The person's meter: the model's tariff and the connector's ceiling. */
    CHECK(session.has_rates && session.rates.unit == LIA_PRICE_PER_1M_TOKENS);
    CHECK_NEAR(session.rates.input, 0.5, 1e-9);
    CHECK_NEAR(session.rates.output, 2.0, 1e-9);
    CHECK(session.rates.has_audio_input && session.rates.has_audio_output);
    CHECK_NEAR(session.rates.audio_input, 3.0, 1e-9);
    CHECK_NEAR(session.rates.audio_output, 12.0, 1e-9);
    CHECK(session.rates.has_cached_input);
    CHECK_NEAR(session.rates.cached_input, 0.05, 1e-6);
    CHECK_NEAR(session.rates.usd_eur, 0.92, 1e-6);
    CHECK(session.has_budget);
    CHECK_NEAR(session.budget_eur, 1.5, 1e-9);
}

static void each_wire_opens_with_what_it_needs(void)
{
    /* A vendor-billed agent: no tariff, the vendor's bill comes with the end. */
    size_t length = fixture("door_start");
    CHECK(door_read_start(text, length, &session) == DOOR_READ_OK);
    CHECK(strcmp(session.wire, "fishaudio-agent") == 0);
    CHECK(!session.has_rates && !session.has_budget);
    length = fixture("door_start_elevenlabs");
    CHECK(door_read_start(text, length, &session) == DOOR_READ_OK);
    CHECK(strcmp(session.wire, "elevenlabs-agent-ws") == 0 && !session.has_rates);
    CHECK(strncmp(session.credential, "wss://api.elevenlabs.io/", 24) == 0);
    /* A duration-billed model: one rate, by the minute of audio. */
    length = fixture("door_start_realtime");
    CHECK(door_read_start(text, length, &session) == DOOR_READ_OK);
    CHECK(strcmp(session.wire, "fishaudio-realtime") == 0 && !session.has_budget);
    CHECK(session.has_rates && session.rates.unit == LIA_PRICE_PER_AUDIO_MINUTE);
    CHECK(!session.rates.has_audio_input && !session.rates.has_cached_input);
    CHECK_NEAR(session.rates.input, 0.02, 1e-9);
}

static void an_older_servers_opening_names_its_wire_by_its_provider(void)
{
    /* A server of before names no wire: the only one it opens for a device is Fish Audio's. */
    size_t length = variant("door_start", "\"wire\":\"fishaudio-agent\",", "");
    CHECK(door_read_start(text, length, &session) == DOOR_READ_OK);
    CHECK(strcmp(session.wire, "fishaudio-agent") == 0);
    length = variant("door_start_no_wait", "\"wire\":\"gemini-live\",", "");
    CHECK(door_read_start(text, length, &session) == DOOR_READ_MALFORMED);
}

static void a_meter_the_device_cannot_read_is_left_out_never_guessed(void)
{
    /* The meter is indicative: a tariff the device cannot price leaves it without one (and
     * without a ceiling it could hold, as the page), and the session still opens. */
    const char *unreadable[][2] = {
        {"\"pricing_unit\":\"per_1m_tokens\"", "\"pricing_unit\":\"per_galaxy\""},
        {"\"usd_eur_rate\":0.92", "\"usd_eur_rate\":0"},
        {"\"input_unit_price\":0.5", "\"input_unit_price\":\"0.5\""},
        {"\"output_unit_price\":2.0,", ""},
        {"\"audio_input_unit_price\":3.0", "\"audio_input_unit_price\":-3.0"},
    };
    for (size_t i = 0; i < sizeof(unreadable) / sizeof(unreadable[0]); i++) {
        const size_t length = variant("door_start_no_wait", unreadable[i][0], unreadable[i][1]);
        CHECK(door_read_start(text, length, &session) == DOOR_READ_OK);
        CHECK(!session.has_rates && session.has_budget);
    }
    /* A ceiling a person could not have set is none. */
    const char *ceilings[] = {"\"session_budget_eur\":-1", "\"session_budget_eur\":0",
                              "\"session_budget_eur\":null", "\"session_budget_eur\":\"1.5\""};
    for (size_t i = 0; i < sizeof(ceilings) / sizeof(ceilings[0]); i++) {
        const size_t length = variant("door_start_no_wait", "\"session_budget_eur\":1.5",
                                      ceilings[i]);
        CHECK(door_read_start(text, length, &session) == DOOR_READ_OK);
        CHECK(!session.has_budget && session.has_rates);
    }
}

static void a_fresh_credential_is_read_whole(void)
{
    static lia_credential_t credential;
    const size_t length = fixture("door_credential");
    CHECK(door_read_credential(text, length, &credential) == DOOR_READ_OK);
    CHECK(strcmp(credential.credential, "fresh-single-use-token-2") == 0);
    CHECK(credential.connect_within_s == 59);
    const char *broken = "{\"credential\":\"x\"}";
    CHECK(door_read_credential(broken, strlen(broken), &credential) == DOOR_READ_MALFORMED);
    CHECK(door_read_credential("[]", 2, &credential) == DOOR_READ_MALFORMED);
}

static void an_end_carries_the_vendors_own_bill_when_it_has_one(void)
{
    size_t length = fixture("door_end_bill");
    CHECK(door_read_end(text, length, &end_answer) == DOOR_READ_OK);
    CHECK(end_answer.duration_s == 90 && end_answer.has_bill);
    CHECK(end_answer.bill.has_cost_usd && end_answer.bill.has_credits);
    CHECK_NEAR(end_answer.bill.cost_usd, 0.12, 1e-6);
    CHECK(end_answer.bill.credits == 840);
    length = fixture("door_end");
    CHECK(door_read_end(text, length, &end_answer) == DOOR_READ_OK && !end_answer.has_bill);
    /* A server of before says nothing of a bill. */
    const char *older = "{\"relay\":\"scheduled\",\"duration_seconds\":3}";
    CHECK(door_read_end(older, strlen(older), &end_answer) == DOOR_READ_OK);
    CHECK(!end_answer.has_bill);
    /* A figure the device cannot read is not shown; the rest of the bill is. */
    length = variant("door_end_bill", "\"cost_usd\":0.12", "\"cost_usd\":\"0.12\"");
    CHECK(door_read_end(text, length, &end_answer) == DOOR_READ_OK);
    CHECK(end_answer.has_bill && !end_answer.bill.has_cost_usd && end_answer.bill.has_credits);
}

static void the_contract_is_read_from_lias_features(void)
{
    int contract = 0;
    size_t length = fixture("config");
    CHECK(door_read_contract(text, length, &contract) == DOOR_READ_OK);
    CHECK(contract == LIA_DOOR_CONTRACT_WIRES);
    /* A server of before publishes none: the first form. */
    length = variant("config", ",\"external_access_audio_direct_contract\":2", "");
    CHECK(door_read_contract(text, length, &contract) == DOOR_READ_OK && contract == 1);
    length = variant("config", "\"external_access_audio_direct_contract\":2",
                     "\"external_access_audio_direct_contract\":\"2\"");
    CHECK(door_read_contract(text, length, &contract) == DOOR_READ_MALFORMED);
    length = variant("config", "\"external_access_audio_direct_contract\":2",
                     "\"external_access_audio_direct_contract\":0");
    CHECK(door_read_contract(text, length, &contract) == DOOR_READ_MALFORMED);
    /* Not LIA's page (a portal of the network): no contract read from it. */
    const char *no_features = "{\"sse\":{}}";
    CHECK(door_read_contract(no_features, strlen(no_features), &contract) ==
          DOOR_READ_MALFORMED);
    CHECK(door_read_contract("<html>", 6, &contract) == DOOR_READ_MALFORMED);
}

static void an_opening_body_declares_the_wires_the_device_speaks(void)
{
    const char *const wires[] = {"fishaudio-agent", "gemini-live"};
    CHECK(door_start_body_wires(body, sizeof(body), wires, 2, ""));
    CHECK(strcmp(body, "{\"wires\":[\"fishaudio-agent\",\"gemini-live\"]}") == 0);
    CHECK(door_start_body_wires(body, sizeof(body), wires, 2, "Cuisine"));
    CHECK(strcmp(body, "{\"wires\":[\"fishaudio-agent\",\"gemini-live\"],"
                       "\"discussion\":\"Cuisine\",\"create\":true}") == 0);
    /* A list the door would refuse is not sent. */
    const char *const twice[] = {"gemini-live", "gemini-live"};
    CHECK(!door_start_body_wires(body, sizeof(body), twice, 2, NULL));
    const char *const odd[][1] = {{"Gemini Live"}, {"-gemini"}, {"gemini-"}, {""}};
    for (size_t i = 0; i < sizeof(odd) / sizeof(odd[0]); i++) {
        CHECK(!door_start_body_wires(body, sizeof(body), odd[i], 1, NULL));
    }
    CHECK(!door_start_body_wires(body, sizeof(body), wires, 0, NULL));
    static char names[LIA_DEVICE_WIRES_MAX + 1][8];
    const char *many[LIA_DEVICE_WIRES_MAX + 1];
    for (size_t i = 0; i < LIA_DEVICE_WIRES_MAX + 1; i++) {
        snprintf(names[i], sizeof(names[i]), "w%zu", i);
        many[i] = names[i];
    }
    CHECK(door_start_body_wires(body, sizeof(body), many, LIA_DEVICE_WIRES_MAX, NULL));
    CHECK(!door_start_body_wires(body, sizeof(body), many, LIA_DEVICE_WIRES_MAX + 1, NULL));
    CHECK(!door_start_body_wires(body, 12, wires, 2, NULL));
}

static void an_opening_body_names_its_discussion_only_when_there_is_one(void)
{
    CHECK(door_start_body(body, sizeof(body), "fishaudio", ""));
    CHECK(strcmp(body, "{\"provider\":\"fishaudio\"}") == 0);
    CHECK(door_start_body(body, sizeof(body), "fishaudio", NULL));
    CHECK(strcmp(body, "{\"provider\":\"fishaudio\"}") == 0);
    CHECK(door_start_body(body, sizeof(body), "fishaudio", "Cuisine \"bas\""));
    CHECK(strcmp(body, "{\"provider\":\"fishaudio\",\"discussion\":\"Cuisine \\\"bas\\\"\","
                       "\"create\":true}") == 0);
    CHECK(!door_start_body(body, sizeof(body), "", NULL));
    CHECK(!door_start_body(body, 10, "fishaudio", NULL));
}

static void a_lookup_body_carries_the_arguments_the_voice_filled(void)
{
    CHECK(door_tool_body(body, sizeof(body), "get_events_tool", "{\"day\": \"tomorrow\"}"));
    CHECK(strcmp(body,
                 "{\"name\":\"get_events_tool\",\"arguments\":{\"day\": \"tomorrow\"}}") == 0);
    CHECK(door_tool_body(body, sizeof(body), "get_weather_tool", NULL));
    CHECK(strcmp(body, "{\"name\":\"get_weather_tool\",\"arguments\":{}}") == 0);
    CHECK(door_tool_body(body, sizeof(body), "get_weather_tool", "  "));
    CHECK(strcmp(body, "{\"name\":\"get_weather_tool\",\"arguments\":{}}") == 0);
    /* Arguments that are not one JSON object, or a name the door refuses: nothing is sent. */
    CHECK(!door_tool_body(body, sizeof(body), "get_events_tool", "[1]"));
    CHECK(!door_tool_body(body, sizeof(body), "get_events_tool", "{\"day\":"));
    CHECK(!door_tool_body(body, sizeof(body), "get_events_tool", "{} {}"));
    CHECK(!door_tool_body(body, sizeof(body), "", NULL));
    char name[LIA_TOOL_NAME_MAX + 2];
    memset(name, 'n', sizeof(name) - 1);
    name[sizeof(name) - 1] = '\0';
    CHECK(!door_tool_body(body, sizeof(body), name, NULL));
    name[LIA_TOOL_NAME_MAX] = '\0';
    CHECK(door_tool_body(body, sizeof(body), name, NULL));
}

static void a_turn_body_keeps_what_lia_keeps(void)
{
    CHECK(door_turn_body(body, sizeof(body), "Qu'ai-je demain ?", "Deux rendez-vous.", 4000));
    CHECK(strcmp(body, "{\"user_text\":\"Qu'ai-je demain ?\","
                       "\"assistant_text\":\"Deux rendez-vous.\"}") == 0);
    CHECK(door_turn_body(body, sizeof(body), NULL, "Bonjour.", 4000));
    CHECK(strcmp(body, "{\"user_text\":null,\"assistant_text\":\"Bonjour.\"}") == 0);
    CHECK(door_turn_body(body, sizeof(body), "\xc3\xa9t\xc3\xa9 long", NULL, 3));
    CHECK(strcmp(body, "{\"user_text\":\"\xc3\xa9t\xc3\xa9\",\"assistant_text\":null}") == 0);
    /* Nothing heard on either side: no turn. */
    CHECK(!door_turn_body(body, sizeof(body), NULL, NULL, 4000));
    CHECK(!door_turn_body(body, sizeof(body), "", "", 4000));
}

static void the_largest_turn_always_fits_a_request(void)
{
    /* Two texts as long as a turn keeps, every byte escaped as \u00XX: the worst case. */
    static char worst[LIA_TURN_TEXT_MAX_BYTES];
    memset(worst, '\x01', sizeof(worst) - 1);
    worst[sizeof(worst) - 1] = '\0';
    static char request[LIA_REQUEST_MAX];
    CHECK(door_turn_body(request, sizeof(request), worst, worst, 0));
    json_value_t doc;
    CHECK(json_read_document(request, strlen(request), &doc));
}

static void an_end_body_sends_only_what_the_door_takes(void)
{
    CHECK(door_end_body(body, sizeof(body), LIA_OUTCOME_ENDED, NULL, NULL));
    CHECK(strcmp(body, "{\"outcome\":\"ended\"}") == 0);
    CHECK(door_end_body(body, sizeof(body), LIA_OUTCOME_PROVIDER_CLOSED, "close 1000", "conv_A-1"));
    CHECK(strcmp(body, "{\"outcome\":\"provider_closed\",\"detail\":\"close 1000\","
                       "\"provider_conversation_id\":\"conv_A-1\"}") == 0);
    /* An id the door would not match is left out; a long detail is cut to what it keeps. */
    CHECK(door_end_body(body, sizeof(body), LIA_OUTCOME_ERROR, NULL, "a b"));
    CHECK(strcmp(body, "{\"outcome\":\"error\"}") == 0);
    char detail[LIA_END_DETAIL_MAX + 50];
    memset(detail, 'd', sizeof(detail) - 1);
    detail[sizeof(detail) - 1] = '\0';
    CHECK(door_end_body(body, sizeof(body), LIA_OUTCOME_ERROR, detail, NULL));
    json_value_t doc;
    CHECK(json_read_document(body, strlen(body), &doc));
    json_value_t written = json_read_member(&doc, "detail");
    char back[LIA_END_DETAIL_MAX + 50];
    size_t kept = 0;
    CHECK(json_read_string(&written, back, sizeof(back), &kept) && kept == LIA_END_DETAIL_MAX);
    const lia_outcome_t outcomes[] = {LIA_OUTCOME_IDLE_TIMEOUT, LIA_OUTCOME_EXPIRED,
                                      LIA_OUTCOME_SUPERSEDED, LIA_OUTCOME_BUDGET_REACHED,
                                      LIA_OUTCOME_RESUMPTION_FAILED};
    const char *words[] = {"idle_timeout", "expired", "superseded", "budget_reached",
                           "resumption_failed"};
    for (size_t i = 0; i < sizeof(outcomes) / sizeof(outcomes[0]); i++) {
        char expected[64];
        snprintf(expected, sizeof(expected), "{\"outcome\":\"%s\"}", words[i]);
        CHECK(door_end_body(body, sizeof(body), outcomes[i], NULL, NULL));
        CHECK(strcmp(body, expected) == 0);
    }
    CHECK(!door_end_body(body, sizeof(body), (lia_outcome_t)99, NULL, NULL));
}

static void a_lookup_stops_waiting_before_the_agent_does(void)
{
    CHECK(door_tool_deadline_ms(25) == 25000 - LIA_TOOL_DEADLINE_MARGIN_MS);
    CHECK(door_tool_deadline_ms(15) == 15000 - LIA_TOOL_DEADLINE_MARGIN_MS);
    /* An agent that waits barely longer than the margin: half its wait. */
    CHECK(door_tool_deadline_ms(3) == 1500);
    CHECK(door_tool_deadline_ms(2) == 1000);
    /* No wait named: the default one. */
    CHECK(door_tool_deadline_ms(0) == door_tool_deadline_ms(LIA_TOOL_DEFAULT_WAIT_S));
}

static void an_id_is_safe_in_a_path_or_refused(void)
{
    CHECK(door_safe_id("0123456789abcdef0123456789abcdef", LIA_SESSION_ID_MAX));
    CHECK(door_safe_id("conv_A-1", LIA_CONVERSATION_ID_MAX));
    const char *refused[] = {"", "a/b", "..", "a b", "a?b", "a%2f", "caf\xc3\xa9"};
    for (size_t i = 0; i < sizeof(refused) / sizeof(refused[0]); i++) {
        CHECK(!door_safe_id(refused[i], LIA_SESSION_ID_MAX));
    }
    CHECK(!door_safe_id(NULL, LIA_SESSION_ID_MAX));
    CHECK(door_safe_id("abc", 3) && !door_safe_id("abcd", 3));
}

/* LIA's word that it no longer holds the session, and nothing else: an expired cap, a refusal of
 * another kind, a call that never reached LIA say nothing of the session being gone. */
static void only_lia_s_word_says_a_session_is_gone(void)
{
    CHECK(door_session_gone("session_not_found"));
    const char *other[] = {"", "session_expired", "mint_rate_limited", "session_not_found_x",
                           "Session_not_found", "credential_invalid"};
    for (size_t i = 0; i < sizeof(other) / sizeof(other[0]); i++) {
        CHECK(!door_session_gone(other[i]));
    }
    CHECK(!door_session_gone(NULL));
}

static void a_call_comes_to_what_its_answer_says(void)
{
    /* Read whole, and signed by LIA. */
    CHECK(door_call_status(DOOR_EXCHANGE_ANSWERED, 200, true) == LIA_CALL_DONE);
    CHECK(door_call_status(DOOR_EXCHANGE_ANSWERED, 201, true) == LIA_CALL_DONE);
    CHECK(door_call_status(DOOR_EXCHANGE_ANSWERED, 204, true) == LIA_CALL_DONE);
    CHECK(door_call_status(DOOR_EXCHANGE_ANSWERED, 299, true) == LIA_CALL_DONE);
    /* A success nobody signed is a portal's or a proxy's, not the door's. */
    CHECK(door_call_status(DOOR_EXCHANGE_ANSWERED, 200, false) == LIA_CALL_UNREADABLE);
    /* A refusal is one whoever wrote it: LIA, or what stands before it. */
    CHECK(door_call_status(DOOR_EXCHANGE_ANSWERED, 409, true) == LIA_CALL_REFUSED);
    CHECK(door_call_status(DOOR_EXCHANGE_ANSWERED, 404, false) == LIA_CALL_REFUSED);
    CHECK(door_call_status(DOOR_EXCHANGE_ANSWERED, 300, true) == LIA_CALL_REFUSED);
    CHECK(door_call_status(DOOR_EXCHANGE_ANSWERED, 199, true) == LIA_CALL_REFUSED);
    /* An answer longer than the device keeps is read by nobody; nothing came is nobody's. */
    CHECK(door_call_status(DOOR_EXCHANGE_TOO_LONG, 200, true) == LIA_CALL_UNREADABLE);
    CHECK(door_call_status(DOOR_EXCHANGE_FAILED, 0, false) == LIA_CALL_UNREACHABLE);
    CHECK(door_call_status(DOOR_EXCHANGE_FAILED, 200, true) == LIA_CALL_UNREACHABLE);
}

/* Read in the device's log, 2026-12-22: « end: refused, status -1, 0 bytes, 10006 ms (ESP_OK) ».
 * The end's answer never came (its deadline), the connection still said the exchange had gone
 * through, and the end counted as answered: the session's id was forgotten while LIA held the
 * session, and every opening after it was refused as « already talking ». */
static void an_exchange_that_read_no_status_reached_nobody(void)
{
    CHECK(door_call_status(DOOR_EXCHANGE_ANSWERED, -1, false) == LIA_CALL_UNREACHABLE);
    CHECK(door_call_status(DOOR_EXCHANGE_ANSWERED, -1, true) == LIA_CALL_UNREACHABLE);
    CHECK(door_call_status(DOOR_EXCHANGE_ANSWERED, 0, true) == LIA_CALL_UNREACHABLE);
    /* What no server answers with is no answer: the lowest and the highest status there is. */
    CHECK(door_call_status(DOOR_EXCHANGE_ANSWERED, 99, true) == LIA_CALL_UNREACHABLE);
    CHECK(door_call_status(DOOR_EXCHANGE_ANSWERED, 100, true) == LIA_CALL_REFUSED);
    CHECK(door_call_status(DOOR_EXCHANGE_ANSWERED, 599, true) == LIA_CALL_REFUSED);
    CHECK(door_call_status(DOOR_EXCHANGE_ANSWERED, 600, true) == LIA_CALL_UNREACHABLE);
    /* A request that was too long to be written left the device for nobody either. */
    CHECK(door_call_status(DOOR_EXCHANGE_TOO_LONG, 0, false) == LIA_CALL_UNREACHABLE);
    CHECK(door_call_status(DOOR_EXCHANGE_TOO_LONG, -1, true) == LIA_CALL_UNREACHABLE);
}

int main(void)
{
    RUN(a_call_comes_to_what_its_answer_says);
    RUN(an_exchange_that_read_no_status_reached_nobody);
    RUN(an_opening_is_read_whole);
    RUN(a_provider_that_names_no_wait_gets_the_default);
    RUN(an_opening_that_is_not_the_doors_is_refused);
    RUN(a_value_longer_than_the_device_keeps_is_refused);
    RUN(a_lookup_answer_is_read_with_its_activity);
    RUN(a_lookup_text_longer_than_the_device_keeps_is_refused);
    RUN(an_extension_and_an_end_are_read);
    RUN(an_opening_names_its_wire_its_setup_and_the_persons_meter);
    RUN(each_wire_opens_with_what_it_needs);
    RUN(an_older_servers_opening_names_its_wire_by_its_provider);
    RUN(a_meter_the_device_cannot_read_is_left_out_never_guessed);
    RUN(a_fresh_credential_is_read_whole);
    RUN(an_end_carries_the_vendors_own_bill_when_it_has_one);
    RUN(the_contract_is_read_from_lias_features);
    RUN(an_opening_body_declares_the_wires_the_device_speaks);
    RUN(an_opening_body_names_its_discussion_only_when_there_is_one);
    RUN(a_lookup_body_carries_the_arguments_the_voice_filled);
    RUN(a_turn_body_keeps_what_lia_keeps);
    RUN(the_largest_turn_always_fits_a_request);
    RUN(an_end_body_sends_only_what_the_door_takes);
    RUN(a_lookup_stops_waiting_before_the_agent_does);
    RUN(an_id_is_safe_in_a_path_or_refused);
    RUN(only_lia_s_word_says_a_session_is_gone);
    return test_summary("door");
}
