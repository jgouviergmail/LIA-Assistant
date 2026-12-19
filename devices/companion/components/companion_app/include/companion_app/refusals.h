/*
 * companion_app - what a refusal of LIA's door means for the person: the device's short notice.
 * LIA says each refusal in the person's language in its body, and under a stable code in its
 * X-LIA-Error header; the device shows short lines baked in its own glyphs, so it sorts the codes
 * into a few families. Pure code, run unchanged in the host tests.
 */
#pragma once

#include <stdbool.h>

#include "companion_app/listening.h"
#include "texts/texts_ids.h"

#ifdef __cplusplus
extern "C" {
#endif

/**
 * @brief The notice for a refused or failed door call.
 *
 * @param answered    false when LIA could not be reached (network, address, deadline).
 * @param http_status LIA's status when it answered.
 * @param code        Its X-LIA-Error code; NULL or "" when it gave none.
 */
notice_t refusal_notice(bool answered, int http_status, const char *code);

/** @brief The text a notice is said with; TEXT_COUNT for NOTICE_NONE (nothing to say). */
text_id_t notice_text(notice_t notice);

#ifdef __cplusplus
}
#endif
