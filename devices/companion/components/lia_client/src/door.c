/* lia_client - the Live door's words (see door.h). */
#include "lia_client/door.h"

#include <string.h>

#include "json_lite/json_read.h"
#include "json_lite/json_write.h"

/** The door's words for why a session ended, in the order of lia_outcome_t. */
static const char *const OUTCOME_WORDS[] = {
    "ended", "idle_timeout", "expired", "provider_closed", "error", "superseded", "budget_reached",
    "resumption_failed",
};
_Static_assert(sizeof(OUTCOME_WORDS) / sizeof(OUTCOME_WORDS[0]) ==
                   (size_t)LIA_OUTCOME_RESUMPTION_FAILED + 1,
               "a word for every outcome, in its order");

/** The largest duration or count an answer of the door may carry. */
#define NUMBER_MAX INT32_MAX

/* --- Reading ------------------------------------------------------------------------------ */

/* The string member `name`: MALFORMED when absent or not a string, TOO_LONG when it does not
 * fit in `max` bytes with its terminator. */
static door_read_t read_string(const json_value_t *object, const char *name, char *out,
                               size_t max)
{
    out[0] = '\0';
    const json_value_t value = json_read_member(object, name);
    size_t needed = 0;
    if (!json_read_string_length(&value, &needed)) {
        return DOOR_READ_MALFORMED;
    }
    if (needed + 1 > max) {
        return DOOR_READ_TOO_LONG;
    }
    return json_read_string(&value, out, max, NULL) ? DOOR_READ_OK : DOOR_READ_MALFORMED;
}

/* The integer member `name`, within [0, max]. */
static door_read_t read_count(const json_value_t *object, const char *name, uint32_t *out)
{
    const json_value_t value = json_read_member(object, name);
    int64_t number = 0;
    if (!json_read_int(&value, 0, NUMBER_MAX, &number)) {
        return DOOR_READ_MALFORMED;
    }
    *out = (uint32_t)number;
    return DOOR_READ_OK;
}

/* A JSON object document, or nothing. */
static bool object_document(const char *body, size_t len, json_value_t *doc)
{
    return body != NULL && json_read_document(body, len, doc) && doc->kind == JSON_OBJECT;
}

/* --- The person's meter: read when it can price, left out otherwise (never guessed) ---------- */

/* A figure the meter may believe: finite, from 0 to LIA_METER_FIGURE_MAX. */
static bool read_figure(const json_value_t *object, const char *name, double *out)
{
    const json_value_t value = json_read_member(object, name);
    return json_read_number(&value, 0.0, LIA_METER_FIGURE_MAX, out);
}

/* A price the tariff may leave out (absent or null): true when absent or read, `*has` saying
 * which; false for a value that is not a price. */
static bool read_optional_figure(const json_value_t *object, const char *name, bool *has,
                                 double *out)
{
    const json_value_t value = json_read_member(object, name);
    *has = false;
    if (value.kind == JSON_ABSENT || value.kind == JSON_NULL) {
        return true;
    }
    *has = json_read_number(&value, 0.0, LIA_METER_FIGURE_MAX, out);
    return *has;
}

static bool read_price_unit(const json_value_t *rates, lia_price_unit_t *out)
{
    static const struct {
        const char *word;
        lia_price_unit_t unit;
    } UNITS[] = {
        {"per_1m_tokens", LIA_PRICE_PER_1M_TOKENS},
        {"per_audio_minute", LIA_PRICE_PER_AUDIO_MINUTE},
        {"per_audio_hour", LIA_PRICE_PER_AUDIO_HOUR},
    };
    char word[LIA_WORD_MAX];
    if (read_string(rates, "pricing_unit", word, sizeof(word)) != DOOR_READ_OK) {
        return false;
    }
    for (size_t i = 0; i < sizeof(UNITS) / sizeof(UNITS[0]); i++) {
        if (strcmp(word, UNITS[i].word) == 0) {
            *out = UNITS[i].unit;
            return true;
        }
    }
    return false; /* a unit the device cannot count */
}

