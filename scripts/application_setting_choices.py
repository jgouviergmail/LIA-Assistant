"""Generate backend display vocabulary from the UI translations; --check is a guard.

Only reviewed option keys are projected. Provider-specific options remain owned
by their runtime metadata endpoints, never inferred from translation text.
"""

import argparse
import json
import re
from functools import cache
from importlib import import_module
from pathlib import Path
from typing import get_args

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "apps/api/src/domains/agents/application/setting_choices.json"
PATHS = {
    "language": "native-language-name",
    "color_theme": "settings.theme.themes.{value}.label",
    "icon_style": "settings.theme.icons.{value}",
    "theme": "settings.theme.{value}",
    "font_family": "settings.font.fonts.{value}.label",
    "exchange_rhythm": "settings.usage_preferences.exchange_rhythm.options.{value}.label",
    "document_illustrations": "settings.documents.illustrations.options.{value}.label",
    "document_animations": "settings.documents.animations.options.{value}.label",
    "execution_mode": "executionMode.modes.{value}",
    "voice_stt_mode": "settings.voice_mode.stt_mode_{value}",
    "response_display_mode": "settings.preferences.display_mode.modes.{value}.label",
}
#: Closed values the interface names OUTSIDE the settings patches, which the card
#: of an application operation reads (ADR-410): vocabulary -> (the module and the
#: enum, ``Literal``, set or keyed table that own the values, where the interface
#: words them). A dotted name can never be a setting's field, so no field-keyed
#: reader of the projection meets one.
THING_VOCABULARIES = {
    "memories.category": (
        "src.domains.memories.models",
        "MemoryCategory",
        "memories.categories.{value}",
    ),
    "interests.category": (
        "src.domains.interests.models",
        "InterestCategory",
        "interests.categories.{value}",
    ),
    "interests.feedback": (
        "src.domains.interests.schemas",
        "InterestFeedbackKind",
        "interests.{value}",
    ),
    "habits.status": (
        "src.domains.habits.models",
        "HabitStatus",
        "settings.habits.status.{value}",
    ),
    "habits.day_class": (
        "src.domains.habits.rhythm",
        "DAY_CLASSES",
        "settings.habits.class.{value}",
    ),
    "habits.part": (
        "src.domains.habits.needs",
        "PartOfDay",
        "settings.habits.part.{value}",
    ),
    "routines.condition": (
        "src.domains.scheduled_actions.models",
        "CONDITION_TYPES",
        "scheduled_actions.studio.condition.{value}",
    ),
    "routines.weather_kind": (
        "src.domains.scheduled_actions.condition_schemas",
        "WEATHER_CONDITION_KINDS",
        "scheduled_actions.studio.weather_kind.{value}",
    ),
    "routines.health_metric": (
        "src.domains.scheduled_actions.condition_schemas",
        "HEALTH_CONDITION_METRICS",
        "scheduled_actions.studio.health_metric_option.{value}",
    ),
    "routines.health_unit": (
        "src.domains.scheduled_actions.condition_schemas",
        "HEALTH_CONDITION_METRICS",
        "scheduled_actions.studio.health_unit.{value}",
    ),
    "journals.theme": (
        "src.domains.journals.models",
        "JournalTheme",
        "journals.themes.{value}",
    ),
    "journals.mood": (
        "src.domains.journals.models",
        "JournalEntryMood",
        "journals.moods.{value}",
    ),
    "journals.confidence": (
        "src.domains.journals.models",
        "JournalEntryConfidence",
        "journals.confidence.{value}",
    ),
    "meetings.status": (
        "src.domains.meetings.models",
        "MeetingStatus",
        "meetings.status.{value}",
    ),
    "meetings.engine": (
        "src.domains.meetings.models",
        "MeetingSttEnginePreference",
        "meetings.settings.engine_{value}",
    ),
    "meetings.template_category": (
        "src.core.meeting_templates",
        "TemplateCategory",
        "meetings.templates.category.{value}",
    ),
    "mcp.status": (
        "src.domains.user_mcp.models",
        "UserMCPServerStatus",
        "settings.mcp.status_{value}",
    ),
    "plugins.issue": (
        "src.domains.plugins.schemas",
        "PluginIssueCode",
        "settings.plugins.reasons.{value}",
    ),
    "relations.section": (
        "src.domains.relations.overview_scope",
        "OverviewSection",
        "relations.section_{value}",
    ),
    "relations.direction": (
        "src.domains.relations.overview_scope",
        "OverviewDirection",
        "relations.peer_message_{value}",
    ),
    "relations.role": (
        "src.domains.relations.overview_scope",
        "OverviewRole",
        "relations.event_role_{value}",
    ),
    "relations.provider_section": (
        "src.domains.agents.application.relation_context_schemas",
        "RelationProviderSection",
        "relations.section_{value}",
    ),
    "health.kind": (
        "src.domains.agents.application.health_read_schemas",
        "HealthSampleKind",
        "dashboard.briefing.cards.health.kind_{value}",
    ),
    "discussions.source": (
        "src.domains.shared.discussion_sources",
        "SourceKey",
        "discussions.sources.{value}",
    ),
    "discussions.topic": (
        "src.domains.shared.discussion_sources",
        "SensitiveTopic",
        "discussions.topics.{value}",
    ),
    # A weather alert rule, as the weather alerts settings word it.
    "weather_alerts.metric": (
        "src.domains.weather_alerts.vocabulary",
        "AlertMetric",
        "settings.weather_alerts.metric.{value}",
    ),
    "weather_alerts.window": (
        "src.domains.weather_alerts.vocabulary",
        "AlertWindow",
        "settings.weather_alerts.window.{value}",
    ),
    "weather_alerts.place": (
        "src.domains.weather_alerts.vocabulary",
        "AlertPlace",
        "settings.weather_alerts.place.{value}",
    ),
    "weather_alerts.severity": (
        "src.domains.weather_alerts.vocabulary",
        "AlertSeverity",
        "settings.weather_alerts.severity.{value}",
    ),
}
#: Closed values whose set IS an interface table — what a screen offers, the
#: backend accepting a wider pattern, or a choice the screen composes from
#: several fields — each worded in that table (under ``leaf`` when an option
#: carries more than its label), with the words of values kept beside it:
#: vocabulary -> (the table, {value: path}, leaf).
INTERFACE_TABLES = {
    "meetings.language": (
        "meetings.settings.language_codes",
        {"auto": "meetings.settings.language_auto"},
        "",
    ),
    "mcp.driver": ("settings.mcp.driver.options", {}, "label"),
    "mcp.confirmation": ("settings.mcp.confirmation.server_options", {}, "label"),
    "peers.calendar_level": ("settings.peers.shares.calendar_level", {}, ""),
    "peers.task_level": ("settings.peers.shares.task_level", {}, ""),
    "peers.share": ("settings.peers.shares.badge", {}, ""),
    # Values the screen names one by one, with no table of their own ("" table).
    "peers.domain": (
        "",
        {
            "calendar": "settings.peers.shares.calendar_label",
            "task": "settings.peers.shares.task_label",
        },
        "",
    ),
    "peers.response": (
        "",
        {"accepted": "settings.peers.requests.accept", "declined": "settings.peers.requests.decline"},
        "",
    ),
    "relations.grouping": (
        "",
        {"merge": "relations.merge_action", "split": "relations.merge_undo_short"},
        "",
    ),
    "phone.call_mode": (
        "",
        {
            "delegated": "settings.telephony.identity.call_mode.delegated",
            "direct": "settings.telephony.identity.call_mode.direct",
        },
        "",
    ),
    # The domains the phone may read, named as the screen names them: the
    # register's own domain names, memories (« context ») as « Mémoire » and the
    # search of what was said (« memory ») as « Échanges passés » — the two
    # names `TelephonyIdentitySection` gives them (`DOMAIN_LABEL_KEYS`).
    "phone.domain": (
        "treatments.domains",
        {
            "context": "settings.telephony.identity.domain_memory",
            "memory": "settings.telephony.identity.domain_exchanges",
        },
        "",
    ),
    "workboard.status": ("workboard.columns", {}, ""),
    "workboard.priority": ("workboard.priority", {}, ""),
    "workboard.party": ("workboard.party", {}, ""),
    # The board's lanes that are no category of an account: the one for a ticket
    # filed under nothing, and the two built-in ones the administration holds.
    "workboard.lane": (
        "",
        {
            "unfiled": "workboard.lanes.unfiled",
            "ideas": "workboard.lanes.ideas",
            "bugs": "workboard.lanes.bugs",
        },
        "",
    ),
    # Why a commitment closed, as the commitments screen's two buttons say it.
    "open_loops.closure": (
        "",
        {"api": "settings.open_loops.done_label", "dismissed": "settings.open_loops.dismiss_label"},
        "",
    ),
    # A messaging channel switched on or off, as its settings row says it.
    "channel.state": (
        "",
        {"true": "settings.channels.status_active", "false": "settings.channels.status_inactive"},
        "",
    ),
    # How a Live conversation behaves (the Live settings' own choices).
    "live.end_of_speech": (
        "",
        {
            "calm": "settings.live_mode.end_of_speech_calm",
            "normal": "settings.live_mode.end_of_speech_normal",
            "lively": "settings.live_mode.end_of_speech_lively",
        },
        "",
    ),
    "live.result_delivery": (
        "",
        {
            "interrupt": "settings.live_mode.result_delivery_interrupt",
            "when_idle": "settings.live_mode.result_delivery_when_idle",
        },
        "",
    ),
    # When LIA asks before an MCP tool: always, as the servers declare, or as the
    # instance does (a strategy nobody set — the card reads it as « inherit »).
    "mcp_hitl_required": (
        "",
        {
            "true": "settings.mcp.confirmation.options.always.label",
            "false": "settings.mcp.confirmation.options.as_declared.label",
            "inherit": "settings.mcp.confirmation.options.inherit.label",
        },
        "",
    ),
    # The qualities the image settings name; a vendor's own keeps its spelling.
    "image_generation_default_quality": (
        "",
        {
            "low": "settings.image_generation.quality_low",
            "medium": "settings.image_generation.quality_medium",
            "high": "settings.image_generation.quality_high",
            "standard": "settings.image_generation.quality_standard",
        },
        "",
    ),
}
LOCALES = ("fr", "en", "de", "es", "it", "zh")


