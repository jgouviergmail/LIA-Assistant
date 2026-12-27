"""How the live mode refuses (ADR-299), on the central taxonomy.

Kept in the domain like the bookmarks' raisers: ``core/exceptions.py`` is
size-frozen. Every sentence is translated through ``core/i18n_live``.
"""

from __future__ import annotations

from typing import Literal, NoReturn

from fastapi import status

from src.core.exceptions import BaseAPIException
from src.core.i18n_live import get_live_phrases

__all__ = [
    "LiveRefusedError",
    "raise_live_agent_not_ready",
    "raise_live_connector_missing",
    "raise_live_credential_invalid",
    "raise_live_instance_busy",
    "raise_live_mint_rate_limited",
    "raise_live_mode_unsupported",
    "raise_live_model_unpriced",
    "raise_live_provider_refused",
    "raise_live_session_awake",
    "raise_live_session_closing",
    "raise_live_session_expired",
    "raise_live_opening_unsettled",
    "raise_live_phone_call_in_progress",
    "raise_live_session_in_progress",
    "raise_live_session_not_found",
    "raise_live_session_standby",
    "raise_live_thinking_level_unknown",
    "raise_live_voice_unknown",
]


class LiveRefusedError(BaseAPIException):
    """A live session could not start or continue — the CODE names why.

    The wire shape is the typed contract the client already reads
    (``detail: {"code", "message"}`` — ``getApiErrorCode`` / ``readErrorDetail``):
    the code is stable and untranslated, the message is the person's language.
    """

    def __init__(self, *, status_code: int, code: str, message: str) -> None:
        super().__init__(
            status_code=status_code,
            detail={"code": code, "message": message},
            log_level="info",
            log_event=f"live_{code}",
        )
        self.code = code


def raise_live_connector_missing(language: str) -> NoReturn:
    """Raise 409: no active connector of the ``live`` category."""
    raise LiveRefusedError(
        status_code=status.HTTP_409_CONFLICT,
        code="connector_missing",
        message=get_live_phrases(language)["connector_missing"],
    )


def raise_live_session_in_progress(language: str) -> NoReturn:
    """Raise 409: the account already holds a live session."""
    raise LiveRefusedError(
        status_code=status.HTTP_409_CONFLICT,
        code="session_in_progress",
        message=get_live_phrases(language)["session_in_progress"],
    )


def raise_live_session_closing(language: str) -> NoReturn:
    """Raise 409: the account's last session is closing its books and still holds the slot.

    Told apart from « in progress »: there is no session left to end, and the slot frees
    itself once the session's words have been relayed — the caller comes back shortly.
    """
    raise LiveRefusedError(
        status_code=status.HTTP_409_CONFLICT,
        code="session_closing",
        message=get_live_phrases(language)["session_closing"],
    )


def raise_live_opening_unsettled(language: str) -> NoReturn:
    """Raise 409: an earlier opening whose credential got no answer still holds the account."""
    raise LiveRefusedError(
        status_code=status.HTTP_409_CONFLICT,
        code="opening_unsettled",
        message=get_live_phrases(language)["opening_unsettled"],
    )


def raise_live_phone_call_in_progress(language: str) -> NoReturn:
    """Raise 409: a phone call of the account is under way (one voice session at a time)."""
    raise LiveRefusedError(
        status_code=status.HTTP_409_CONFLICT,
        code="phone_call_in_progress",
        message=get_live_phrases(language)["phone_call_in_progress"],
    )


def raise_live_instance_busy(language: str) -> NoReturn:
    """Raise 503: the instance cap on open sessions is reached."""
    raise LiveRefusedError(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        code="instance_busy",
        message=get_live_phrases(language)["instance_busy"],
    )


def raise_live_mint_rate_limited(language: str) -> NoReturn:
    """Raise 429: too many credential mints in the window."""
    raise LiveRefusedError(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        code="mint_rate_limited",
        message=get_live_phrases(language)["mint_rate_limited"],
    )


def raise_live_session_not_found(language: str) -> NoReturn:
    """Raise 404: not the caller's session, or already ended (``hide_existence``).

    Coded like every other live refusal — the six sentences existed while the
    raiser answered a bare string, so no client could ever read the code.
    """
    raise LiveRefusedError(
        status_code=status.HTTP_404_NOT_FOUND,
        code="session_not_found",
        message=get_live_phrases(language)["session_not_found"],
    )


def raise_live_credential_invalid(language: str) -> NoReturn:
    """The single-use credential of an offer connection was used, or expired (409)."""
    raise LiveRefusedError(
        status_code=status.HTTP_409_CONFLICT,
        code="credential_invalid",
        message=get_live_phrases(language)["credential_invalid"],
    )


