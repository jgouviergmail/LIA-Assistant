"""Prometheus metrics of external access: what the person's own devices ask, and what is refused.

Plotted on the « External access » row of the channels dashboard (``12-channels.json``); the key
refusals feed ``ExternalAccessAuthRefusalsHigh``. Labels are closed vocabularies, exported at zero
from boot: never a key, a label, a discussion, a message or an address. What a Complete key
answered in the person's place is counted by act (ADR-420).
"""

from __future__ import annotations

from typing import Final

from prometheus_client import Counter

from src.domains.agents.authority.acts import Act
from src.domains.external_access import errors
from src.domains.external_access.views import TurnStatus
from src.infrastructure.observability.series_at_zero import export_at_zero

#: The routes of the device door.
ROUTES: Final = ("submit", "observe", "cancel")
#: What a request ended as: a status, or ``error`` for a refusal before the turn.
STATUSES: Final = (*(member.value for member in TurnStatus), "error")
#: Every refusal code the door says, and ``other`` for one it does not name.
REFUSAL_CODES: Final = (
    errors.KEY_REFUSED,
    errors.DISABLED,
    errors.CAPABILITY_CLOSED,
    errors.RATE_LIMITED,
    errors.ADMISSION_UNAVAILABLE,
    errors.PLAIN_TEXT_REQUIRED,
    errors.REQUEST_INVALID,
    errors.UNKNOWN_PARAMETER,
    errors.BODY_TOO_LARGE,
    errors.REQUEST_UNKNOWN,
    errors.IDEMPOTENCY_KEY_REUSED,
    errors.REQUEST_IN_PROGRESS,
    errors.DISCUSSION_NOT_FOUND,
    errors.DISCUSSION_AMBIGUOUS,
    errors.DISCUSSION_CREATION_CLOSED,
    errors.DISCUSSION_CHANGED,
    *sorted(errors.CEILING_CODES),
    "error",
    "other",
)
#: What happens to a key.
KEY_EVENTS: Final = ("issued", "rotated", "level_changed", "revoked")
#: Every act the registry names (ADR-418): a Complete key answers some of them (ADR-420).
DISPENSED_ACTS: Final = tuple(act.value for act in Act)

external_access_requests_total = Counter(
    "external_access_requests_total",
    "Requests of the person's own devices by route (submit, observe, cancel) and by what "
    "they ended as: a request status, or error for a refusal before the turn.",
    ["route", "status"],
)

external_access_refusals_total = Counter(
    "external_access_refusals_total",
    "Requests of the person's own devices refused before any turn, by code "
    "(external_access_key_refused: a missing, unknown or revoked key).",
    ["code"],
)

external_access_keys_total = Counter(
    "external_access_keys_total",
    "External access keys issued, rotated, changed in level and revoked.",
    ["event"],
)

external_access_dispensed_total = Counter(
    "external_access_dispensed_total",
    "Drafts a Complete external-access key answered in the person's place, by act (ADR-420).",
    ["act"],
)

export_at_zero(external_access_requests_total, route=ROUTES, status=STATUSES)
export_at_zero(external_access_refusals_total, code=REFUSAL_CODES)
export_at_zero(external_access_keys_total, event=KEY_EVENTS)
export_at_zero(external_access_dispensed_total, act=DISPENSED_ACTS)


def refusal_code(code: str) -> str:
    """The bounded label of a refusal code.

    Args:
        code: What the refusal said.

    Returns:
        The code when the vocabulary holds it, else ``other``.
    """
    return code if code in REFUSAL_CODES else "other"


__all__ = [
    "DISPENSED_ACTS",
    "KEY_EVENTS",
    "REFUSAL_CODES",
    "ROUTES",
    "STATUSES",
    "external_access_dispensed_total",
    "external_access_keys_total",
    "external_access_refusals_total",
    "external_access_requests_total",
    "refusal_code",
]