@cache
def _locale(language: str) -> dict:
    return json.loads(
        (ROOT / f"apps/web/locales/{language}/translation.json").read_text(
            encoding="utf-8"
        )
    )


def _thing_vocabulary(name: str, normalize_language) -> dict[str, dict[str, str]]:
    """The interface's words for every value of one closed set, by backend language."""
    module, owner_name, path = THING_VOCABULARIES[name]
    owner = getattr(import_module(module), owner_name)
    if isinstance(owner, type):
        values = [member.value for member in owner]  # an enum
    elif get_args(owner):
        values = list(get_args(owner))  # a Literal
    else:
        values = sorted(owner)  # a set of values, or a table keyed by them
    if not values:
        raise ValueError(f"No authoritative values for {name}")
    translations = {}
    for language in LOCALES:
        labels = {}
        for value in values:
            label = _locale(language)
            for key in path.format(value=value).split("."):
                label = label.get(key) if isinstance(label, dict) else None
            if not isinstance(label, str) or not label.strip():
                raise ValueError(f"Missing label: {language}/{name}/{value}")
            labels[value] = label
        translations[normalize_language(language)] = labels
    return translations


def _at(source: dict, path: str) -> object:
    node: object = source
    for key in path.split("."):
        node = node.get(key) if isinstance(node, dict) else None
    return node


