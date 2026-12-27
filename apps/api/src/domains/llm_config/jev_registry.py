"""Every shipped Jev integration has one switch and one configuration slot."""

from dataclasses import KW_ONLY, dataclass
from enum import StrEnum

from src.core.constants import (
    JEV_OBSERVATION_WINDOW_DAYS,
    JEV_PASSAGE_RERANK_OBSERVED_SEARCHES,
)
from src.domains.llm_config.constants import LLM_TYPES_REGISTRY
from src.domains.system_settings.models import SystemSettingKey


class JevUsage(StrEnum):
    """Shipped, independently switchable decision points."""

    MEETING_TEMPLATE = "meeting_template"
    RADIO_VERIFICATION = "radio_verification"
    CONSULTATION_PATH = "consultation_path"
    CONSULTATION_BOUNDED = "consultation_bounded"
    HITL_EXCLUSION = "hitl_exclusion"
    MEMORY_REFERENCE_PRESENCE = "memory_reference_presence"
    HITL_REJECTION = "hitl_rejection"
    PARAMETER_KIND = "parameter_kind"
    EMAIL_CLASSIFICATION = "email_classification"
    EVENT_CLASSIFICATION = "event_classification"
    EXECUTION_MODE = "execution_mode"
    NEWS_CATEGORIES = "news_categories"
    MEMORY_PIN = "memory_pin"
    STORY_REPEAT = "story_repeat"
    PSYCHE_APPRAISAL = "psyche_appraisal"
    PASSAGE_RERANK_OBSERVATION = "passage_rerank_observation"
    PASSAGE_RERANK = "passage_rerank"
    MEMORY_SELECTION = "memory_selection"


@dataclass(frozen=True, slots=True)
class ObservationWindow:
    """How much a PROVISIONAL observation must see before its screen says « OK ».

    The administration decides from it whether to apply what was observed: « OK » once the
    UTC days counted from the first observation, that day and today included, reach
    ``days`` (« day 7 of 7 »), or once ``operations`` operations were observed, whichever
    comes first (``jev_admin.observation_window``).

    Attributes:
        days: UTC days from the first observation, both ends included.
        operations: Operations observed.
    """

    days: int
    operations: int


@dataclass(frozen=True)
class JevUsageSpec:
    """One usage's routing, configuration, translated presentation and stored thresholds.

    ``thresholds_key`` names the row holding the stored values of its gates; the gates
    themselves are declared in ``jev_gates.py``, which holds one list per usage.

    ``concluded_outcomes`` names the outcome codes under which the usage files an
    operation whose JEV answer was APPLIED (an observing usage's: an answer it kept
    beside what LIA decided). Every other code is a doubt a threshold refused or a
    failure: the statistics sum the two apart (``jev_statistics_read``), so the
    administration can tell a usage that concludes from one that pays without
    concluding. The words are the consumers' own: a guard holds each one spelled where
    its usage files it.

    ``observes`` says the usage only OBSERVES: JEV's answer is never applied, it is
    compared with what LIA decides itself, gate by gate (``JevGate.compared``), at a
    threshold the administration moves before anyone decides to apply it.

    ``observation_window`` is set on an observation kept only until a decision: its screen
    counts towards « OK » (the passage reranking observes before its application usage is
    switched on, owner decision 2026-12-18).

    ``tallies`` names what the usage counts of its own work, a day at a time, beyond how
    its operations ended (``jev_statistics_sink.count_jev_tally``): sums the analysis
    made after the fact reads on the administration screen, when no observation ran
    first (owner decision 2026-12-23). A tally the entry does not name is not stored.
    """

    setting_key: SystemSettingKey
    llm_type: str
    label_key: str
    thresholds_key: SystemSettingKey
    _: KW_ONLY
    concluded_outcomes: frozenset[str]
    observes: bool = False
    observation_window: ObservationWindow | None = None
    tallies: tuple[str, ...] = ()


_SELECTED = frozenset({"selected"})
_OBSERVED = frozenset({"observed"})
_CLASSIFIED = frozenset({"classified"})