/* The tariff whole, or false: a tariff read in part would price in part. */
static bool read_rates(const json_value_t *rates, lia_rates_t *out)
{
    memset(out, 0, sizeof(*out));
    return rates->kind == JSON_OBJECT && read_price_unit(rates, &out->unit) &&
           read_figure(rates, "input_unit_price", &out->input) &&
           read_figure(rates, "output_unit_price", &out->output) &&
           read_optional_figure(rates, "audio_input_unit_price", &out->has_audio_input,
                                &out->audio_input) &&
           read_optional_figure(rates, "audio_output_unit_price", &out->has_audio_output,
                                &out->audio_output) &&
           read_optional_figure(rates, "cached_input_unit_price", &out->has_cached_input,
                                &out->cached_input) &&
           read_figure(rates, "usd_eur_rate", &out->usd_eur) && out->usd_eur > 0;
}

/* The wire of an answer that names none: a server of the first contract opens a device on Fish
 * Audio's agent alone. */
static bool legacy_wire(const lia_session_t *session, char *out, size_t max)
{
    static const char FISH_AGENT[] = "fishaudio-agent";
    if (strcmp(session->provider, "fishaudio") != 0 ||
        strcmp(session->audio_transport, "webrtc") != 0 || max < sizeof(FISH_AGENT)) {
        return false;
    }
    memcpy(out, FISH_AGENT, sizeof(FISH_AGENT));
    return true;
}

#define READ(step)                                                                             \
    do {                                                                                       \
        const door_read_t read_result = (step);                                                \
        if (read_result != DOOR_READ_OK) {                                                     \
            return read_result;                                                                \
        }                                                                                      \
    } while (0)

door_read_t door_read_start(const char *body, size_t len, lia_session_t *out)
{
    memset(out, 0, sizeof(*out));
    json_value_t doc;
    if (!object_document(body, len, &doc)) {
        return DOOR_READ_MALFORMED;
    }
    READ(read_string(&doc, "session_id", out->session_id, sizeof(out->session_id)));
    if (!door_safe_id(out->session_id, LIA_SESSION_ID_MAX)) {
        return DOOR_READ_MALFORMED;
    }
    READ(read_string(&doc, "provider", out->provider, sizeof(out->provider)));
    READ(read_string(&doc, "connection", out->connection, sizeof(out->connection)));
    READ(read_string(&doc, "audio_transport", out->audio_transport,
                     sizeof(out->audio_transport)));
    READ(read_string(&doc, "credential", out->credential, sizeof(out->credential)));
    READ(read_count(&doc, "connect_within_seconds", &out->connect_within_s));
    READ(read_count(&doc, "expires_in_seconds", &out->expires_in_s));
    READ(read_count(&doc, "session_max_minutes", &out->session_max_minutes));
    READ(read_count(&doc, "extension_minutes", &out->extension_minutes));
    READ(read_count(&doc, "extension_prompt_seconds", &out->extension_prompt_s));
    READ(read_count(&doc, "turn_text_max_chars", &out->turn_text_max_chars));
    READ(read_string(&doc, "lookup_failed_line", out->lookup_failed_line,
                     sizeof(out->lookup_failed_line)));
    const json_value_t wire = json_read_member(&doc, "wire");
    if (wire.kind == JSON_ABSENT) {
        if (!legacy_wire(out, out->wire, sizeof(out->wire))) {
            return DOOR_READ_MALFORMED;
        }
    } else {
        READ(read_string(&doc, "wire", out->wire, sizeof(out->wire)));
    }
    const json_value_t setup = json_read_member(&doc, "setup");
    if (setup.kind != JSON_OBJECT) {
        return DOOR_READ_MALFORMED;
    }
    /* Kept raw: a wire sends it as LIA rendered it (its escapes, its order). */
    out->setup = setup.at;
    out->setup_len = setup.len;
    /* The agent's wait, as the provider declares it (Fish Audio); none: the default. */
    const json_value_t wait = json_read_member(&setup, "client_tool_timeout_seconds");
    int64_t seconds = 0;
    out->tool_wait_s = json_read_int(&wait, 1, LIA_TOOL_WAIT_MAX_S, &seconds)
                           ? (uint32_t)seconds
                           : LIA_TOOL_DEFAULT_WAIT_S;
    const json_value_t rates = json_read_member(&doc, "rates");
    out->has_rates = read_rates(&rates, &out->rates);
    out->has_budget = read_figure(&doc, "session_budget_eur", &out->budget_eur) &&
                      out->budget_eur > 0;
    return DOOR_READ_OK;
}

