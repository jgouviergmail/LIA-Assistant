/* sources: components/companion_app/src components/lia_client/src components/json_lite/src */
/* sources: components/eyes_core/src components/texts/src */
/* sources: components/voice_link/src */
/* The door's refusals sorted into the device's notices: by code first, by status otherwise. */
#include <stddef.h>

#include "companion_app/refusals.h"
#include "test.h"

static void lia_unreachable_says_so(void)
{
    CHECK(refusal_notice(false, 0, NULL) == NOTICE_UNREACHABLE);
    /* Whatever an unanswered call carries, it was not LIA's word. */
    CHECK(refusal_notice(false, 403, "external_access_key_refused") == NOTICE_UNREACHABLE);
}

static void each_code_its_family(void)
{
    const struct {
        const char *code;
        notice_t notice;
    } codes[] = {
        {"external_access_key_refused", NOTICE_KEY_REFUSED},
        {"external_access_key_unknown", NOTICE_KEY_REFUSED},
        {"external_access_disabled", NOTICE_KEY_REFUSED},
        {"external_access_capability_closed", NOTICE_KEY_REFUSED},
        {"connector_missing", NOTICE_NOT_CONNECTED},
        {"session_in_progress", NOTICE_BUSY},
        /* The last session still closes its books at LIA's: no other conversation is under way
         * (domains/live/errors.py), the door is to be asked again. */
        {"session_closing", NOTICE_FINISHING},
        {"phone_call_in_progress", NOTICE_ON_THE_PHONE},
        {"instance_busy", NOTICE_BUSY},
        {"external_access_admission_unavailable", NOTICE_BUSY},
        {"mint_rate_limited", NOTICE_TOO_SOON},
        {"external_access_rate_limited", NOTICE_TOO_SOON},
        {"agent_unpublished", NOTICE_AGENT_UNSET},
        {"agent_draft_pending", NOTICE_AGENT_UNSET},
        {"provider_refused", NOTICE_AGENT_UNSET},
        {"model_unpriced", NOTICE_AGENT_UNSET},
        {"voice_unknown", NOTICE_AGENT_UNSET},
        {"mode_unsupported", NOTICE_MODEL_UNSUPPORTED},
        {"device_wire_unsupported", NOTICE_MODEL_UNSUPPORTED},
        {"credential_invalid", NOTICE_AGENT_UNSET},
        {"session_not_found", NOTICE_TAKEN_ELSEWHERE},
        /* The cap came before the extension (domains/live/errors.py): time is up, not taken. */
        {"session_expired", NOTICE_CAP_REACHED},
        {"usage_limit_exceeded", NOTICE_BUDGET_REACHED},
        {"instance_budget_exhausted", NOTICE_BUDGET_REACHED},
    };
    for (size_t i = 0; i < sizeof(codes) / sizeof(codes[0]); i++) {
        /* The code decides, whatever the status says. */
        CHECK(refusal_notice(true, 409, codes[i].code) == codes[i].notice);
        CHECK(refusal_notice(true, 500, codes[i].code) == codes[i].notice);
    }
}

static void without_a_known_code_the_status_decides(void)
{
    CHECK(refusal_notice(true, 401, NULL) == NOTICE_KEY_REFUSED);
    CHECK(refusal_notice(true, 403, "") == NOTICE_KEY_REFUSED);
    CHECK(refusal_notice(true, 429, "something_new") == NOTICE_TOO_SOON);
    CHECK(refusal_notice(true, 404, "something_new") == NOTICE_REFUSED);
    CHECK(refusal_notice(true, 500, NULL) == NOTICE_REFUSED);
    CHECK(refusal_notice(true, 503, "") == NOTICE_REFUSED);
}

static void a_code_is_matched_whole(void)
{
    /* A code that only begins or ends like a known one is not it. */
    CHECK(refusal_notice(true, 409, "connector_missing_soon") == NOTICE_REFUSED);
    CHECK(refusal_notice(true, 409, "not_connector_missing") == NOTICE_REFUSED);
    CHECK(refusal_notice(true, 409, "CONNECTOR_MISSING") == NOTICE_REFUSED);
}

/* Every notice has a text of its own: a notice added without one fails here. */
static void every_notice_has_its_own_text(void)
{
    CHECK(notice_text(NOTICE_NONE) == TEXT_COUNT);
    bool used[TEXT_COUNT] = {false};
    for (int notice = NOTICE_NONE + 1; notice < NOTICE_COUNT; notice++) {
        const text_id_t text = notice_text((notice_t)notice);
        CHECK(text < TEXT_COUNT);
        if (text < TEXT_COUNT) {
            CHECK(!used[text]);
            used[text] = true;
        }
    }
    CHECK(notice_text(NOTICE_LISTENING_ON) == TEXT_LISTENING_ON);
    CHECK(notice_text(NOTICE_REFUSED) == TEXT_NOTICE_REFUSED);
    CHECK(notice_text(NOTICE_WAITING) == TEXT_NOTICE_WAITING);
    CHECK(notice_text(NOTICE_COUNT) == TEXT_COUNT);
}

int main(void)
{
    RUN(every_notice_has_its_own_text);
    RUN(lia_unreachable_says_so);
    RUN(each_code_its_family);
    RUN(without_a_known_code_the_status_decides);
    RUN(a_code_is_matched_whole);
    return test_summary("test_refusals");
}
