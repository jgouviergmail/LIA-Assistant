"""Provider-specific scope rules for a single OAuth reconnection journey."""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from src.core.constants import (
    GOOGLE_CALENDAR_SCOPES,
    GOOGLE_CONTACTS_SCOPES,
    GOOGLE_DRIVE_SCOPES,
    GOOGLE_GMAIL_SCOPES,
    GOOGLE_TASKS_SCOPES,
    MICROSOFT_CALENDAR_SCOPES,
    MICROSOFT_CONTACTS_SCOPES,
    MICROSOFT_ONEDRIVE_SCOPES,
    MICROSOFT_OUTLOOK_SCOPES,
    MICROSOFT_TASKS_SCOPES,
)
from src.domains.connectors.models import (
    Connector,
    ConnectorStatus,
    ConnectorType,
    get_conflicting_connector_types,
)

_SCOPES: dict[ConnectorType, list[str]] = {
    ConnectorType.GOOGLE_GMAIL: GOOGLE_GMAIL_SCOPES,
    ConnectorType.GOOGLE_CALENDAR: GOOGLE_CALENDAR_SCOPES,
    ConnectorType.GOOGLE_DRIVE: GOOGLE_DRIVE_SCOPES,
    ConnectorType.GOOGLE_CONTACTS: GOOGLE_CONTACTS_SCOPES,
    ConnectorType.GOOGLE_TASKS: GOOGLE_TASKS_SCOPES,
    # LIA's own mailbox asks for the Gmail scopes: a refresh of its grant holds it to them.
    ConnectorType.GOOGLE_LIA_MAILBOX: GOOGLE_GMAIL_SCOPES,
    ConnectorType.MICROSOFT_OUTLOOK: MICROSOFT_OUTLOOK_SCOPES,
    ConnectorType.MICROSOFT_CALENDAR: MICROSOFT_CALENDAR_SCOPES,
    ConnectorType.MICROSOFT_CONTACTS: MICROSOFT_CONTACTS_SCOPES,
    ConnectorType.MICROSOFT_TASKS: MICROSOFT_TASKS_SCOPES,
    ConnectorType.MICROSOFT_ONEDRIVE: MICROSOFT_ONEDRIVE_SCOPES,
}

_IDENTITY_SCOPES = {
    "google": ("openid", "email"),
    "microsoft": ("openid", "profile", "email"),
}

#: The services ONE grouped consent may carry: the person's own, on one provider account.
#: A connector whose account is the assistant's is another account, so it has a journey
#: of its own and is never offered nor reconnected with theirs.
_PROVIDER_TYPES: dict[str, tuple[ConnectorType, ...]] = {
    "google": tuple(kind for kind in _SCOPES if kind.is_google and not kind.is_assistant_owned),
    "microsoft": tuple(kind for kind in _SCOPES if kind.is_microsoft),
}

_IMPLIED: dict[str, frozenset[str]] = {
    "https://www.googleapis.com/auth/gmail.readonly": frozenset(
        {"https://www.googleapis.com/auth/gmail.modify"}
    ),
    "https://www.googleapis.com/auth/calendar.readonly": frozenset(
        {"https://www.googleapis.com/auth/calendar"}
    ),
    "https://www.googleapis.com/auth/calendar.events": frozenset(
        {"https://www.googleapis.com/auth/calendar"}
    ),
    "https://www.googleapis.com/auth/drive.readonly": frozenset(
        {"https://www.googleapis.com/auth/drive"}
    ),
    "https://www.googleapis.com/auth/drive.file": frozenset(
        {"https://www.googleapis.com/auth/drive"}
    ),
    "https://www.googleapis.com/auth/drive.metadata.readonly": frozenset(
        {"https://www.googleapis.com/auth/drive"}
    ),
    "https://www.googleapis.com/auth/contacts.readonly": frozenset(
        {"https://www.googleapis.com/auth/contacts"}
    ),
    "https://www.googleapis.com/auth/tasks.readonly": frozenset(
        {"https://www.googleapis.com/auth/tasks"}
    ),
    "mail.read": frozenset({"mail.readwrite"}),
    "calendars.read": frozenset({"calendars.readwrite"}),
    "contacts.read": frozenset({"contacts.readwrite"}),
    "tasks.read": frozenset({"tasks.readwrite"}),
    "files.read": frozenset({"files.read.all", "files.readwrite", "files.readwrite.all"}),
    "files.read.all": frozenset({"files.readwrite.all"}),
}