door_read_t door_read_tool(const char *body, size_t len, lia_tool_answer_t *out)
{
    memset(out, 0, sizeof(*out));
    json_value_t doc;
    if (!object_document(body, len, &doc)) {
        return DOOR_READ_MALFORMED;
    }
    READ(read_string(&doc, "text", out->text, sizeof(out->text)));
    const json_value_t ok = json_read_member(&doc, "ok");
    if (!json_read_bool(&ok, &out->ok)) {
        return DOOR_READ_MALFORMED;
    }
    const json_value_t activity = json_read_member(&doc, "activity");
    if (activity.kind == JSON_ABSENT || activity.kind == JSON_NULL) {
        return DOOR_READ_OK;
    }
    if (activity.kind != JSON_OBJECT) {
        return DOOR_READ_MALFORMED;
    }
    READ(read_string(&activity, "family", out->family, sizeof(out->family)));
    const json_value_t outcome = json_read_member(&activity, "outcome");
    if (outcome.kind == JSON_STRING) {
        READ(read_string(&activity, "outcome", out->outcome, sizeof(out->outcome)));
    } else if (outcome.kind != JSON_NULL && outcome.kind != JSON_ABSENT) {
        return DOOR_READ_MALFORMED;
    }
    out->has_activity = true;
    return DOOR_READ_OK;
}

door_read_t door_read_extend(const char *body, size_t len, lia_extend_answer_t *out)
{
    memset(out, 0, sizeof(*out));
    json_value_t doc;
    if (!object_document(body, len, &doc)) {
        return DOOR_READ_MALFORMED;
    }
    READ(read_count(&doc, "expires_in_seconds", &out->expires_in_s));
    const json_value_t credential = json_read_member(&doc, "credential");
    if (credential.kind == JSON_ABSENT || credential.kind == JSON_NULL) {
        return DOOR_READ_OK;
    }
    if (credential.kind != JSON_OBJECT) {
        return DOOR_READ_MALFORMED;
    }
    READ(read_string(&credential, "credential", out->credential, sizeof(out->credential)));
    READ(read_count(&credential, "connect_within_seconds", &out->connect_within_s));
    out->has_credential = true;
    return DOOR_READ_OK;
}

door_read_t door_read_credential(const char *body, size_t len, lia_credential_t *out)
{
    memset(out, 0, sizeof(*out));
    json_value_t doc;
    if (!object_document(body, len, &doc)) {
        return DOOR_READ_MALFORMED;
    }
    READ(read_string(&doc, "credential", out->credential, sizeof(out->credential)));
    return read_count(&doc, "connect_within_seconds", &out->connect_within_s);
}

/* The figures of a vendor's bill the device reads; each one it cannot is left out. */
static void read_bill(const json_value_t *bill, lia_vendor_bill_t *out)
{
    memset(out, 0, sizeof(*out));
    if (bill->kind != JSON_OBJECT) {
        return;
    }
    out->has_cost_usd = read_figure(bill, "cost_usd", &out->cost_usd);
    const json_value_t credits = json_read_member(bill, "credits");
    out->has_credits = json_read_int(&credits, 0, INT64_MAX, &out->credits);
}

door_read_t door_read_end(const char *body, size_t len, lia_end_answer_t *out)
{
    memset(out, 0, sizeof(*out));
    json_value_t doc;
    if (!object_document(body, len, &doc)) {
        return DOOR_READ_MALFORMED;
    }
    const json_value_t relay = json_read_member(&doc, "relay");
    if (relay.kind == JSON_STRING) {
        READ(read_string(&doc, "relay", out->relay, sizeof(out->relay)));
    } else if (relay.kind != JSON_NULL && relay.kind != JSON_ABSENT) {
        return DOOR_READ_MALFORMED;
    }
    READ(read_count(&doc, "duration_seconds", &out->duration_s));
    const json_value_t bill = json_read_member(&doc, "vendor_bill");
    read_bill(&bill, &out->bill);
    out->has_bill = out->bill.has_cost_usd || out->bill.has_credits;
    return DOOR_READ_OK;
}

