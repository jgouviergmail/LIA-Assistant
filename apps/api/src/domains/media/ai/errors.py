"""How the Media section's AI refuses (lot H), in codes the page tells in the reader's words.

Every refusal names itself with a stable code (``detail.code``), the one vocabulary the web
app translates; a number the reader needs (a wait) travels beside it. Built on the central
taxonomy (rule #18: never a raw ``HTTPException``) and kept in the domain, like the
workbench's refusals, because ``core/exceptions.py`` is size-frozen.
"""

from __future__ import annotations

from typing import Any, Final, NoReturn

from fastapi import status

from src.core.exceptions import BaseAPIException

#: The account's own ceiling is spent: no model was asked.
MEDIA_AI_QUOTA: Final = "media_ai_quota"
#: The instance's day is spent: no model was asked (``retry_after`` beside it).
MEDIA_AI_PAUSED: Final = "media_ai_paused"
#: No answer came — the model gave none usable, or something it needed failed: nothing is
#: invented, and nothing is retried by itself.
MEDIA_AI_FAILED: Final = "media_ai_failed"
#: The request would not fit the slot's window with its answer: refused before paying.
MEDIA_AI_TOO_LARGE: Final = "media_ai_too_large"
#: There is no text to translate, or it is already in the reader's language.
MEDIA_AI_NOTHING_TO_TRANSLATE: Final = "media_ai_nothing_to_translate"
MEDIA_AI_REQUEST_CONFLICT: Final = "media_ai_request_conflict"
MEDIA_AI_REQUEST_REQUIRED: Final = "media_ai_request_required"

_STATUSES: Final[dict[str, int]] = {
    MEDIA_AI_QUOTA: status.HTTP_429_TOO_MANY_REQUESTS,
    MEDIA_AI_PAUSED: status.HTTP_429_TOO_MANY_REQUESTS,
    MEDIA_AI_FAILED: status.HTTP_502_BAD_GATEWAY,
    MEDIA_AI_TOO_LARGE: status.HTTP_413_CONTENT_TOO_LARGE,
    MEDIA_AI_NOTHING_TO_TRANSLATE: status.HTTP_422_UNPROCESSABLE_CONTENT,
    MEDIA_AI_REQUEST_CONFLICT: status.HTTP_409_CONFLICT,
    MEDIA_AI_REQUEST_REQUIRED: status.HTTP_422_UNPROCESSABLE_CONTENT,
}
#: Every code the page must be able to tell (a guard holds the web app's words to it).
MEDIA_AI_CODES: Final[frozenset[str]] = frozenset(_STATUSES)


def refuse(code: str, **detail: Any) -> NoReturn:
    """Refuse with a stable code.

    Args:
        code: One of this module's codes.
        **detail: Facts the reader needs beside the code (``retry_after``, which also
            becomes the RFC ``Retry-After`` header).

    Raises:
        BaseAPIException: With ``detail = {"code": code, **detail}``.
    """
    status_code = _STATUSES[code]
    retry_after = detail.get("retry_after")
    raise BaseAPIException(
        status_code=status_code,
        detail={"code": code, **detail},
        log_level="info" if status_code < 500 else "warning",
        log_event="media_ai_refused",
        headers={"Retry-After": str(int(retry_after))} if retry_after else None,
        refusal=code,
    )


__all__ = [
    "MEDIA_AI_CODES",
    "MEDIA_AI_FAILED",
    "MEDIA_AI_NOTHING_TO_TRANSLATE",
    "MEDIA_AI_PAUSED",
    "MEDIA_AI_QUOTA",
    "MEDIA_AI_TOO_LARGE",
    "refuse",
]