#: Scopes a connector asks for and works without: what they open is a gesture of its own, whose
#: 403 says to reconnect. A grant made before one of them keeps the connector active, because
#: every refresh of a grant holds its connectors to this check and a row it fails goes to ERROR:
#: Outlook's settings must never stop a whole mailbox (ADR-369, phase 2).
_OFFERED_ONLY: dict[ConnectorType, frozenset[str]] = {
    ConnectorType.MICROSOFT_OUTLOOK: frozenset({"mailboxsettings.readwrite"}),
}


@dataclass(frozen=True)
class ReconnectionPlan:
    """Validated set of previously configured services to recover together."""

    connector_types: tuple[ConnectorType, ...]
    scopes: tuple[str, ...]
    expected_grant_id: UUID | None


BulkProvider = Literal["google", "microsoft"]


def bulk_reconnect_provider(
    connector_type: ConnectorType, status: ConnectorStatus
) -> BulkProvider | None:
    """The provider whose grouped consent can reconnect this row, if any.

    The one eligibility rule: an EXPIRED row (status ``ERROR``) of a service
    the grouped journey knows the scopes of. The legacy ``gmail`` type is not
    one of them, and neither is a row whose credentials merely fail to decrypt
    while it is still ``ACTIVE`` — the connector health reports that one as
    broken too, and offering it would fail the whole consent. Every surface
    that offers « reconnect my services » reads this, and the plan refuses the
    rest with the same rule.

    Args:
        connector_type: The row's service.
        status: The row's stored status.

    Returns:
        ``google`` or ``microsoft``, or None when the row is not eligible.
    """
    if status != ConnectorStatus.ERROR or connector_type not in _SCOPES:
        return None
    if connector_type.is_assistant_owned:
        return None
    return "google" if connector_type.is_google else "microsoft"


def _selected_connectors(
    provider: str, connectors: list[Connector], selected: list[ConnectorType]
) -> list[Connector]:
    by_type = {connector.connector_type: connector for connector in connectors}
    chosen: list[Connector] = []
    for connector_type in selected:
        connector = by_type.get(connector_type)
        if (
            connector is None
            or bulk_reconnect_provider(connector.connector_type, connector.status) != provider
        ):
            raise ValueError("Only expired, configured provider connectors can be reconnected")
        chosen.append(connector)
    return chosen


def plan_reconnection(
    provider: str,
    connectors: list[Connector],
    selected: list[ConnectorType],
) -> ReconnectionPlan:
    """Reject ambiguous or invented selections before sending the browser away."""
    if provider not in _IDENTITY_SCOPES or not selected or len(selected) != len(set(selected)):
        raise ValueError("Invalid provider or duplicate/empty selection")

    chosen = _selected_connectors(provider, connectors, selected)

    grant_ids = {connector.oauth_grant_id for connector in chosen if connector.oauth_grant_id}
    if len(grant_ids) > 1:
        raise ValueError("Selected connectors belong to different accounts")

    active_types = {
        connector.connector_type
        for connector in connectors
        if connector.status == ConnectorStatus.ACTIVE
    }
    if any(active_types & set(get_conflicting_connector_types(ct)) for ct in selected):
        raise ValueError("An alternative provider is already active")

    scopes = tuple(
        dict.fromkeys((*_IDENTITY_SCOPES[provider], *(s for ct in selected for s in _SCOPES[ct])))
    )
    return ReconnectionPlan(tuple(selected), scopes, next(iter(grant_ids), None))


