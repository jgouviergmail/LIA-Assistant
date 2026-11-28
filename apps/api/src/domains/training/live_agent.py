"""An empty rehearsal agent, isolated from the person's own, for any agent-bound provider.

A provider whose sessions run on an agent of the person's (``AgentSyncing``)
never runs a rehearsal on it: its tools, knowledge, callbacks or memory would
receive words meant for nobody else. It builds an EMPTY agent of LIA's own
instead (``IsolatedAgents``) — which provider does not matter here, nor is it
named. The resource holds no exercise words; those travel in the connection's
override. It speaks the REHEARSAL's language, written at every start and read
back before any credential: a language session's practised one, the person's
agent's own for a Theatre rehearsal (production 2026-11-20: copied from a French
agent alone, every English session was refused). The VOICE it speaks it with is
written and read back the same way (heard 2026-11-25: the person's French voice
spoke Spanish with a French accent). A committed creation marker
and the native Live work claim prevent a blind retry after an unknown provider
outcome; the agent is proven empty before any credential is issued.

The record names a resource of the VENDOR's, which its portal can remove: an
agent the workspace no longer holds is built again (production 2026-11-18: two
were deleted there and every start died on a server error), while a provider
that fails is the provider's refusal, said to the person.
"""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, replace
from typing import NoReturn
from uuid import uuid4

import structlog
from sqlalchemy import cast, func, update
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.i18n_live import get_live_phrases
from src.core.i18n_types import Language
from src.domains.connectors.models import Connector, ConnectorStatus
from src.domains.live.binding import quarantine_uncertain
from src.domains.live.errors import raise_live_agent_not_ready, raise_live_provider_refused
from src.domains.live.providers import (
    IsolatedAgents,
    LiveAgentGone,
    LiveAgentNotReady,
    LiveSetupInputs,
)
from src.domains.training.errors import refuse
from src.infrastructure.observability.metrics_live import live_mint_total
from src.infrastructure.streaming.reservation_work import require_live_work
from src.infrastructure.utils.request_outcome import outcome_unknown

logger = structlog.get_logger(__name__)

_METADATA_KEY = "training_live_agent"


@dataclass(frozen=True, slots=True)
class _Workspace:
    """Whose agents are built, and how a refusal is said to that person."""

    provider: IsolatedAgents
    provider_id: str
    api_key: str
    language: str
    #: The language the rehearsal speaks; None keeps the person's agent's own.
    rehearsal_language: Language | None
    #: The voice it speaks that language with; None keeps the person's agent's own.
    rehearsal_voice: str | None

    @property
    def description(self) -> str:
        """What the provider's portal shows under the agent, in the person's language."""
        return get_live_phrases(self.language)["rehearsal_agent_description"]

    @asynccontextmanager
    async def asked(self) -> AsyncIterator[None]:
        """One provider operation, its failure said as the provider's refusal.

        What the operation says of the AGENT passes through to its caller (gone,
        not ready). A cancellation, or a failure that got no answer, quarantines
        the live work before it leaves; any other failure is a refusal the
        person reads — never a server error.
        """
        try:
            yield
        except asyncio.CancelledError as exc:
            await quarantine_uncertain(exc)
            raise
        except LiveAgentGone, LiveAgentNotReady:
            raise
        except Exception as exc:
            await quarantine_uncertain(exc)
            live_mint_total.labels(provider=self.provider_id, outcome="provider_error").inc()
            logger.warning(
                "training_live_agent_failed",
                provider=self.provider_id,
                error_type=type(exc).__name__,
            )
            raise_live_provider_refused(self.language, type(exc).__name__)


def _state_of(connector: Connector) -> dict[str, object]:
    """The connector's record of its rehearsal agent, or an empty one."""
    state = (connector.connector_metadata or {}).get(_METADATA_KEY)
    return {str(key): value for key, value in state.items()} if isinstance(state, dict) else {}


async def _remember(db: AsyncSession, connector: Connector, state: dict[str, object]) -> None:
    """Merge only our resource marker; preserve concurrent native connector preferences."""
    await db.execute(
        update(Connector)
        .where(Connector.id == connector.id, Connector.user_id == connector.user_id)
        .values(
            connector_metadata=func.coalesce(Connector.connector_metadata, cast({}, JSONB)).op(
                "||"
            )({_METADATA_KEY: state})
        )
        .execution_options(synchronize_session=False)
    )
    await db.commit()


async def _create(
    db: AsyncSession, connector: Connector, workspace: _Workspace, source_agent_id: str
) -> str:
    """Create the agent once, under a committed marker; an unknown outcome is never retried."""
    marker = uuid4().hex
    await _remember(db, connector, {"status": "creating", "marker": marker})
    await require_live_work()
    async with workspace.asked():
        try:
            identity = await workspace.provider.create_isolated_agent(
                workspace.api_key,
                source_agent_id,
                f"LIA rehearsal {marker}",
                workspace.description,
                language=workspace.rehearsal_language,
                voice=workspace.rehearsal_voice,
            )
        except Exception as exc:
            # An answered « no » created nothing: the marker says so and a later
            # start may build. With no answer it stays « creating ».
            if not outcome_unknown(exc):
                await _remember(db, connector, {"status": "refused", "marker": marker})
            raise
    # Keep the resource coordinate even when a subsequent isolation check refuses it.
    await _remember(db, connector, {"status": "ready", "agent_id": identity, "marker": marker})
    return identity


