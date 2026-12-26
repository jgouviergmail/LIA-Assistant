"""Live connector settings share one current-owner write path for UI and assistant.

The provider judges the settings with NOTHING held (ADR-304): the state is read under its
locks and released, the provider answers, then the state is locked again and compared
before the write. Holding the locks across that call made each save wait on itself —
reading the API key stamps « last used » on the connector row the save had locked — and
made every other writer of the account wait for the vendor.
"""

import hashlib
import json
from collections.abc import Awaitable, Callable
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.exceptions import AuthorizationError, ResourceConflictError
from src.domains.connectors.api_key_use import API_KEY_LAST_USED_FIELD
from src.domains.connectors.models import Connector, ConnectorStatus, ConnectorType
from src.domains.live.model_settings import LiveModelSettings, write_models, write_session_budget
from src.domains.live.preferences import read_live_preferences
from src.domains.live.providers import connector_provider, live_connector_types
from src.domains.live.schemas import LiveConnectorSettings
from src.domains.users.models import User
from src.domains.users.preference_cas import PreferenceWriteReceipt
from src.domains.users.repository import UserRepository
from src.infrastructure.live_connector_preferences import LiveConnectorPreferenceSnapshot


def _chosen_metadata(connector: Connector) -> dict[str, object] | None:
    """What the person chose: the « last used » stamp moves on every READ of the key."""
    metadata = connector.connector_metadata
    if metadata is None:
        return None
    return {key: value for key, value in metadata.items() if key != API_KEY_LAST_USED_FIELD}


def connector_preference_snapshot(
    actor: User, connector: Connector, provider: str
) -> LiveConnectorPreferenceSnapshot:
    raw = json.dumps(
        {
            "metadata": _chosen_metadata(connector),
            "credentials": connector.credentials_encrypted,
            "active_provider": read_live_preferences(actor.live_preferences).provider,
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )
    return LiveConnectorPreferenceSnapshot(
        connector_id=connector.id,
        connector_type=connector.connector_type,
        status=connector.status,
        provider=provider,
        stored_digest=hashlib.sha256(raw.encode("utf-8")).hexdigest(),
    )


async def locked_live_connector(
    db: AsyncSession,
    actor_id: UUID,
    provider_id: str,
    *,
    locate: Callable[[User, str], Awaitable[Connector]],
) -> tuple[User, Connector]:
    actor = await UserRepository(db).get_by_id_for_preference_update(actor_id)
    if actor is None or actor.id != actor_id or not actor.is_active or actor.is_deleted:
        raise AuthorizationError(detail={"error_code": "FORBIDDEN"})
    selected = await locate(actor, provider_id)
    connector = await db.scalar(
        select(Connector)
        .where(
            Connector.id == selected.id,
            Connector.user_id == actor_id,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if (
        connector is None
        or connector.user_id != actor_id
        or connector.status != ConnectorStatus.ACTIVE
        or ConnectorType(connector.connector_type) not in live_connector_types()
        or connector_provider(ConnectorType(connector.connector_type)).provider_id != provider_id
    ):
        raise ResourceConflictError("live connector", detail={"error_code": "STALE_STATE"})
    return actor, connector


def _refuse_other_state(
    actor: User,
    connector: Connector,
    provider_id: str,
    expected: LiveConnectorPreferenceSnapshot | None,
) -> None:
    """Refuse a state the person did not approve, when they approved one."""
    if (
        expected is not None
        and connector_preference_snapshot(actor, connector, provider_id) != expected
    ):
        raise ResourceConflictError("live connector", detail={"error_code": "STALE_STATE"})


def _with_settings(connector: Connector, desired: LiveConnectorSettings) -> dict[str, object]:
    """The connector's CURRENT metadata carrying ``desired`` (a new dict — the JSONB rule)."""
    return write_session_budget(
        write_models(
            connector.connector_metadata,
            desired.model,
            LiveModelSettings(**desired.model_dump(exclude={"model"})),
        ),
        desired.session_budget_eur,
    )


async def update_live_connector_settings(
    db: AsyncSession,
    actor_id: UUID,
    provider_id: str,
    desired: LiveConnectorSettings,
    *,
    locate: Callable[[User, str], Awaitable[Connector]],
    authorize: Callable[[], Awaitable[None]],
    validate: Callable[[User, Connector, LiveConnectorSettings], Awaitable[None]],
    expected: LiveConnectorPreferenceSnapshot | None = None,
    receipt: PreferenceWriteReceipt | None = None,
) -> Connector:
    """Judge the settings with the provider, then write them on the state it judged.

    Args:
        db: The caller's session. Its transaction is COMMITTED before the provider is
            asked, and again with the write.
        actor_id: The account the connector belongs to.
        provider_id: The live provider whose connector changes.
        desired: The settings to store.
        locate: Finds the actor's active connector of a provider.
        authorize: Refuses when the operator withdrew the capability; asked after each
            lock wait.
        validate: Asks the provider. Called with no transaction open, and leaves none.
        expected: The state a person approved; any other state is refused.
        receipt: Told what was committed.

    Returns:
        The connector as stored.

    Raises:
        ResourceConflictError: The state is not the one approved, or the key changed
            while the provider judged the settings with the former one.
    """
    actor, connector = await locked_live_connector(db, actor_id, provider_id, locate=locate)
    _refuse_other_state(actor, connector, provider_id, expected)
    preferences = {**(actor.live_preferences or {}), "provider": provider_id}
    if (
        _with_settings(connector, desired) == connector.connector_metadata
        and preferences == actor.live_preferences
    ):
        if receipt is not None:
            receipt.committed, receipt.no_op = True, True
        return connector
    await authorize()
    judged = (connector.id, connector.credentials_encrypted)
    await db.commit()
    await validate(actor, connector, desired)

    actor, connector = await locked_live_connector(db, actor_id, provider_id, locate=locate)
    _refuse_other_state(actor, connector, provider_id, expected)
    if (connector.id, connector.credentials_encrypted) != judged:
        raise ResourceConflictError("live connector", detail={"error_code": "STALE_STATE"})
    await authorize()
    # Merged into what is stored NOW: the stamp, another model's settings and a reflex
    # saved while the provider answered are kept.
    connector.connector_metadata = _with_settings(connector, desired)
    actor.live_preferences = {**(actor.live_preferences or {}), "provider": provider_id}
    db.add(actor)
    await db.commit()
    if receipt is not None:
        receipt.committed = True
    return connector