def connectable_provider_types(
    provider: str,
    connectors: list[Connector],
    *,
    disabled: frozenset[ConnectorType] | set[ConnectorType] = frozenset(),
) -> tuple[ConnectorType, ...]:
    """Services with no row and no active competing provider, in canonical order."""
    if provider not in _PROVIDER_TYPES:
        raise ValueError("Unsupported OAuth provider")
    existing = {row.connector_type for row in connectors}
    if ConnectorType.GMAIL in existing:
        existing.add(ConnectorType.GOOGLE_GMAIL)
    active = {row.connector_type for row in connectors if row.status == ConnectorStatus.ACTIVE}
    return tuple(
        kind
        for kind in _PROVIDER_TYPES[provider]
        if kind not in existing
        and kind not in disabled
        and not active.intersection(get_conflicting_connector_types(kind))
        and not (kind == ConnectorType.MICROSOFT_OUTLOOK and ConnectorType.GMAIL in active)
    )


def plan_connection(
    provider: str,
    connectors: list[Connector],
    selected: list[ConnectorType],
    *,
    expected_grant_id: UUID | None = None,
) -> ReconnectionPlan:
    """Validate a new-service selection; never overwrite an existing row."""
    if provider not in _PROVIDER_TYPES or not selected or len(selected) != len(set(selected)):
        raise ValueError("Invalid provider or duplicate/empty selection")
    available = set(connectable_provider_types(provider, connectors))
    if any(kind not in available for kind in selected):
        raise ValueError("Only unconfigured, unblocked provider services can be connected")
    scopes = tuple(
        dict.fromkeys(
            (*_IDENTITY_SCOPES[provider], *(s for kind in selected for s in _SCOPES[kind]))
        )
    )
    return ReconnectionPlan(tuple(selected), scopes, expected_grant_id)


def scopes_cover_connector(connector_type: ConnectorType, granted: set[str]) -> bool:
    """Check entitlements, allowing documented broader scopes to satisfy narrower ones."""
    canonical_type = (
        ConnectorType.GOOGLE_GMAIL if connector_type == ConnectorType.GMAIL else connector_type
    )
    required = _SCOPES.get(canonical_type)
    if required is None:
        return False
    normalized = {scope.lower().removeprefix("https://graph.microsoft.com/") for scope in granted}
    offered_only = _OFFERED_ONLY.get(canonical_type, frozenset())
    access_scopes = (
        scope
        for scope in required
        if scope != "offline_access" and scope.lower() not in offered_only
    )
    return all(
        scope.lower() in normalized or bool(_IMPLIED.get(scope.lower(), frozenset()) & normalized)
        for scope in access_scopes
    )


def dedicated_account_scopes(connector_type: ConnectorType) -> tuple[str, ...]:
    """What ONE consent asks for a connector that has a provider account of its own.

    The identity scopes first, so the account authorised is known by its signed
    identity, then the connector's own.

    Args:
        connector_type: A connector whose account is the assistant's.

    Returns:
        The scopes of its authorization, in order, each once.

    Raises:
        ValueError: The connector lives on the person's account, or is no OAuth one.
    """
    if connector_type not in _SCOPES or not connector_type.is_assistant_owned:
        raise ValueError("Only a connector with an account of its own has a consent of its own")
    provider = "google" if connector_type.is_google else "microsoft"
    return tuple(dict.fromkeys((*_IDENTITY_SCOPES[provider], *_SCOPES[connector_type])))


def serves_assistant(grant_id: UUID, connectors: Iterable[Connector]) -> bool:
    """Whether a provider grant is the account of a connector the assistant owns.

    Such an account is never the account of one of the person's own services: what
    they read and write there would be the assistant's mailbox, and removing their
    service could take the assistant's grant with it.

    Args:
        grant_id: The grant.
        connectors: The account's connector rows.

    Returns:
        True when one of the assistant's connectors is linked to that grant.
    """
    owned = ConnectorType.get_assistant_owned_types()
    return any(row.oauth_grant_id == grant_id and row.connector_type in owned for row in connectors)


def scopes_for_connector(connector_type: ConnectorType) -> tuple[str, ...]:
    """Canonical scope declaration for a logical connector."""
    canonical_type = (
        ConnectorType.GOOGLE_GMAIL if connector_type == ConnectorType.GMAIL else connector_type
    )
    return tuple(_SCOPES[canonical_type])
