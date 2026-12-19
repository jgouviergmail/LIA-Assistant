"""The rehearsal's voice offer: every native Live provider, read from what it declares.

No provider is named here, on an allowlist or a denylist: the wire is the one the
provider declares (``served_audio_transport``), and a provider whose sessions run
on the person's agent rehearses on an EMPTY agent it builds (``IsolatedAgents``).
The only refusal of a provider is a capability it lacks — an agent-bound
provider unable to build that agent — which the startup assert
(:func:`assert_rehearsal_providers`) keeps from ever being registered.
"""

from dataclasses import dataclass
from typing import Literal, get_args
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.exceptions import AuthorizationError
from src.domains.connectors.models import ConnectorType
from src.domains.feature_switches.guard import require_capability_fresh
from src.domains.feature_switches.registry import PlatformCapability
from src.domains.live.connector_service import LiveConnectorService
from src.domains.live.pricing import is_priced
from src.domains.live.providers import (
    AgentSyncing,
    IsolatedAgents,
    LanguageVoices,
    LiveProvider,
    VoiceLanguageBinding,
    all_providers,
    live_provider_of,
    served_audio_transport,
)
from src.domains.training.errors import refuse
from src.domains.training.workspace_schemas import VoiceOffer
from src.domains.users.models import User


@dataclass(frozen=True)
class TrainingVoiceOffer:
    """Whether a provider can carry a rehearsal, from its declared capabilities alone."""

    provider: str
    qualification: Literal["qualified", "unsupported"]
    refusal: str | None


def rehearses_privately(provider: LiveProvider) -> bool:
    """A provider bound to the person's agent must build an empty one; any other can rehearse."""
    return not isinstance(provider, AgentSyncing) or isinstance(provider, IsolatedAgents)


def voice_offer(provider: LiveProvider) -> TrainingVoiceOffer:
    """Each provider opens an isolated private destination, with no ordinary relay."""
    if rehearses_privately(provider):
        return TrainingVoiceOffer(provider.provider_id, "qualified", None)
    return TrainingVoiceOffer(provider.provider_id, "unsupported", "training_live_unsupported")


def require_voice_offer(provider: LiveProvider) -> None:
    """Refuse a provider that could only rehearse on the person's own agent."""
    offer = voice_offer(provider)
    if offer.refusal is not None:
        refuse(offer.refusal, 409)


def assert_rehearsal_providers() -> None:
    """Fail startup when a registered provider could only rehearse on the person's agent."""
    lacking = sorted(p.provider_id for p in all_providers() if not rehearses_privately(p))
    if lacking:
        raise ValueError(f"training_live_provider_without_isolated_agent:{','.join(lacking)}")


def names_language_voices(provider: LiveProvider) -> bool:
    """Whether a provider says what voice a session in a practised language speaks with.

    It DECLARES how its voices relate to a language (``voice_language``): free of
    one, or bound to one — and it names the voice of such a session
    (``LanguageVoices``), on the language where its voices are bound to one, on
    the played character's gender everywhere. A provider that leaves either
    unsaid would hand every language session the person's everyday voice: its
    accent, and one gender for every character.
    """
    binding = getattr(provider, "voice_language", None)
    return binding in get_args(VoiceLanguageBinding) and isinstance(provider, LanguageVoices)


def assert_language_voices() -> None:
    """Fail startup when a registered provider leaves the voice of a practised language unsaid."""
    lacking = sorted(p.provider_id for p in all_providers() if not names_language_voices(p))
    if lacking:
        raise ValueError(f"training_live_provider_without_language_voice:{','.join(lacking)}")


async def read_voice_offer(db: AsyncSession, owner: UUID, enabled: bool) -> VoiceOffer:
    """Inspect the selected native connector without minting, discovery or a rate-limit write."""
    if not enabled:
        return VoiceOffer(reason="training_live_disabled")
    try:
        await require_capability_fresh(db, PlatformCapability.LIVE)
    except AuthorizationError:
        return VoiceOffer(reason="training_live_disabled")
    user = await db.get(User, owner)
    if user is None:
        return VoiceOffer(reason="training_live_unavailable")
    connectors = LiveConnectorService(db)
    connector = await connectors.chosen_connector(user)
    if connector is None:
        return VoiceOffer(reason="training_live_connector_missing")
    chosen = connectors.connector_settings(connector)
    provider = live_provider_of(ConnectorType(connector.connector_type), chosen.model)
    reason = voice_offer(provider).refusal
    # The ordinary Live rule, not a rehearsal list: a tariff-billed model with no
    # tariff never starts (``LiveService._admit``).
    if provider.billing == "tariff" and not is_priced(chosen.model):
        reason = "training_pricing_unavailable"
    return VoiceOffer(
        available=reason is None,
        provider=provider.provider_id,
        model=chosen.model,
        transport=served_audio_transport(provider, "websocket"),
        reason=reason,
    )
