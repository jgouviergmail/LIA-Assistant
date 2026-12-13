"""How external access refuses, said by a stable code (``detail: {code}``).

Built on the central taxonomy (rule #18: never a raw ``HTTPException``) and kept in the domain,
like the act authorizations' refusals. The settings screen translates a code; the device routes
render the same code as a sentence in the person's language, server-side (``text_rendering``).
No sentence crosses the wire inside ``detail``.
"""

from __future__ import annotations

from typing import Final, NoReturn

from fastapi import status

from src.core.constants import (
    INSTANCE_BUDGET_EXHAUSTED_ERROR_CODE,
    USAGE_LIMIT_EXCEEDED_ERROR_CODE,
)
from src.core.exceptions import BaseAPIException

#: The account holds as many active keys as it may.
KEY_LIMIT: Final = "external_access_key_limit"
#: The label is empty, too long or carries a NUL.
LABEL_INVALID: Final = "external_access_label_invalid"
#: No such key for this account (existence hidden).
KEY_UNKNOWN: Final = "external_access_key_unknown"
#: The person's switch is off.
DISABLED: Final = "external_access_disabled"
#: The operator closed the capability.
CAPABILITY_CLOSED: Final = "external_access_capability_closed"
#: No valid key in the ``Authorization`` header.
KEY_REFUSED: Final = "external_access_key_refused"
#: The admission store (Redis) cannot be read: nothing is admitted.
ADMISSION_UNAVAILABLE: Final = "external_access_admission_unavailable"
#: A rate bucket is full.
RATE_LIMITED: Final = "external_access_rate_limited"
#: The body is not plain text.
PLAIN_TEXT_REQUIRED: Final = "plain_text_required"
#: The body is empty, too long or not UTF-8, or a parameter is unknown or malformed.
REQUEST_INVALID: Final = "external_access_request_invalid"
#: A query parameter the route does not read (named in the refusal).
UNKNOWN_PARAMETER: Final = "external_access_unknown_parameter"
#: The body is larger than the bound.
BODY_TOO_LARGE: Final = "external_access_body_too_large"
#: The handle names no request of this key.
REQUEST_UNKNOWN: Final = "external_access_request_unknown"
#: The same Idempotency-Key was sent with another message.
IDEMPOTENCY_KEY_REUSED: Final = "idempotency_key_reused"
#: The same Idempotency-Key's first request is still being admitted.
REQUEST_IN_PROGRESS: Final = "request_in_progress"
#: No discussion of that name or id.
DISCUSSION_NOT_FOUND: Final = "discussion_not_found"
#: Several annexes carry that name.
DISCUSSION_AMBIGUOUS: Final = "discussion_ambiguous"
#: A new annex cannot be made: creation is withdrawn on this instance.
DISCUSSION_CREATION_CLOSED: Final = "discussion_creation_closed"
#: The discussion was reset or deleted while the request was on its way.
DISCUSSION_CHANGED: Final = "discussion_changed"
#: The codes a spend ceiling's refusal carries, whichever path met it (ADR-272): the account's
#: limit or the instance's day.
CEILING_CODES: Final = frozenset(
    {USAGE_LIMIT_EXCEEDED_ERROR_CODE, INSTANCE_BUDGET_EXHAUSTED_ERROR_CODE}
)


def ceiling_code(code: str | None) -> str:
    """The code a ceiling's refusal is said under, from a closed vocabulary.

    Args:
        code: The code the refusal arrived with, if any.

    Returns:
        That code when it names a ceiling; the account's limit otherwise (a ceiling without a
        code of its own is the account's: the instance's day always names itself).
    """
    return code if code in CEILING_CODES else USAGE_LIMIT_EXCEEDED_ERROR_CODE


def raise_external_access_refused(
    code: str,
    status_code: int = status.HTTP_422_UNPROCESSABLE_CONTENT,
    *,
    headers: dict[str, str] | None = None,
    **extra: object,
) -> NoReturn:
    """Refuse a request, said by its code.

    Args:
        code: One of this module's codes.
        status_code: The HTTP status the refusal answers with.
        headers: Response headers (``Retry-After``, ``WWW-Authenticate``).
        **extra: Facts a refusal carries beside its code (the candidates of an ambiguity);
            never a sentence.

    Raises:
        BaseAPIException: Always.
    """
    raise BaseAPIException(
        status_code=status_code,
        detail={"code": code, **extra},
        log_level="info",
        log_event="external_access_refused",
        headers=headers,
        refusal=code,
    )