JEV_USAGES: dict[JevUsage, JevUsageSpec] = {
    JevUsage.MEETING_TEMPLATE: JevUsageSpec(
        SystemSettingKey.JEV_MEETING_TEMPLATE_ENABLED,
        "meeting_template_selection",
        "settings.admin.jev.usages.meeting_template",
        SystemSettingKey.JEV_MEETING_TEMPLATE_THRESHOLDS,
        concluded_outcomes=frozenset({"success"}),
    ),
    JevUsage.RADIO_VERIFICATION: JevUsageSpec(
        SystemSettingKey.JEV_RADIO_VERIFICATION_ENABLED,
        "jev_radio_verification",
        "settings.admin.jev.usages.radio_verification",
        SystemSettingKey.JEV_RADIO_VERIFICATION_THRESHOLDS,
        concluded_outcomes=frozenset({"verified"}),
    ),
    JevUsage.CONSULTATION_PATH: JevUsageSpec(
        SystemSettingKey.JEV_CONSULTATION_PATH_ENABLED,
        "jev_consultation_path",
        "settings.admin.jev.usages.consultation_path",
        SystemSettingKey.JEV_CONSULTATION_PATH_THRESHOLDS,
        concluded_outcomes=_SELECTED,
    ),
    JevUsage.CONSULTATION_BOUNDED: JevUsageSpec(
        SystemSettingKey.JEV_CONSULTATION_BOUNDED_ENABLED,
        "jev_consultation_bounded",
        "settings.admin.jev.usages.consultation_bounded",
        SystemSettingKey.JEV_CONSULTATION_BOUNDED_THRESHOLDS,
        concluded_outcomes=_SELECTED,
    ),
    JevUsage.HITL_EXCLUSION: JevUsageSpec(
        SystemSettingKey.JEV_HITL_EXCLUSION_ENABLED,
        "jev_hitl_exclusion",
        "settings.admin.jev.usages.hitl_exclusion",
        SystemSettingKey.JEV_HITL_EXCLUSION_THRESHOLDS,
        concluded_outcomes=_SELECTED,
    ),
    JevUsage.MEMORY_REFERENCE_PRESENCE: JevUsageSpec(
        SystemSettingKey.JEV_MEMORY_REFERENCE_PRESENCE_ENABLED,
        "jev_memory_reference_presence",
        "settings.admin.jev.usages.memory_reference_presence",
        SystemSettingKey.JEV_MEMORY_REFERENCE_PRESENCE_THRESHOLDS,
        # A confident « preserve » is an answer too: only a doubt is none.
        concluded_outcomes=frozenset({"no_references", "references_preserved"}),
    ),
    JevUsage.HITL_REJECTION: JevUsageSpec(
        SystemSettingKey.JEV_HITL_REJECTION_ENABLED,
        "jev_hitl_rejection",
        "settings.admin.jev.usages.hitl_rejection",
        SystemSettingKey.JEV_HITL_REJECTION_THRESHOLDS,
        concluded_outcomes=_SELECTED,
    ),
    JevUsage.PARAMETER_KIND: JevUsageSpec(
        SystemSettingKey.JEV_PARAMETER_KIND_ENABLED,
        "jev_parameter_kind",
        "settings.admin.jev.usages.parameter_kind",
        SystemSettingKey.JEV_PARAMETER_KIND_THRESHOLDS,
        concluded_outcomes=frozenset({"accepted", "refused"}),
    ),
    JevUsage.EMAIL_CLASSIFICATION: JevUsageSpec(
        SystemSettingKey.JEV_EMAIL_CLASSIFICATION_ENABLED,
        "jev_email_classification",
        "settings.admin.jev.usages.email_classification",
        SystemSettingKey.JEV_EMAIL_CLASSIFICATION_THRESHOLDS,
        concluded_outcomes=_CLASSIFIED,
    ),
    JevUsage.EVENT_CLASSIFICATION: JevUsageSpec(
        SystemSettingKey.JEV_EVENT_CLASSIFICATION_ENABLED,
        "jev_event_classification",
        "settings.admin.jev.usages.event_classification",
        SystemSettingKey.JEV_EVENT_CLASSIFICATION_THRESHOLDS,
        concluded_outcomes=_CLASSIFIED,
    ),
    JevUsage.EXECUTION_MODE: JevUsageSpec(
        SystemSettingKey.JEV_EXECUTION_MODE_ENABLED,
        "jev_execution_mode",
        "settings.admin.jev.usages.execution_mode",
        SystemSettingKey.JEV_EXECUTION_MODE_THRESHOLDS,
        # The engine's own verdicts (``engine_resolution.SHAPE_VERDICTS`` but the missing
        # one): this domain cannot import them, a test holds the two equal.
        concluded_outcomes=frozenset(
            {"direct", "computed", "cross_check", "open_ended", "named_in_text"}
        ),
    ),
    JevUsage.NEWS_CATEGORIES: JevUsageSpec(
        SystemSettingKey.JEV_NEWS_CATEGORIES_ENABLED,
        "jev_news_categories",
        "settings.admin.jev.usages.news_categories",
        SystemSettingKey.JEV_NEWS_CATEGORIES_THRESHOLDS,
        concluded_outcomes=frozenset({"labelled"}),
    ),
    JevUsage.MEMORY_PIN: JevUsageSpec(
        SystemSettingKey.JEV_MEMORY_PIN_ENABLED,
        "jev_memory_pin",
        "settings.admin.jev.usages.memory_pin",
        SystemSettingKey.JEV_MEMORY_PIN_THRESHOLDS,
        concluded_outcomes=frozenset({"lasting", "passing"}),
    ),
    JevUsage.STORY_REPEAT: JevUsageSpec(
        SystemSettingKey.JEV_STORY_REPEAT_ENABLED,
        "jev_story_repeat",
        "settings.admin.jev.usages.story_repeat",
        SystemSettingKey.JEV_STORY_REPEAT_THRESHOLDS,
        concluded_outcomes=_OBSERVED,
        observes=True,
    ),
    JevUsage.PSYCHE_APPRAISAL: JevUsageSpec(
        SystemSettingKey.JEV_PSYCHE_APPRAISAL_ENABLED,
        "jev_psyche_appraisal",
        "settings.admin.jev.usages.psyche_appraisal",
        SystemSettingKey.JEV_PSYCHE_APPRAISAL_THRESHOLDS,
        concluded_outcomes=_OBSERVED,
        observes=True,
    ),
    # The same request and the same reading in both forms, so one slot: the observation
    # keeps the shipped order and compares, the application serves JEV's order.
    JevUsage.PASSAGE_RERANK_OBSERVATION: JevUsageSpec(
        SystemSettingKey.JEV_PASSAGE_RERANK_OBSERVATION_ENABLED,
        "jev_passage_rerank",
        "settings.admin.jev.usages.passage_rerank_observation",
        SystemSettingKey.JEV_PASSAGE_RERANK_OBSERVATION_THRESHOLDS,
        concluded_outcomes=_OBSERVED,
        observes=True,
        observation_window=ObservationWindow(
            days=JEV_OBSERVATION_WINDOW_DAYS, operations=JEV_PASSAGE_RERANK_OBSERVED_SEARCHES
        ),
    ),
    JevUsage.PASSAGE_RERANK: JevUsageSpec(
        SystemSettingKey.JEV_PASSAGE_RERANK_ENABLED,
        "jev_passage_rerank",
        "settings.admin.jev.usages.passage_rerank",
        SystemSettingKey.JEV_PASSAGE_RERANK_THRESHOLDS,
        concluded_outcomes=frozenset({"reranked"}),
    ),
    # One request and one reading in both forms, so one slot: the observation serves
    # today's profile and compares, the application adds the facts the judge keeps to
    # what the search serves (plan 2026-12-22).
    JevUsage.MEMORY_SELECTION: JevUsageSpec(
        SystemSettingKey.JEV_MEMORY_SELECTION_ENABLED,
        "jev_memory_selection",
        "settings.admin.jev.usages.memory_selection",
        SystemSettingKey.JEV_MEMORY_SELECTION_THRESHOLDS,
        concluded_outcomes=frozenset({"judged"}),
        tallies=("added_facts", "passing_facts_recalled", "safety_alerts"),
    ),
}


def assert_jev_registry_complete() -> None:
    """Refuse a usage without a switch, an unregistered decision slot, or a usage
    that names no outcome it concludes on."""
    slots = {
        key for key, meta in LLM_TYPES_REGISTRY.items() if meta.required_kind.value == "decision"
    }
    keys = {spec.setting_key for spec in JEV_USAGES.values()}
    thresholds = [spec.thresholds_key for spec in JEV_USAGES.values()]
    if (
        set(JEV_USAGES) != set(JevUsage)
        or {spec.llm_type for spec in JEV_USAGES.values()} != slots
        or len(keys) != len(JEV_USAGES)
        or len(thresholds) != len(set(thresholds))
    ):
        raise RuntimeError("Jev usage registry is incomplete or has shared switches")
    silent = sorted(
        usage.value for usage, spec in JEV_USAGES.items() if not spec.concluded_outcomes
    )
    if silent:
        raise RuntimeError(f"Jev usages naming no concluded outcome: {silent}")


assert_jev_registry_complete()
