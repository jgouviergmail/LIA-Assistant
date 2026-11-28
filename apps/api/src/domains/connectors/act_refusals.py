"""What a provider failure amounts to: one classification every surface reads (ADR-303).

A connector client fails by raising; what the failure MEANS — the item is gone, the
authorisation must be given again, the provider throttles, the act may have happened — is
decided here, by the failure's TYPE and its answered status, never by the words of its message.
The person's own tools (``workbench/errors``) and the SMS sending door read this one answer, so
« may this act have happened? » cannot be told two ways.

The classification knows whether the failed call was an ACT: a send whose answer was lost may
have left, so it is « outcome unknown » — never « unavailable, try again », which would invite
the second send ADR-221 forbids. Whether a failure could have reached the provider is decided
by ``infrastructure/utils/request_outcome``, the one definition the model and connector retry
policies already share.
"""

from __future__ import annotations

import math
from typing import Any, Final

import httpx
from fastapi import status

from src.core.exceptions import (
    AuthenticationError,
    BaseAPIException,
    ConnectorAPIError,
    ConnectorTokenExpiredError,
    RateLimitError,
)
from src.domains.connectors.clients.apple_imap import ImapMessageNotFoundError
from src.domains.connectors.clients.calendar_answers import NotInvitedError
from src.domains.connectors.clients.calendar_management import (
    EventLeftBehindError,
    EventNotMovableError,
)
from src.domains.connectors.clients.email_attachments import (
    EmailAttachmentAmbiguousError,
    EmailAttachmentNotFoundError,
    EmailAttachmentTooLargeError,
)
from src.domains.connectors.clients.event_recurrence import RecurrenceNotHeldError
from src.domains.connectors.clients.files_management import (
    FileNameRefusedError,
    FileNameTakenError,
)
from src.domains.connectors.clients.mail_folders import (
    MailFolderAmbiguousError,
    MailFolderLookupError,
    MailFolderNameTakenError,
    MailFolderNotEmptyError,
    SystemFolderError,
)
from src.domains.connectors.clients.mailbox_drafts import (
    MailboxDraftChangedError,
    MailboxDraftNotFoundError,
    MailboxFolderUnavailableError,
    MailboxOperationUnavailableError,
)
from src.domains.connectors.clients.normalizers.contact_values import ContactValuesRefused
from src.domains.connectors.clients.office_files import OfficeContentRefusedError, OfficeRefusal
from src.domains.connectors.clients.outlook_mailbox_settings_mixin import (
    MailboxSettingNotHeldError,
    MailboxSettingsNotGrantedError,
)
from src.domains.connectors.clients.task_details import TaskLeftBehindError
from src.domains.connectors.errors import ConnectorRevokedError
from src.infrastructure.resilience import CircuitBreakerError
from src.infrastructure.utils.request_outcome import never_reached_the_server, outcome_unknown

#: The category has no active provider.
NOT_CONNECTED: Final = "not_connected"
#: The provider's authorisation must be given again.
RECONNECT_REQUIRED: Final = "reconnect_required"
#: The provider, or our own throttle, asks to wait (``retry_after`` beside it).
PROVIDER_RATE_LIMITED: Final = "provider_rate_limited"
#: The provider could not be reached, or did not answer usefully.
PROVIDER_UNAVAILABLE: Final = "provider_unavailable"
#: The item no longer exists (deleted, moved, sent) since it was listed.
ITEM_GONE: Final = "item_gone"
#: An id the provider minted for one reading only has expired (re-list).
STALE_HANDLE: Final = "stale_handle"
#: The item changed since it was read (an etag, a draft revision).
CONFLICT: Final = "conflict"
#: A name the provider already holds: a label has no revision, so a 409 on its
#: write means nothing else.
NAME_TAKEN: Final = "name_taken"
NAME_REFUSED: Final = "name_refused"
#: A folder that holds messages or folders: deleting it would lose them.
FOLDER_NOT_EMPTY: Final = "folder_not_empty"
#: Larger than what is served or carried (``max_bytes`` beside it).
TOO_LARGE: Final = "too_large"
#: The act may have happened: its answer was lost (never sent again by itself).
OUTCOME_UNKNOWN: Final = "outcome_unknown"
#: The active provider has no such operation (the descriptor says so too).
NOT_SUPPORTED_BY_PROVIDER: Final = "not_supported_by_provider"
#: The provider answered and refused the request (a permission, a limit, a value).
PROVIDER_REFUSED: Final = "provider_refused"
#: The request could not be carried out as given (refused before any call).
INVALID_REQUEST: Final = "invalid_request"
#: An event reached its new calendar and its original could not be removed: it stands in both.
EVENT_LEFT_BEHIND: Final = "event_left_behind"
#: A task reached its new list and its original could not be removed: it stands in both.
TASK_LEFT_BEHIND: Final = "task_left_behind"
#: Someone holds the file: nothing was written.
FILE_LOCKED: Final = "file_locked"