door_read_t door_read_contract(const char *body, size_t len, int *contract)
{
    json_value_t doc;
    if (!object_document(body, len, &doc)) {
        return DOOR_READ_MALFORMED;
    }
    const json_value_t features = json_read_member(&doc, "features");
    if (features.kind != JSON_OBJECT) {
        return DOOR_READ_MALFORMED; /* not LIA's configuration */
    }
    const json_value_t value = json_read_member(&features, "external_access_audio_direct_contract");
    if (value.kind == JSON_ABSENT) {
        *contract = 1; /* a server of before */
        return DOOR_READ_OK;
    }
    int64_t number = 0;
    if (!json_read_int(&value, 1, LIA_DOOR_CONTRACT_MAX, &number)) {
        return DOOR_READ_MALFORMED;
    }
    *contract = (int)number;
    return DOOR_READ_OK;
}

/* --- Bodies ------------------------------------------------------------------------------- */

/* The characters of a UTF-8 text: its bytes that do not continue a character. */
static size_t characters(const char *text)
{
    size_t count = 0;
    for (const unsigned char *p = (const unsigned char *)text; *p != '\0'; p++) {
        count += (*p & 0xC0) != 0x80;
    }
    return count;
}

static bool blank(const char *text)
{
    if (text == NULL) {
        return true;
    }
    for (; *text != '\0'; text++) {
        if (*text != ' ' && *text != '\t' && *text != '\n' && *text != '\r') {
            return false;
        }
    }
    return true;
}

static bool named(const char *discussion)
{
    return discussion != NULL && discussion[0] != '\0';
}

/* Another name would be another discussion: a name too long is never cut. */
static bool discussion_fits(const char *discussion)
{
    return !named(discussion) || characters(discussion) <= LIA_DISCUSSION_MAX;
}

/* The discussion the person named for the device, made on first use; nothing when none. */
static void write_discussion(json_writer_t *w, const char *discussion)
{
    if (named(discussion)) {
        json_write_raw(w, ",\"discussion\":");
        json_write_string(w, discussion, 0);
        json_write_raw(w, ",\"create\":true");
    }
}

/* A wire's name as LIA declares them: lowercase letters and digits, dashes inside. */
static bool wire_name(const char *name)
{
    const size_t length = name != NULL ? strlen(name) : 0;
    if (length == 0 || length >= LIA_WORD_MAX || name[0] == '-' || name[length - 1] == '-') {
        return false;
    }
    for (const char *p = name; *p != '\0'; p++) {
        if (!((*p >= 'a' && *p <= 'z') || (*p >= '0' && *p <= '9') || *p == '-')) {
            return false;
        }
    }
    return true;
}

bool door_start_body(char *out, size_t max, const char *provider, const char *discussion)
{
    if (blank(provider) || strlen(provider) >= LIA_WORD_MAX || !discussion_fits(discussion)) {
        return false;
    }
    json_writer_t w;
    json_write_begin(&w, out, max);
    json_write_raw(&w, "{\"provider\":");
    json_write_string(&w, provider, 0);
    write_discussion(&w, discussion);
    json_write_raw(&w, "}");
    return json_write_end(&w);
}

bool door_start_body_wires(char *out, size_t max, const char *const *wires, size_t count,
                           const char *discussion)
{
    if (wires == NULL || count == 0 || count > LIA_DEVICE_WIRES_MAX ||
        !discussion_fits(discussion)) {
        return false;
    }
    for (size_t i = 0; i < count; i++) {
        if (!wire_name(wires[i])) {
            return false;
        }
        for (size_t j = 0; j < i; j++) {
            if (strcmp(wires[i], wires[j]) == 0) {
                return false; /* the door takes each once */
            }
        }
    }
    json_writer_t w;
    json_write_begin(&w, out, max);
    json_write_raw(&w, "{\"wires\":[");
    for (size_t i = 0; i < count; i++) {
        json_write_raw(&w, i == 0 ? "" : ",");
        json_write_string(&w, wires[i], 0);
    }
    json_write_raw(&w, "]");
    write_discussion(&w, discussion);
    json_write_raw(&w, "}");
    return json_write_end(&w);
}

bool door_tool_body(char *out, size_t max, const char *name, const char *args_json)
{
    if (blank(name) || strlen(name) > LIA_TOOL_NAME_MAX) {
        return false;
    }
    json_value_t args = {JSON_OBJECT, "{}", 2};
    if (!blank(args_json)) {
        if (!json_read_document(args_json, strlen(args_json), &args) || args.kind != JSON_OBJECT) {
            return false;
        }
    }
    json_writer_t w;
    json_write_begin(&w, out, max);
    json_write_raw(&w, "{\"name\":");
    json_write_string(&w, name, 0);
    json_write_raw(&w, ",\"arguments\":");
    json_write_rawn(&w, args.at, args.len);
    json_write_raw(&w, "}");
    return json_write_end(&w);
}