async def _kept(workspace: _Workspace, source_agent_id: str, agent_id: str) -> bool:
    """Bring the recorded agent to the person's current sound, in the rehearsal's language.

    Returns False when the vendor lost it.

    An agent the portal changed is refused, never written back to empty.
    """
    try:
        async with workspace.asked():
            proven = await workspace.provider.checked_isolated_agent(workspace.api_key, agent_id)
    except LiveAgentGone:
        return False
    if proven is None:
        refuse("training_live_unavailable", 409)
    await require_live_work()
    async with workspace.asked():
        await workspace.provider.refresh_isolated_agent(
            workspace.api_key,
            source_agent_id,
            agent_id,
            workspace.description,
            language=workspace.rehearsal_language,
            voice=workspace.rehearsal_voice,
        )
    return True


def _refuse_unproven(provider_id: str, target: Language | None) -> NoReturn:
    """Refuse an agent the final proof did not pass.

    Isolation is already proven by then (kept, or just built empty): what the
    proof with a ``target`` refuses is a language, or the voice it is spoken
    with, that the vendor did not keep. LIA wrote both a moment ago, so it is
    said apart, and logged.

    Raises:
        BaseAPIException: ``language_live_agent_language`` with a target,
            ``training_live_unavailable`` without.
    """
    if target:
        logger.warning("training_live_agent_language_not_kept", provider=provider_id)
        refuse("language_live_agent_language", 409)
    refuse("training_live_unavailable", 409)


async def prepare_rehearsal_agent(
    db: AsyncSession,
    connector: Connector,
    provider: IsolatedAgents,
    api_key: str,
    inputs: LiveSetupInputs,
    *,
    provider_id: str,
    language: str,
    target: Language | None = None,
    voice: str | None = None,
) -> LiveSetupInputs:
    """Provision once under native ownership; verify isolation before issuing any credential.

    Args:
        db: The session the connector's record is written through.
        connector: The person's connector of ``provider``.
        provider: The provider building the empty agent.
        api_key: The person's key.
        inputs: The rehearsal's setup, naming the person's agent as its model.
        provider_id: The provider's name on the wire (metrics and logs).
        language: The person's language, for a refusal they read.
        target: The language the rehearsal speaks (a language session's
            practised one): the agent is written in it, then proven to speak
            it. None keeps the person's agent's own (a Theatre rehearsal).
        voice: The voice it speaks that language with (``live_voice``): written
            and proven the same way. None keeps the person's agent's own.

    Returns:
        The setup naming the empty agent instead, with its engine's dialect.

    Raises:
        LiveRefusedError: The person's own agent is theirs to publish, or the
            provider failed (``agent_unpublished``, ``provider_refused``).
        BaseAPIException: The rehearsal agent cannot serve
            (``training_live_unavailable``), or the vendor did not keep the
            language or the voice just written (``language_live_agent_language``).
    """
    await db.refresh(connector)
    state = _state_of(connector)
    if connector.status != ConnectorStatus.ACTIVE or state.get("status") == "creating":
        refuse("training_live_unavailable", 409)
    await db.commit()
    await require_live_work()
    workspace = _Workspace(provider, provider_id, api_key, language, target, voice)
    recorded = state.get("agent_id")
    agent_id = recorded if isinstance(recorded, str) and recorded else None
    try:
        if agent_id is not None and not await _kept(workspace, inputs.model, agent_id):
            # Removed on the provider's portal. Nothing of the person's lived
            # there and the record names nothing: another is built.
            logger.info("training_live_agent_rebuilt", provider=provider_id)
            agent_id = None
        if agent_id is None:
            agent_id = await _create(db, connector, workspace, inputs.model)
        async with workspace.asked():
            dialect = await provider.checked_isolated_agent(
                api_key, agent_id, target=target, voice=voice
            )
    except LiveAgentNotReady as refusal:
        # The person's own agent has no version to copy: theirs to publish.
        live_mint_total.labels(provider=provider_id, outcome="agent_not_ready").inc()
        logger.info("training_live_agent_not_ready", provider=provider_id, reason=refusal.reason)
        raise_live_agent_not_ready(language, refusal.reason)
    except LiveAgentGone as gone:
        # Removed between its preparation and its proof: the next start builds.
        live_mint_total.labels(provider=provider_id, outcome="provider_error").inc()
        logger.warning(
            "training_live_agent_failed", provider=provider_id, error_type=type(gone).__name__
        )
        raise_live_provider_refused(language, type(gone).__name__)
    if dialect is None:
        _refuse_unproven(provider_id, target)
    await require_live_work()
    return replace(inputs, model=agent_id, cue_dialect=dialect.name)
