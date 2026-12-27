/* companion_app - the door's refusals as the device's notices (see refusals.h). */
#include "companion_app/refusals.h"

#include <string.h>

/* LIA's codes (domains/external_access/errors.py, domains/live/errors.py, the spend ceilings of
 * core/constants.py), by family. */
static const struct {
    const char *code;
    notice_t notice;
} FAMILIES[] = {
    {"external_access_key_refused", NOTICE_KEY_REFUSED},
    {"external_access_key_unknown", NOTICE_KEY_REFUSED},
    {"external_access_disabled", NOTICE_KEY_REFUSED},
    {"external_access_capability_closed", NOTICE_KEY_REFUSED},
    {"connector_missing", NOTICE_NOT_CONNECTED},
    {"session_in_progress", NOTICE_BUSY},
    /* No other conversation is under way: LIA still closes the last one's books, and the door
     * is asked again (listening.c). */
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
    /* The model the person chose in LIA is not one this device can speak to (design 2026-12-17):
     * on no wire it declared, or with no direct mode at all. */
    {"device_wire_unsupported", NOTICE_MODEL_UNSUPPORTED},
    {"mode_unsupported", NOTICE_MODEL_UNSUPPORTED},
    {"credential_invalid", NOTICE_AGENT_UNSET},
    {"session_not_found", NOTICE_TAKEN_ELSEWHERE},
    /* The cap came before the extension: time is up, nothing was taken elsewhere. */
    {"session_expired", NOTICE_CAP_REACHED},
    {"usage_limit_exceeded", NOTICE_BUDGET_REACHED},
    {"instance_budget_exhausted", NOTICE_BUDGET_REACHED},
};

/* Each notice's text, by notice (the compiler refuses a notice added without its text). */
static const text_id_t TEXTS[] = {
    [NOTICE_NONE] = TEXT_COUNT,
    [NOTICE_LISTENING_ON] = TEXT_LISTENING_ON,
    [NOTICE_LISTENING_OFF] = TEXT_LISTENING_OFF,
    [NOTICE_CAP_REACHED] = TEXT_NOTICE_CAP_REACHED,
    [NOTICE_CONNECTION_LOST] = TEXT_NOTICE_CONNECTION_LOST,
    [NOTICE_TAKEN_ELSEWHERE] = TEXT_NOTICE_TAKEN_ELSEWHERE,
    [NOTICE_UNREACHABLE] = TEXT_NOTICE_UNREACHABLE,
    [NOTICE_KEY_REFUSED] = TEXT_NOTICE_KEY_REFUSED,
    [NOTICE_NOT_CONNECTED] = TEXT_NOTICE_NOT_CONNECTED,
    [NOTICE_BUSY] = TEXT_NOTICE_BUSY,
    [NOTICE_TOO_SOON] = TEXT_NOTICE_TOO_SOON,
    [NOTICE_AGENT_UNSET] = TEXT_NOTICE_AGENT_UNSET,
    [NOTICE_MODEL_UNSUPPORTED] = TEXT_NOTICE_MODEL_UNSUPPORTED,
    [NOTICE_BUDGET_REACHED] = TEXT_NOTICE_BUDGET_REACHED,
    [NOTICE_REFUSED] = TEXT_NOTICE_REFUSED,
    [NOTICE_WAITING] = TEXT_NOTICE_WAITING,
    [NOTICE_FINISHING] = TEXT_NOTICE_FINISHING,
    [NOTICE_VOICE_UNAVAILABLE] = TEXT_NOTICE_VOICE_UNAVAILABLE,
    [NOTICE_ON_THE_PHONE] = TEXT_NOTICE_ON_THE_PHONE,
    [NOTICE_WIFI_WEAK] = TEXT_NOTICE_WIFI_WEAK,
};
_Static_assert(sizeof(TEXTS) / sizeof(TEXTS[0]) == NOTICE_COUNT, "every notice has its text");

#define HTTP_UNAUTHORIZED 401
#define HTTP_FORBIDDEN 403
#define HTTP_TOO_MANY_REQUESTS 429

notice_t refusal_notice(bool answered, int http_status, const char *code)
{
    if (!answered) {
        return NOTICE_UNREACHABLE;
    }
    for (size_t i = 0; code != NULL && i < sizeof(FAMILIES) / sizeof(FAMILIES[0]); i++) {
        if (strcmp(code, FAMILIES[i].code) == 0) {
            return FAMILIES[i].notice;
        }
    }
    if (http_status == HTTP_UNAUTHORIZED || http_status == HTTP_FORBIDDEN) {
        return NOTICE_KEY_REFUSED;
    }
    return http_status == HTTP_TOO_MANY_REQUESTS ? NOTICE_TOO_SOON : NOTICE_REFUSED;
}

text_id_t notice_text(notice_t notice)
{
    return (int)notice >= 0 && (size_t)notice < sizeof(TEXTS) / sizeof(TEXTS[0]) ? TEXTS[notice]
                                                                                 : TEXT_COUNT;
}