def _table_vocabulary(name: str, normalize_language) -> dict[str, dict[str, str]]:
    """The words of every value an interface table offers, and of its kept-aside values."""
    table, beside, leaf = INTERFACE_TABLES[name]
    # No table: the screen names each value at its own path (``beside``).
    offered = _at(_locale("en"), table) if table else {}
    if (table and (not isinstance(offered, dict) or not offered)) or not (offered or beside):
        raise ValueError(f"No interface table for {name}")
    suffix = f".{leaf}" if leaf else ""
    translations = {}
    for language in LOCALES:
        source = _locale(language)
        paths = {**{value: f"{table}.{value}{suffix}" for value in offered}, **beside}
        labels = {}
        for value, path in paths.items():
            label = _at(source, path)
            if not isinstance(label, str) or not label.strip():
                raise ValueError(f"Missing label: {language}/{name}/{value}")
            labels[value] = label
        translations[normalize_language(language)] = labels
    return translations


def render() -> str:
    import sys

    sys.path.insert(0, str(ROOT / "apps/api"))
    from src.core.i18n import normalize_language
    from src.domains.agents.application.schemas import PreferencePatch
    from src.domains.auth.preference_commands import AssistantPreferencePatch

    properties = {
        **PreferencePatch.model_json_schema()["properties"],
        **AssistantPreferencePatch.model_json_schema()["properties"],
    }
    definitions = PreferencePatch.model_json_schema().get("$defs", {})
    choices = {}
    for field, path in PATHS.items():
        prop = properties[field]

        def enums(node):
            if "$ref" in node:
                return enums(definitions[node["$ref"].split("/")[-1]])
            return node.get(
                "enum",
                [value for item in node.get("anyOf", []) for value in enums(item)],
            )

        values = enums(prop)
        if not values:
            raise ValueError(f"No authoritative choices for {field}")
        translations = {}
        for language in LOCALES:
            source = _locale(language)
            labels = {}
            for value in values:
                if path == "native-language-name":
                    language_source = (
                        ROOT / "apps/web/src/i18n/settings.ts"
                    ).read_text(encoding="utf-8")
                    native = re.search(
                        rf"\b{re.escape(value.split('-')[0])}:\s*\{{\s*native:\s*'([^']+)'",
                        language_source,
                    )
                    if native is None:
                        raise ValueError(f"Missing UI language: {value}")
                    label = native.group(1)
                else:
                    label = source
                    for key in path.format(value=value).split("."):
                        label = label[key]
                if not isinstance(label, str) or not label.strip():
                    raise ValueError(f"Missing label: {language}/{field}/{value}")
                labels[value] = label
            translations[normalize_language(language)] = labels
        choices[field] = translations
    choices["__boolean__"] = {}
    for language in LOCALES:
        source = _locale(language)
        choices["__boolean__"][normalize_language(language)] = {
            "true": source["common"]["yes"],
            "false": source["common"]["no"],
        }
    for name in THING_VOCABULARIES:
        choices[name] = _thing_vocabulary(name, normalize_language)
    for name in INTERFACE_TABLES:
        choices[name] = _table_vocabulary(name, normalize_language)
    return json.dumps(choices, ensure_ascii=False, indent=2) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    generated = render()
    if args.check:
        if not TARGET.exists() or TARGET.read_text(encoding="utf-8") != generated:
            raise SystemExit(
                "Setting choice vocabulary drift: run scripts/application_setting_choices.py"
            )
    else:
        TARGET.write_text(generated, encoding="utf-8", newline="\n")
