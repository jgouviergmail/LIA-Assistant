"""Every shipped Jev integration has one switch and one configuration slot."""

from dataclasses import KW_ONLY, dataclass
from enum import StrEnum

from src.domains.llm_config.constants import LLM_TYPES_REGISTRY
from src.domains.system_settings.models import SystemSettingKey


class JevUsage(StrEnum):
    """Shipped, independently switchable decision points."""

    MEETING_TEMPLATE = "meeting_template"
    RADIO_VERIFICATION = "radio_verification"
    CONSULTATION_PATH = "consultation_path"
    CONSULTATION_BOUNDED = "consultation_bounded"
    OBSERVE_MEMORY = "observe_memory"
    OBSERVE_INTERESTS = "observe_interests"
    OBSERVE_JOURNAL = "observe_journal"
    OBSERVE_OPEN_LOOPS = "observe_open_loops"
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


@dataclass(frozen=True)
class JevUsageSpec:
    """One usage's routing, configuration, translated presentation and stored thresholds.

    ``thresholds_key`` is ``None`` for a usage that decides nothing (the observers); the
    gates it stores are declared in ``jev_gates.py``, which checks both lists agree.

    ``concluded_outcomes`` names the outcome codes under which the usage files an
    operation whose JEV answer was APPLIED (an observer's: a verdict it kept beside its
    extractor). Every other code is a doubt a threshold refused or a failure: the
    statistics sum the two apart (``jev_statistics_read``), so the administration can
    tell a usage that concludes from one that pays without concluding. The words are
    the consumers' own: a guard holds each one spelled where its usage files it.

    ``observes`` says the usage only OBSERVES: JEV's answer is never applied, it is
    compared with what LIA decides itself. The extraction observers compare their verdict
    with the extractor's proposal and declare no gate; a usage observing through its own
    gates compares each answer there (``JevGate.compared``), at a threshold the
    administration moves before anyone decides to apply it.
    """

    setting_key: SystemSettingKey
    llm_type: str
    label_key: str
    thresholds_key: SystemSettingKey | None = None
    _: KW_ONLY
    concluded_outcomes: frozenset[str]
    observes: bool = False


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
    JevUsage.OBSERVE_MEMORY: JevUsageSpec(
        SystemSettingKey.JEV_OBSERVE_MEMORY_ENABLED,
        "jev_observe_memory",
        "settings.admin.jev.usages.observe_memory",
        concluded_outcomes=_OBSERVED,
        observes=True,
    ),
    JevUsage.OBSERVE_INTERESTS: JevUsageSpec(
        SystemSettingKey.JEV_OBSERVE_INTERESTS_ENABLED,
        "jev_observe_interests",
        "settings.admin.jev.usages.observe_interests",
        concluded_outcomes=_OBSERVED,
        observes=True,
    ),
    JevUsage.OBSERVE_JOURNAL: JevUsageSpec(
        SystemSettingKey.JEV_OBSERVE_JOURNAL_ENABLED,
        "jev_observe_journal",
        "settings.admin.jev.usages.observe_journal",
        concluded_outcomes=_OBSERVED,
        observes=True,
    ),
    JevUsage.OBSERVE_OPEN_LOOPS: JevUsageSpec(
        SystemSettingKey.JEV_OBSERVE_OPEN_LOOPS_ENABLED,
        "jev_observe_open_loops",
        "settings.admin.jev.usages.observe_open_loops",
        concluded_outcomes=_OBSERVED,
        observes=True,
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
}


def assert_jev_registry_complete() -> None:
    """Refuse a usage without a switch, an unregistered decision slot, or a usage
    that names no outcome it concludes on."""
    slots = {
        key for key, meta in LLM_TYPES_REGISTRY.items() if meta.required_kind.value == "decision"
    }
    keys = {spec.setting_key for spec in JEV_USAGES.values()}
    thresholds = [spec.thresholds_key for spec in JEV_USAGES.values() if spec.thresholds_key]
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
