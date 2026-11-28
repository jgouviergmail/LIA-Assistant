"""Composition root for installed training policies; common execution owns no scenario rules."""

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from types import MappingProxyType
from typing import Protocol, get_args
from uuid import UUID

from langchain_core.messages import HumanMessage, SystemMessage
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.training import PracticeLanguage
from src.domains.feature_switches.registry import PlatformCapability
from src.domains.system_settings.models import SystemSettingKey
from src.domains.training import language_quarter, theatre
from src.domains.training.errors import refuse
from src.domains.training.evidence import Evidence
from src.domains.training.feedback import Feedback, validate_feedback
from src.domains.training.live_offers import assert_language_voices, assert_rehearsal_providers
from src.domains.training.models import TrainingAttempt
from src.domains.training.run_schemas import RunRequest
from src.domains.training.schemas import AttemptContent, Preparation
from src.domains.training.types import TrainingFeature, TrainingSlot

#: Every answer a training call can return, before any public lookup.
TrainingAnswer = theatre.TheatreAnswer | language_quarter.LanguageAnswer


class MessagesFor(Protocol):
    """Renders one written call, its ``omitted`` earliest turns left out (``history_window``)."""

    def __call__(
        self, purpose: str, content: AttemptContent, language: str, *, omitted: int = 0
    ) -> list[SystemMessage | HumanMessage]: ...


@dataclass(frozen=True)
class TrainingPolicy:
    """Feature-owned authority, versioned words and coach validation at the common boundary."""

    feature: TrainingFeature
    capability: PlatformCapability
    setting_key: SystemSettingKey
    prompt_version: Callable[[], str]
    retention_seconds: Callable[[], int]
    creations_per_day: Callable[[], int]
    slot_for: Callable[[str], TrainingSlot]
    messages_for: MessagesFor
    live_prompt: Callable[[AttemptContent, str], str]
    read_answer: Callable[[str, str, AttemptContent], TrainingAnswer]
    #: Checks a call before capacity and stages its private input; True when content changed.
    admit: Callable[[AsyncSession, TrainingAttempt, AttemptContent, RunRequest], Awaitable[bool]]
    #: Checks what a start needs and adds what a session opens with; True when content changed.
    begin: Callable[[AttemptContent, datetime], bool]
    #: Freezes server-owned facts into a preparation before it is stored.
    resolve_preparation: Callable[[AsyncSession, UUID, Preparation], Awaitable[Preparation]]
    #: Whether what the coach prepared before the start (a card, a set) fits an edited preparation.
    keeps_preparation: Callable[[Preparation, Preparation], bool]
    #: Theatre coaching only: a language debrief is checked where it is published.
    validate_feedback: Callable[[Feedback, list[Evidence]], Feedback] | None
    assert_complete: Callable[[], None]
    sources: frozenset[str]

    purposes: frozenset[str]
    #: The calls a preparation alone renders, measured against their windows before it is
    #: stored (``scene_fit``). A help needs the person's question; its scene is a partner's.
    scene_purposes: frozenset[str]
    dialogue: Callable[[list[Evidence]], list[Evidence]]
    create_fingerprint: str

    def require_preparation(self, form: Preparation) -> None:
        """Validate the feature and currently offered target before any new preparation or source read."""
        if (form.immersion is not None) != (self.feature == TrainingFeature.LANGUAGE):
            refuse("training_feature_conflict", 422)
        if form.immersion is not None and form.immersion.language not in get_args(PracticeLanguage):
            refuse("language_target_unavailable", 422)

    def require_purpose(self, purpose: str) -> None:
        """An installed slot on a different feature cannot authorize spending."""
        if purpose not in self.purposes:
            refuse("training_transition_refused")

    def require_source(self, kind: str) -> None:
        """A consumer must declare a source before it may read or adopt it."""
        if kind not in self.sources:
            refuse("training_source_unavailable")


POLICIES: Mapping[TrainingFeature, TrainingPolicy] = MappingProxyType(
    {
        TrainingFeature.LANGUAGE: TrainingPolicy(
            feature=TrainingFeature.LANGUAGE,
            capability=PlatformCapability.LANGUAGE_QUARTER,
            setting_key=SystemSettingKey.CAPABILITY_LANGUAGE_QUARTER_ENABLED,
            prompt_version=lambda: language_quarter.POLICY_VERSION,
            retention_seconds=lambda: settings.training_retention_seconds,
            creations_per_day=lambda: settings.language_creations_per_day,
            slot_for=language_quarter.slot_for,
            messages_for=language_quarter.messages_for,
            live_prompt=language_quarter.live_prompt,
            read_answer=language_quarter.read_answer,
            admit=language_quarter.admit,
            begin=language_quarter.begin,
            resolve_preparation=language_quarter.resolve_preparation,
            keeps_preparation=language_quarter.keeps_preparation,
            validate_feedback=None,
            assert_complete=language_quarter.assert_pack,
            purposes=frozenset({"actor", "prepare", "help", "feedback"}),
            scene_purposes=frozenset({"actor", "prepare", "feedback"}),
            sources=frozenset({"none"}),
            dialogue=language_quarter.eligible_dialogue,
            create_fingerprint="create/language",
        ),
        TrainingFeature.THEATRE: TrainingPolicy(
            feature=TrainingFeature.THEATRE,
            capability=PlatformCapability.THEATRE,
            setting_key=SystemSettingKey.CAPABILITY_THEATRE_ENABLED,
            prompt_version=lambda: settings.theatre_prompt_version,
            retention_seconds=lambda: settings.training_retention_seconds,
            creations_per_day=lambda: settings.training_creations_per_day,
            slot_for=theatre.slot_for,
            messages_for=theatre.messages_for,
            live_prompt=theatre.live_prompt,
            read_answer=theatre.read_answer,
            admit=theatre.admit,
            begin=theatre.begin,
            resolve_preparation=theatre.resolve_preparation,
            keeps_preparation=theatre.keeps_preparation,
            validate_feedback=validate_feedback,
            assert_complete=theatre.assert_scenario_completeness,
            purposes=frozenset({"actor", "feedback", "research_before", "research_during"}),
            scene_purposes=frozenset({"actor", "feedback", "research_before"}),
            dialogue=lambda evidence: evidence,
            create_fingerprint="create",
            sources=frozenset({"none", "volunteered", "workboard_ticket"}),
        ),
    }
)


def training_policy(feature: TrainingFeature) -> TrainingPolicy:
    """An unknown feature is refused, never routed through another consumer's switch."""
    return POLICIES[feature]


def assert_training_policies() -> None:
    """Fail startup when any installed consumer lacks its explicit policy.

    Also when a registered Live provider could rehearse only on the person's own
    agent: the voice offer serves every provider, so each must be able to. And
    when one leaves unsaid what voice a practised language is spoken with.
    """
    if set(POLICIES) != set(TrainingFeature):
        raise ValueError("training_policy_registry_incomplete")
    assert_rehearsal_providers()
    assert_language_voices()
    for feature, policy in POLICIES.items():
        if policy.feature != feature or policy.slot_for("actor") == policy.slot_for("feedback"):
            raise ValueError("training_policy_incoherent")
        if not policy.scene_purposes or not policy.scene_purposes <= policy.purposes:
            raise ValueError("training_policy_incoherent")
        policy.assert_complete()