#: What a file's refusal amounts to; the rest of its vocabulary is the assistant's alone.
_FILE_REFUSALS: Final[dict[OfficeRefusal, str]] = {
    OfficeRefusal.CHANGED: CONFLICT,
    OfficeRefusal.LOCKED: FILE_LOCKED,
    OfficeRefusal.TOO_LARGE: TOO_LARGE,
}

#: Client failures that name what happened by their type.
_TYPED: Final[tuple[tuple[type[BaseException], str], ...]] = (
    # A connector revoked meanwhile (the Hue remote refresh finds it gone): it
    # is no longer connected — never « reconnect », ADR-134 never nags a revoke.
    (ConnectorRevokedError, NOT_CONNECTED),
    (RecurrenceNotHeldError, NOT_SUPPORTED_BY_PROVIDER),
    (MailboxSettingNotHeldError, NOT_SUPPORTED_BY_PROVIDER),
    # A connection made before the right was asked: only a new one carries it.
    (MailboxSettingsNotGrantedError, RECONNECT_REQUIRED),
    (ConnectorTokenExpiredError, RECONNECT_REQUIRED),
    (AuthenticationError, RECONNECT_REQUIRED),
    (MailboxDraftNotFoundError, ITEM_GONE),
    (MailboxDraftChangedError, CONFLICT),
    (MailboxFolderUnavailableError, NOT_SUPPORTED_BY_PROVIDER),
    (MailboxOperationUnavailableError, NOT_SUPPORTED_BY_PROVIDER),
    (EmailAttachmentNotFoundError, ITEM_GONE),
    # An iCloud id naming no message (Gmail and Graph answer 404 for the same).
    (ImapMessageNotFoundError, ITEM_GONE),
    (EmailAttachmentAmbiguousError, STALE_HANDLE),
    # A folder of the pane: two now answering to its name, or gone since.
    (MailFolderAmbiguousError, CONFLICT),
    (MailFolderLookupError, ITEM_GONE),
    (MailFolderNameTakenError, NAME_TAKEN),
    (MailFolderNotEmptyError, FOLDER_NOT_EMPTY),
    (SystemFolderError, NOT_SUPPORTED_BY_PROVIDER),
    # Nothing to answer: the page offers no answer on such an event.
    (NotInvitedError, INVALID_REQUEST),
    # What a provider that copies would reach or lose: the page offers no move of it.
    (EventNotMovableError, NOT_SUPPORTED_BY_PROVIDER),
    (EventLeftBehindError, EVENT_LEFT_BEHIND),
    (TaskLeftBehindError, TASK_LEFT_BEHIND),
    (FileNameTakenError, NAME_TAKEN),
    (FileNameRefusedError, NAME_REFUSED),
)


def classify_provider_failure(error: BaseException, *, act: bool) -> tuple[str, dict[str, Any]]:
    """The code a provider failure amounts to, and the facts that travel beside it.

    Args:
        error: What the client raised.
        act: Whether the failed call could change something at the provider
            (a send, a create, a write) — then a lost answer is an unknown
            outcome rather than an unavailability.

    Returns:
        The code and the facts (``retry_after``, ``max_bytes``…) beside it.
    """
    named = _named_refusal(error)
    if named is not None:
        return named
    if act and _may_have_acted(error):
        # A lost answer, or a failure nothing classifies: the act may have
        # happened, and saying otherwise would invite a second one.
        return OUTCOME_UNKNOWN, {}
    retry_after = _retry_after_of(error)
    return PROVIDER_UNAVAILABLE, {"retry_after": retry_after} if retry_after else {}


