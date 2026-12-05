"""How the workbench refuses (ADR-369).

Every refusal names itself with a stable code (``detail.code``) the web app
tells in the reader's language; a number the reader needs (a bound, a wait)
travels beside it. Built on the central taxonomy (rule #18: never a raw
``HTTPException``) and kept in the domain, like the radio's and the e-mail
share's raisers, because ``core/exceptions.py`` is size-frozen.

What a provider failure amounts to is not decided here: ``connectors/act_refusals``
classifies it by its TYPE and its status code, never by the words of its message
(ADR-303), and knows whether the failed call was an ACT (a lost answer is « outcome
unknown », ADR-221). The workbench and the SMS sending door read that one answer;
this module adds the workbench's own codes and what each one answers in HTTP.
"""

from __future__ import annotations

from typing import Any, Final, NoReturn

from fastapi import status

from src.core.exceptions import BaseAPIException
from src.domains.connectors.act_refusals import (
    CONFLICT,
    EVENT_LEFT_BEHIND,
    FILE_LOCKED,
    FOLDER_NOT_EMPTY,
    INVALID_REQUEST,
    ITEM_GONE,
    NAME_REFUSED,
    NAME_TAKEN,
    NOT_CONNECTED,
    NOT_SUPPORTED_BY_PROVIDER,
    OUTCOME_UNKNOWN,
    PROVIDER_RATE_LIMITED,
    PROVIDER_REFUSED,
    PROVIDER_UNAVAILABLE,
    RECONNECT_REQUIRED,
    STALE_HANDLE,
    TASK_LEFT_BEHIND,
    TOO_LARGE,
    classify_provider_failure,
)

#: A card's source changed between navigation and the actual provider read.
CARD_SOURCE_CHANGED: Final = "card_source_changed"
#: A recipient address cannot be read (``index`` beside it).
INVALID_RECIPIENT: Final = "invalid_recipient"
#: This submission was already made (``outcome``: done | pending | unknown).
ALREADY_SUBMITTED: Final = "already_submitted"

#: A series starts on a day its own rule does not serve.
EVENT_START_OUTSIDE_SERIES: Final = "event_start_outside_series"
#: A file meant to hold contacts holds none anyone can read.
NOT_A_CONTACTS_FILE: Final = "not_a_contacts_file"
#: A file meant to be a picture cannot be drawn.
NOT_AN_IMAGE: Final = "not_an_image"
#: More cards than an import takes (``max_items`` beside it).
TOO_MANY_CARDS: Final = "too_many_cards"

#: What LIA was asked to read holds nothing to read (ADR-372).
ASSIST_EMPTY: Final = "assist_empty"
#: LIA cannot read this kind of file.
ASSIST_UNREADABLE: Final = "assist_unreadable"
#: LIA read it and found nothing of the kind: no form opens on nothing.
ASSIST_NOT_FOUND: Final = "assist_not_found"
#: The account's own ceiling is spent: no model was asked.
ASSIST_QUOTA: Final = "assist_quota"
#: The instance's day is spent: no model was asked (``retry_after`` beside it).
ASSIST_PAUSED: Final = "assist_paused"
#: The model gave no usable answer: nothing is invented, and nothing is retried by itself.
ASSIST_FAILED: Final = "assist_failed"
#: What LIA was asked to read needs the person's consent, which is not given: nothing
#: was read (an SMS thread without the SMS assistant consent, ADR-357).
ASSIST_CONSENT: Final = "assist_consent"

#: The refusals that ARE the run's answer: LIA read what it was given and says what it
#: found there, nothing of the kind. A run ending on one delivered, and the decision
#: register files it ``answered``; any other refusal after a model call is a run that
#: spent and did not deliver, filed ``failed`` (ADR-263 amendment 2026-12-04).
REFUSALS_THAT_ANSWER: Final[frozenset[str]] = frozenset({ASSIST_NOT_FOUND})

#: What each refusal answers — and the one vocabulary the web app translates.
_STATUSES: Final[dict[str, int]] = {
    NOT_CONNECTED: status.HTTP_409_CONFLICT,
    RECONNECT_REQUIRED: status.HTTP_409_CONFLICT,
    PROVIDER_RATE_LIMITED: status.HTTP_429_TOO_MANY_REQUESTS,
    PROVIDER_UNAVAILABLE: status.HTTP_502_BAD_GATEWAY,
    ITEM_GONE: status.HTTP_404_NOT_FOUND,
    CARD_SOURCE_CHANGED: status.HTTP_409_CONFLICT,
    STALE_HANDLE: status.HTTP_409_CONFLICT,
    CONFLICT: status.HTTP_409_CONFLICT,
    NAME_TAKEN: status.HTTP_409_CONFLICT,
    NAME_REFUSED: status.HTTP_422_UNPROCESSABLE_CONTENT,
    FOLDER_NOT_EMPTY: status.HTTP_409_CONFLICT,
    TOO_LARGE: status.HTTP_413_CONTENT_TOO_LARGE,
    INVALID_RECIPIENT: status.HTTP_422_UNPROCESSABLE_CONTENT,
    ALREADY_SUBMITTED: status.HTTP_409_CONFLICT,
    OUTCOME_UNKNOWN: status.HTTP_504_GATEWAY_TIMEOUT,
    NOT_SUPPORTED_BY_PROVIDER: status.HTTP_422_UNPROCESSABLE_CONTENT,
    PROVIDER_REFUSED: status.HTTP_422_UNPROCESSABLE_CONTENT,
    INVALID_REQUEST: status.HTTP_422_UNPROCESSABLE_CONTENT,
    EVENT_LEFT_BEHIND: status.HTTP_409_CONFLICT,
    TASK_LEFT_BEHIND: status.HTTP_409_CONFLICT,
    EVENT_START_OUTSIDE_SERIES: status.HTTP_422_UNPROCESSABLE_CONTENT,
    NOT_A_CONTACTS_FILE: status.HTTP_422_UNPROCESSABLE_CONTENT,
    NOT_AN_IMAGE: status.HTTP_422_UNPROCESSABLE_CONTENT,
    TOO_MANY_CARDS: status.HTTP_422_UNPROCESSABLE_CONTENT,
    FILE_LOCKED: status.HTTP_423_LOCKED,
    ASSIST_EMPTY: status.HTTP_422_UNPROCESSABLE_CONTENT,
    ASSIST_UNREADABLE: status.HTTP_422_UNPROCESSABLE_CONTENT,
    ASSIST_NOT_FOUND: status.HTTP_422_UNPROCESSABLE_CONTENT,
    ASSIST_QUOTA: status.HTTP_429_TOO_MANY_REQUESTS,
    ASSIST_PAUSED: status.HTTP_429_TOO_MANY_REQUESTS,
    ASSIST_FAILED: status.HTTP_502_BAD_GATEWAY,
    ASSIST_CONSENT: status.HTTP_403_FORBIDDEN,
}
WORKBENCH_CODES: Final[frozenset[str]] = frozenset(_STATUSES)