bool door_turn_body(char *out, size_t max, const char *user_text, const char *assistant_text,
                    uint32_t max_chars)
{
    const char *user = (user_text != NULL && user_text[0] != '\0') ? user_text : NULL;
    const char *assistant =
        (assistant_text != NULL && assistant_text[0] != '\0') ? assistant_text : NULL;
    if (user == NULL && assistant == NULL) {
        return false; /* nothing heard on either side: no turn */
    }
    json_writer_t w;
    json_write_begin(&w, out, max);
    json_write_raw(&w, "{\"user_text\":");
    json_write_string(&w, user, max_chars);
    json_write_raw(&w, ",\"assistant_text\":");
    json_write_string(&w, assistant, max_chars);
    json_write_raw(&w, "}");
    return json_write_end(&w);
}

bool door_end_body(char *out, size_t max, lia_outcome_t outcome, const char *detail,
                   const char *provider_conversation_id)
{
    if ((size_t)outcome >= sizeof(OUTCOME_WORDS) / sizeof(OUTCOME_WORDS[0])) {
        return false;
    }
    json_writer_t w;
    json_write_begin(&w, out, max);
    json_write_raw(&w, "{\"outcome\":");
    json_write_string(&w, OUTCOME_WORDS[outcome], 0);
    if (detail != NULL && detail[0] != '\0') {
        json_write_raw(&w, ",\"detail\":");
        json_write_string(&w, detail, LIA_END_DETAIL_MAX);
    }
    if (door_safe_id(provider_conversation_id, LIA_CONVERSATION_ID_MAX)) {
        json_write_raw(&w, ",\"provider_conversation_id\":");
        json_write_string(&w, provider_conversation_id, 0);
    }
    json_write_raw(&w, "}");
    return json_write_end(&w);
}

/* --- Rules -------------------------------------------------------------------------------- */

/** The statuses HTTP has: an exchange that read none of them read no answer. */
#define HTTP_STATUS_FIRST 100
#define HTTP_STATUS_LAST 599

lia_status_t door_call_status(door_exchange_t exchange, int http_status, bool lia_signed)
{
    const bool answered = http_status >= HTTP_STATUS_FIRST && http_status <= HTTP_STATUS_LAST;
    if (exchange == DOOR_EXCHANGE_FAILED || !answered) {
        return LIA_CALL_UNREACHABLE;
    }
    if (exchange == DOOR_EXCHANGE_TOO_LONG) {
        return LIA_CALL_UNREADABLE;
    }
    if (http_status < 200 || http_status > 299) {
        return LIA_CALL_REFUSED;
    }
    /* A success the door did not sign (a portal of the network, a proxy): not its answer. */
    return lia_signed ? LIA_CALL_DONE : LIA_CALL_UNREADABLE;
}

uint32_t door_tool_deadline_ms(uint32_t agent_wait_s)
{
    if (agent_wait_s == 0 || agent_wait_s > LIA_TOOL_WAIT_MAX_S) {
        agent_wait_s = LIA_TOOL_DEFAULT_WAIT_S;
    }
    const uint32_t wait_ms = agent_wait_s * 1000u;
    return wait_ms > 2u * LIA_TOOL_DEADLINE_MARGIN_MS ? wait_ms - LIA_TOOL_DEADLINE_MARGIN_MS
                                                      : wait_ms / 2u;
}

bool door_safe_id(const char *id, size_t max)
{
    if (id == NULL || id[0] == '\0') {
        return false;
    }
    size_t length = 0;
    for (const char *p = id; *p != '\0'; p++, length++) {
        const char ch = *p;
        const bool allowed = (ch >= 'a' && ch <= 'z') || (ch >= 'A' && ch <= 'Z') ||
                             (ch >= '0' && ch <= '9') || ch == '_' || ch == '-';
        if (!allowed || length >= max) {
            return false;
        }
    }
    return true;
}

bool door_session_gone(const char *code)
{
    return code != NULL && strcmp(code, "session_not_found") == 0;
}