def _named_refusal(error: BaseException) -> tuple[str, dict[str, Any]] | None:
    """The refusal a failure names by its TYPE or its answered status, if it does."""
    for kind, code in _TYPED:
        if isinstance(error, kind):
            return code, {}
    if isinstance(error, EmailAttachmentTooLargeError):
        return TOO_LARGE, {"max_bytes": error.max_bytes}
    if isinstance(error, OfficeContentRefusedError):
        return _FILE_REFUSALS.get(error.refusal, NOT_SUPPORTED_BY_PROVIDER), {}
    if isinstance(error, ContactValuesRefused):
        # A list the provider cannot hold, refused whole: the page says its bound.
        return NOT_SUPPORTED_BY_PROVIDER, {"bound": error.bound, "field": error.field}
    if isinstance(error, RateLimitError):
        return PROVIDER_RATE_LIMITED, {"retry_after": error.retry_after}
    if isinstance(error, ConnectorAPIError):
        return _answered(error.upstream_status_code), {}
    if isinstance(error, httpx.HTTPStatusError):
        # A client that raises httpx's own errors (the Hue bridge): it answered.
        return _http_answer(error.response)
    if isinstance(error, CircuitBreakerError):
        # The breaker refused before anything was sent: never an unknown outcome.
        wait = math.ceil(error.retry_after) if error.retry_after else None
        return PROVIDER_UNAVAILABLE, {"retry_after": wait} if wait else {}
    if isinstance(error, ValueError):
        # Refused by the client before any call (an unreadable value).
        return INVALID_REQUEST, {}
    return None


def _http_answer(response: httpx.Response) -> tuple[str, dict[str, Any]]:
    """The refusal an answered HTTP status amounts to; a throttle keeps its wait."""
    code = _answered(response.status_code)
    wait = _seconds(response.headers.get("Retry-After"))
    return code, {"retry_after": wait} if code == PROVIDER_RATE_LIMITED and wait else {}


def _answered(status_code: int) -> str:
    """The refusal an answered provider status amounts to."""
    if status_code in (status.HTTP_404_NOT_FOUND, status.HTTP_410_GONE):
        return ITEM_GONE
    if status_code in (status.HTTP_409_CONFLICT, status.HTTP_412_PRECONDITION_FAILED):
        return CONFLICT
    if status_code == status.HTTP_401_UNAUTHORIZED:
        return RECONNECT_REQUIRED
    if status_code == status.HTTP_413_CONTENT_TOO_LARGE:
        return TOO_LARGE
    if status_code == status.HTTP_429_TOO_MANY_REQUESTS:
        return PROVIDER_RATE_LIMITED
    if status.HTTP_400_BAD_REQUEST <= status_code < status.HTTP_500_INTERNAL_SERVER_ERROR:
        return PROVIDER_REFUSED
    return PROVIDER_UNAVAILABLE


def _may_have_acted(error: BaseException) -> bool:
    """Whether the provider may have carried out the act despite the failure.

    No for a request that never left; yes for a lost answer; no for a failure
    the client reported as an answer or a refusal of its own (an exhausted
    5xx loop, an open breaker); yes for anything nothing classifies.
    """
    if never_reached_the_server(error):
        return False
    if outcome_unknown(error):
        return True
    return not isinstance(error, BaseAPIException)


def _retry_after_of(error: BaseException) -> int | None:
    headers = getattr(error, "headers", None) or {}
    return _seconds(headers.get("Retry-After") if isinstance(headers, dict) else None)


def _seconds(value: object) -> int | None:
    """A ``Retry-After`` given in seconds; None for anything else (an HTTP date included)."""
    return int(value) if isinstance(value, str) and value.isdigit() else None