def raise_live_session_expired(language: str) -> NoReturn:
    """Raise 409: the session reached its cap before the extension arrived.

    Told apart from « not found », which the client reads as superseded.
    """
    raise LiveRefusedError(
        status_code=status.HTTP_409_CONFLICT,
        code="session_expired",
        message=get_live_phrases(language)["session_expired"],
    )


def raise_live_session_awake(language: str) -> NoReturn:
    """Raise 409: a wake asked of a session that is not asleep (ADR-329)."""
    raise LiveRefusedError(
        status_code=status.HTTP_409_CONFLICT,
        code="session_awake",
        message=get_live_phrases(language)["session_awake"],
    )


def raise_live_session_standby(language: str) -> NoReturn:
    """Raise 409: a connection asked of a session asleep — a wake opens it, nothing else (ADR-329).

    A credential, an offer exchange, a lookup or a turn of a sleeping session
    would open (or feed) a provider connection that bills: the wake is the
    one door back.
    """
    raise LiveRefusedError(
        status_code=status.HTTP_409_CONFLICT,
        code="session_standby",
        message=get_live_phrases(language)["session_standby"],
    )


def raise_live_provider_refused(language: str, detail: str) -> NoReturn:
    """Raise 422: the provider refused the model, in its own (bounded) words."""
    raise LiveRefusedError(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        code="provider_refused",
        message=get_live_phrases(language)["provider_refused"].format(detail=detail[:200]),
    )


def raise_live_agent_not_ready(
    language: str, reason: Literal["unpublished", "draft_pending"]
) -> NoReturn:
    """Raise 409: the person's agent is in a state THEY settle on the provider's portal (ADR-393).

    ``agent_unpublished`` — the agent has no published version to run, and
    publishing it is theirs to decide. ``agent_draft_pending`` — its draft
    carries edits of their own, which the publication LIA needs would ship for
    them. Each has its own code and sentence: the person is told what to do,
    never the generic « provider refused ».
    """
    if reason == "unpublished":
        raise LiveRefusedError(
            status_code=status.HTTP_409_CONFLICT,
            code="agent_unpublished",
            message=get_live_phrases(language)["agent_unpublished"],
        )
    raise LiveRefusedError(
        status_code=status.HTTP_409_CONFLICT,
        code="agent_draft_pending",
        message=get_live_phrases(language)["agent_draft_pending"],
    )


def raise_live_model_unpriced(language: str, model: str) -> NoReturn:
    """Raise 409: the model has no tariff under LLM pricing (ADR-300 wave 3).

    The Live settings offer only declared models, so this is reached by a
    connector configured before the tariff was retired, or by a stored
    choice the listing would no longer make.
    """
    raise LiveRefusedError(
        status_code=status.HTTP_409_CONFLICT,
        code="model_unpriced",
        message=get_live_phrases(language)["model_unpriced"].format(model=model[:96]),
    )


def raise_live_mode_unsupported(language: str) -> NoReturn:
    """Raise 409: the model's wire carries no tool schema, so no DIRECT session (ADR-300 wave 4)."""
    raise LiveRefusedError(
        status_code=status.HTTP_409_CONFLICT,
        code="mode_unsupported",
        message=get_live_phrases(language)["mode_unsupported"],
    )


def raise_live_device_wire_unsupported(language: str) -> NoReturn:
    """Raise 409: a device opens its provider's OWN wire, and this model runs on another.

    A connector may open a model on another provider's wire (Fish Audio's Realtime API,
    ADR-300 amendment 2026-12-17); a device's firmware speaks each provider's own wire
    alone (the Fish Audio agents' LiveKit), so such a model is refused at its opening,
    before any vendor is asked, rather than handed a credential it cannot use.
    """
    raise LiveRefusedError(
        status_code=status.HTTP_409_CONFLICT,
        code="device_wire_unsupported",
        message=get_live_phrases(language)["device_wire_unsupported"],
    )


def raise_live_voice_unknown(language: str, voice: str) -> NoReturn:
    """Raise 422: a voice the provider is not known to serve.

    Measured 2026-09-18: the provider never refuses a wrong voice name — it
    falls back to a default in silence — so LIA is the only place a wrong
    name can be caught.
    """
    raise LiveRefusedError(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        code="voice_unknown",
        message=get_live_phrases(language)["voice_unknown"].format(voice=voice[:64]),
    )


def raise_live_thinking_level_unknown(language: str, level: str) -> NoReturn:
    """Raise 422: a thinking level the chosen model's ladder does not offer.

    The UI is offered exactly what the API accepts (ADR-245): the ladder the
    listing publishes per model is the one the write path enforces.
    """
    raise LiveRefusedError(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        code="thinking_level_unknown",
        message=get_live_phrases(language)["thinking_level_unknown"].format(level=level[:16]),
    )