def refuse(code: str, **detail: Any) -> NoReturn:
    """Refuse with a stable code.

    Args:
        code: One of this module's codes.
        **detail: Facts the reader needs beside the code (``retry_after``,
            ``max_bytes``, ``outcome``, ``index``); ``retry_after`` also becomes
            the RFC ``Retry-After`` header.

    Raises:
        BaseAPIException: With ``detail = {"code": code, **detail}``.
    """
    raise _refusal(code, detail)


def refusal_for(error: BaseException, *, act: bool) -> tuple[str, dict[str, Any]]:
    """The refusal a failure amounts to: a workbench code it carries, else the providers' answer.

    Args:
        error: What the client raised.
        act: Whether the failed call could change something at the provider
            (a send, a create, a write) — then a lost answer is an unknown
            outcome rather than an unavailability.

    Returns:
        The code and the facts that travel beside it.
    """
    already = refusal_code_of(error)
    if already is not None and isinstance(error, BaseAPIException):
        # Classified once, where the call was made: never re-read.
        facts: dict[str, Any] = dict(error.detail) if isinstance(error.detail, dict) else {}
        facts.pop("code", None)
        return already, facts
    return classify_provider_failure(error, act=act)


def refusal_code_of(error: BaseException) -> str | None:
    """The workbench code an exception already carries, if it is one of ours."""
    detail = getattr(error, "detail", None) if isinstance(error, BaseAPIException) else None
    code = detail.get("code") if isinstance(detail, dict) else None
    return code if isinstance(code, str) and code in WORKBENCH_CODES else None


def refuse_provider_failure(error: BaseException, *, act: bool) -> NoReturn:
    """Raise the refusal ``error`` amounts to, chained to it.

    Args:
        error: What the client raised.
        act: See :func:`refusal_for`.

    Raises:
        BaseAPIException: The classified refusal.
    """
    code, detail = refusal_for(error, act=act)
    raise _refusal(code, detail, cause=type(error).__name__) from error


def _refusal(code: str, detail: dict[str, Any], *, cause: str | None = None) -> BaseAPIException:
    status_code = _STATUSES[code]
    retry_after = detail.get("retry_after")
    return BaseAPIException(
        status_code=status_code,
        detail={"code": code, **detail},
        log_level="info" if status_code < 500 else "warning",
        log_event="workbench_refused",
        headers={"Retry-After": str(int(retry_after))} if retry_after else None,
        refusal=code,
        error_type=cause,
    )


__all__ = [
    "ASSIST_CONSENT",
    "ALREADY_SUBMITTED",
    "ASSIST_EMPTY",
    "ASSIST_FAILED",
    "ASSIST_NOT_FOUND",
    "ASSIST_PAUSED",
    "ASSIST_QUOTA",
    "ASSIST_UNREADABLE",
    "CARD_SOURCE_CHANGED",
    "CONFLICT",
    "EVENT_LEFT_BEHIND",
    "FILE_LOCKED",
    "FOLDER_NOT_EMPTY",
    "TASK_LEFT_BEHIND",
    "INVALID_RECIPIENT",
    "INVALID_REQUEST",
    "ITEM_GONE",
    "NAME_REFUSED",
    "NAME_TAKEN",
    "NOT_CONNECTED",
    "EVENT_START_OUTSIDE_SERIES",
    "NOT_AN_IMAGE",
    "NOT_A_CONTACTS_FILE",
    "NOT_SUPPORTED_BY_PROVIDER",
    "OUTCOME_UNKNOWN",
    "PROVIDER_RATE_LIMITED",
    "PROVIDER_REFUSED",
    "PROVIDER_UNAVAILABLE",
    "RECONNECT_REQUIRED",
    "REFUSALS_THAT_ANSWER",
    "STALE_HANDLE",
    "TOO_LARGE",
    "TOO_MANY_CARDS",
    "WORKBENCH_CODES",
    "refusal_code_of",
    "refusal_for",
    "refuse",
    "refuse_provider_failure",
]
