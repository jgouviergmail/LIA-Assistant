"""The cards of the meeting operations: recordings, minutes, templates, preferences (ADR-410).

A meeting is named by its title; its minutes by the template that writes them
and the sections they hold. What the person approves is what the envelope says
will be written — a template's instructions, a report's new sections, read
whole — and the effects no row shows: what is replaced, what is kept, what is
paid for, what can no longer be done.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from typing import Final

from src.core.i18n_meeting_templates import TEMPLATE_KEYS, get_template_name
from src.core.meeting_templates import TEMPLATE_REF_PATTERN
from src.domains.agents.application.cards.engine import enumerated
from src.domains.agents.application.cards.model import (
    CardContext,
    Consequence,
    Fact,
    Kind,
    Nature,
    OwnWords,
    Show,
    View,
    said_when_false,
    said_when_it_is,
    said_when_positive,
)
from src.domains.agents.application.cards.shared import DOWNLOAD_STARTS, PERMANENT
from src.domains.agents.display.icons import Icons

__all__ = [
    "MEETING_VIEWS",
    "NO_TEMPLATE",
    "kept_audio",
    "participants",
    "report_sections",
    "template_name",
    "template_sections",
]

_FAMILY: Final = "meeting"
#: What a default template never picked stands for (``Fact.nothing``): the automatic choice.
NO_TEMPLATE: Final = "automatic"
#: The shape of a template reference, and the built-ins the reader's language names —
#: both shared contracts of ``core``: the meetings domain imports ``agents``, so
#: reading its own catalogue here would close an import cycle.
_TEMPLATE_REF: Final = re.compile(TEMPLATE_REF_PATTERN)
_BUILTIN: Final = "builtin:"
_NAMED_BUILTINS: Final = frozenset(TEMPLATE_KEYS)

_DELETED: Final = "meeting_delete"
_RETRIED: Final = "meeting_retry"
_DEVICE: Final = "device_recording"
_PREFERENCES: Final = "meeting_preferences"
_PDF: Final = "meeting_pdf_download"
_MAIL: Final = "meeting_email_send"
_REFORMAT: Final = "meeting_reformat"
_REGENERATED: Final = "meeting_regeneration"
_RESTORED: Final = "meeting_report_restore"
_UPDATED: Final = "meeting_report_update"
_CREATED: Final = "meeting_template_create"
_TEMPLATE_EDIT: Final = "meeting_template_update"
_TEMPLATE_REMOVED: Final = "meeting_template_delete"
_TRANSCRIPT: Final = "meeting_transcript_delete"

_AN_IDENTIFIER: Final = "an identifier: the card names the meeting"
_QUEUED: Final = "the act is queued, never done at approval: nothing to read"
_WHOLE: Final = "the minutes' own contents, sent whole: said by the sentence"
_SYNTHESIS_COUNTS: Final = Consequence("card.note.synthesis_counts")


def _lines_of(items: object, line: Callable[[object], str]) -> list[str]:
    if not isinstance(items, list):
        return []
    return [text for item in items if (text := line(item))]


def _bullet(text: object) -> str:
    return f"• {text}" if isinstance(text, str) and text else ""


def _topic(item: object) -> str:
    if not isinstance(item, Mapping):
        return ""
    return f"• {item.get('title')} — {item.get('summary')}"


def _action(item: object) -> str:
    if not isinstance(item, Mapping):
        return ""
    who = ", ".join(str(part) for part in (item.get("owner"), item.get("due_date")) if part)
    return f"• {item.get('description')}" + (f" ({who})" if who else "")


def _turn(item: object) -> str:
    if not isinstance(item, Mapping):
        return ""
    return f"• {item.get('speaker')} : {item.get('text')}"


def _section_lines(section: Mapping[str, object]) -> list[str]:
    """One report section as the minutes read it: its heading, then its content."""
    body = [str(section["paragraph"])] if section.get("paragraph") else []
    body += _lines_of(section.get("bullets"), _bullet)
    body += _lines_of(section.get("topics"), _topic)
    body += _lines_of(section.get("action_items"), _action)
    body += _lines_of(section.get("transcript"), _turn)
    return [str(section.get("label")), *body]


def _records(value: object) -> list[Mapping[str, object]]:
    if not isinstance(value, list) or not all(isinstance(item, Mapping) for item in value):
        raise ValueError("A list that is not a list of records")
    return value


def report_sections(value: object, context: CardContext) -> str:
    """A report's sections, whole: each heading followed by what it will hold."""
    return "\n\n".join("\n".join(_section_lines(section)) for section in _records(value))


def template_sections(value: object, context: CardContext) -> str:
    """A template's sections, one per line: the heading, then what LIA writes in it."""
    return "\n".join(
        f"{section.get('label')} — {section.get('instruction')}" for section in _records(value)
    )


def participants(value: object, context: CardContext) -> str:
    """The people of a meeting by name (their role beside it), or by their speaker label."""
    named = (
        f"{person.get('name') or person.get('label')}"
        + (f" ({person.get('role')})" if person.get("role") else "")
        for person in _records(value)
    )
    return enumerated(named, context)


def template_name(value: object, context: CardContext) -> str:
    """A template a preference points at, by its name — never by its reference.

    A built-in is named in the reader's language — one the catalogue no longer
    holds (a stored preference may outlive it) is said to be a built-in; a
    template of the person's own is said to be one (the envelope names it by
    reference only); none — :data:`NO_TEMPLATE`, what its fact reads an absent
    reference as — is the automatic choice.
    """
    if value == NO_TEMPLATE:
        return context.labels["card.word.automatic_choice"]
    if not isinstance(value, str) or _TEMPLATE_REF.fullmatch(value) is None:
        raise ValueError("A template reference of no known shape")
    if not value.startswith(_BUILTIN):
        return context.labels["card.word.one_of_your_templates"]
    key = value.removeprefix(_BUILTIN)
    if key not in _NAMED_BUILTINS:
        return context.labels["card.word.a_builtin_template"]
    return get_template_name(key, context.language)


def kept_audio(value: object, context: CardContext) -> str:
    """How long the audio stays after processing (« 24 h »); none: deleted at the end."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("A number of hours that is not a whole number")
    if value == 0:
        return context.labels["card.word.audio_not_kept"]
    return context.labels["card.word.hours_count"].format(hours=value)


def _emailed_to(retried: object, context: CardContext) -> str:
    """Where the minutes go when they are e-mailed at the end; nothing otherwise."""
    if not isinstance(retried, Mapping):
        return ""
    preferences = retried.get("preferences_at_confirmation")
    if not isinstance(preferences, Mapping) or preferences.get("auto_email") is not True:
        return ""
    return str(retried.get("account_email") or "")


def _is_the_default(held: bool, removed: object) -> bool:
    """The template that goes is the one the preferences point at."""
    if not isinstance(removed, Mapping):
        return False
    template = removed.get("template")
    reference = template.get("ref") if isinstance(template, Mapping) else None
    return reference is not None and removed.get("default_template_ref") == reference


def _preference(
    field: str,
    label: str,
    kind: Kind,
    *,
    choices: str | None = None,
    words: OwnWords | None = None,
    nothing: str | None = None,
) -> Fact:
    """One meeting preference, said when it changes or when the command names it."""
    return Fact(
        f"{_PREFERENCES}.{field}",
        label,
        kind,
        Show.CHANGED,
        choices=choices,
        words=words,
        asked=f"{_PREFERENCES}.request.{field}",
        nothing=nothing,
    )


def _template(root: str) -> tuple[Fact, ...]:
    """The template a processing will write with, as the confirmation froze it."""
    return (
        Fact(f"{root}.name", "card.label.template", icon=Icons.ARTICLE),
        Fact(f"{root}.sections[*].label", "card.label.sections"),
    )


def _on_action(label: str, action: str, icon: str = Icons.INFO) -> Consequence:
    """What one action of the recorder brings, said for that action alone."""
    return Consequence(label, f"{_DEVICE}.action", said_when_it_is(action), icon)


MEETING_VIEWS: Final[Mapping[str, View]] = {
    "meeting.delete": View(
        nature=Nature.DELETE,
        family=_FAMILY,
        facts=(
            Fact(f"{_DELETED}.title", "card.label.meeting", icon=Icons.MEETING),
            Fact(f"{_DELETED}.audio_files", "card.label.audio_files", Kind.COUNT),
            Fact(f"{_DELETED}.transcript_present", "card.label.with_transcript", Kind.OPTION),
        ),
        consequences=(
            PERMANENT,
            Consequence(
                "card.note.derived_minutes_kept",
                f"{_DELETED}.derived_minutes_kept",
                said_when_positive,
            ),
        ),
    ),
    "meeting.retry": View(
        nature=Nature.RUN,
        family=_FAMILY,
        facts=(
            Fact(f"{_RETRIED}.title", "card.label.meeting", icon=Icons.MEETING),
            Fact(f"{_RETRIED}.status", "card.label.status", Kind.CHOICE, choices="meetings.status"),
            Fact(
                _RETRIED,
                "card.label.emailed_to",
                Kind.OWN,
                words=_emailed_to,
                reads=("account_email", "preferences_at_confirmation.auto_email"),
                icon=Icons.EMAIL,
            ),
        ),
        hidden={
            f"{_RETRIED}.original_workflow": "the usual processing, which the title names",
            f"{_RETRIED}.processing_completed": _QUEUED,
            f"{_RETRIED}.retry_budget_reset": "its attempts start again: part of the act",
        },
        consequences=(Consequence("card.note.processing_counts"),),
    ),
    "meeting_device.control": View(
        nature=Nature.RUN,
        family=_FAMILY,
        facts=(
            Fact(f"{_DEVICE}.action", "card.label.action", Kind.CHOICE, choices="recording_action"),
        ),
        hidden={
            f"{_DEVICE}.device_reported": "this tab's recorder reports what it did",
            f"{_DEVICE}.processing_completed": _QUEUED,
        },
        consequences=(
            _on_action("card.note.microphone_opens", "start"),
            _on_action("card.note.microphone_opens", "resume"),
            _on_action("card.note.processing_counts", "stop"),
            _on_action("card.note.gaps_accepted", "finalize_with_gaps", Icons.WARNING),
            _on_action("card.note.recording_discarded", "discard", Icons.WARNING),
        ),
    ),
    "meeting_preferences.update": View(
        nature=Nature.UPDATE,
        family=_FAMILY,
        facts=(
            _preference(
                "stt_engine",
                "card.label.transcription_engine",
                Kind.CHOICE,
                choices="meetings.engine",
            ),
            _preference(
                "language", "card.label.spoken_language", Kind.CHOICE, choices="meetings.language"
            ),
            _preference("auto_email", "card.label.auto_email", Kind.AUTO),
            _preference("keep_audio_hours", "card.label.keep_audio", Kind.OWN, words=kept_audio),
            _preference(
                "default_template_ref",
                "card.label.default_template",
                Kind.OWN,
                words=template_name,
                nothing=NO_TEMPLATE,
            ),
        ),
        consequences=(Consequence("card.note.next_meetings"),),
    ),
    "meeting_report.download": View(
        nature=Nature.RUN,
        family=_FAMILY,
        facts=(
            Fact(f"{_PDF}.title", "card.label.meeting", icon=Icons.MEETING),
            Fact(
                f"{_PDF}.language", "card.label.language", Kind.CHOICE, choices="meetings.language"
            ),
            Fact(f"{_PDF}.filename", "card.label.file", icon=Icons.FILE),
        ),
        hidden={
            f"{_PDF}.meeting_id": _AN_IDENTIFIER,
            f"{_PDF}.format": "the file's type, which its name says",
            f"{_PDF}.entire_report": _WHOLE,
            f"{_PDF}.version": _WHOLE,
            f"{_PDF}.participants_count": _WHOLE,
            f"{_PDF}.sections_count": _WHOLE,
        },
        consequences=(Consequence("card.note.pdf_whole"), DOWNLOAD_STARTS),
    ),
    "meeting_report.email": View(
        nature=Nature.RUN,
        family=_FAMILY,
        facts=(
            Fact(f"{_MAIL}.title", "card.label.meeting", icon=Icons.MEETING),
            Fact(f"{_MAIL}.recipient", "card.label.recipients", icon=Icons.PERSON),
            Fact(f"{_MAIL}.sender", "card.label.sender", icon=Icons.EMAIL),
            Fact(f"{_MAIL}.subject", "card.label.subject"),
            Fact(
                f"{_MAIL}.language", "card.label.language", Kind.CHOICE, choices="meetings.language"
            ),
        ),
        hidden={
            f"{_MAIL}.recipient_delivery_confirmed": "a server accepting a mail is no delivery",
        },
        consequences=(Consequence("card.note.email_whole"),),
    ),
    "meeting_report.reformat": View(
        nature=Nature.RUN,
        family=_FAMILY,
        facts=(
            Fact(f"{_REFORMAT}.source.current_title", "card.label.meeting", icon=Icons.MEETING),
            *_template(f"{_REFORMAT}.source.template_definition_at_confirmation"),
            Fact(f"{_REFORMAT}.mode", "card.label.outcome", Kind.CHOICE, choices="reformat_mode"),
        ),
        hidden={
            f"{_REFORMAT}.meeting_id": "the minutes it writes into: an identifier",
            f"{_REFORMAT}.preserve_source_report": "said by the sentence on what is kept",
            f"{_REFORMAT}.processing_completed": _QUEUED,
            f"{_REFORMAT}.indexing_completed": _QUEUED,
        },
        consequences=(
            Consequence(
                "card.note.manual_edits_replaced",
                f"{_REFORMAT}.mode",
                said_when_it_is("replace"),
                Icons.WARNING,
            ),
            Consequence(
                "card.note.source_report_kept", f"{_REFORMAT}.mode", said_when_it_is("new")
            ),
            _SYNTHESIS_COUNTS,
        ),
    ),
    "meeting_report.regenerate": View(
        nature=Nature.RUN,
        family=_FAMILY,
        facts=(
            Fact(f"{_REGENERATED}.current_title", "card.label.meeting", icon=Icons.MEETING),
            *_template(f"{_REGENERATED}.template_definition_at_confirmation"),
        ),
        hidden={
            f"{_REGENERATED}.processing_completed": _QUEUED,
            f"{_REGENERATED}.indexing_completed": _QUEUED,
        },
        consequences=(
            Consequence(
                "card.note.manual_edits_replaced",
                f"{_REGENERATED}.replace_entire_current_report",
                icon=Icons.WARNING,
            ),
            _SYNTHESIS_COUNTS,
        ),
    ),
    "meeting_report.restore": View(
        nature=Nature.RUN,
        family=_FAMILY,
        facts=(
            Fact(f"{_RESTORED}.generated.title", "card.label.generated_version"),
            Fact(f"{_RESTORED}.generated.headings", "card.label.sections"),
        ),
        hidden={
            f"{_RESTORED}.indexing_completed": _QUEUED,
            f"{_RESTORED}.location_preserved": "the place is kept: the minutes alone go back",
            f"{_RESTORED}.restore_entire_generated_version": "the act itself, the title names it",
        },
        consequences=(
            Consequence("card.note.already_identical", f"{_RESTORED}.matches_generated"),
            Consequence(
                "card.note.manual_edits_replaced",
                f"{_RESTORED}.matches_generated",
                said_when_false,
                Icons.WARNING,
            ),
            Consequence("card.note.indexing_counts"),
        ),
    ),
    "meeting_report.update": View(
        nature=Nature.UPDATE,
        family=_FAMILY,
        facts=(
            Fact(f"{_UPDATED}.values.title", "card.label.title"),
            Fact(f"{_UPDATED}.values.location_label", "card.label.location", show=Show.CHANGED),
            Fact(
                f"{_UPDATED}.values.participants",
                "card.label.participants",
                Kind.OWN,
                Show.CHANGED,
                words=participants,
                icon=Icons.PERSON,
            ),
            Fact(
                f"{_UPDATED}.values.sections",
                "card.label.sections",
                Kind.OWN,
                Show.CHANGED,
                words=report_sections,
            ),
            Fact(
                f"{_UPDATED}.values.template_name",
                "card.label.template",
                show=Show.CHANGED,
                icon=Icons.ARTICLE,
            ),
        ),
        hidden={
            f"{_UPDATED}.values.template_ref": "the template's identity: the card names it",
            f"{_UPDATED}.values.template_definition_at_confirmation": (
                "the instructions the named template held at confirmation"
            ),
            f"{_UPDATED}.unrequested_fields_preserved": "what the request does not name stands",
            f"{_UPDATED}.indexing_completed": _QUEUED,
        },
    ),
    "meeting_template.create": View(
        nature=Nature.CREATE,
        family=_FAMILY,
        facts=(
            Fact(f"{_CREATED}.name", "card.label.name"),
            Fact(
                f"{_CREATED}.category",
                "card.label.category",
                Kind.CHOICE,
                choices="meetings.template_category",
            ),
            Fact(f"{_CREATED}.description", "card.label.description", Kind.BLOCK),
            Fact(f"{_CREATED}.sections", "card.label.sections", Kind.OWN, words=template_sections),
        ),
        hidden={f"{_CREATED}.ref": "the new template's identity"},
    ),
    "meeting_template.update": View(
        nature=Nature.UPDATE,
        family=_FAMILY,
        facts=(
            Fact(f"{_TEMPLATE_EDIT}.name", "card.label.name"),
            Fact(
                f"{_TEMPLATE_EDIT}.category",
                "card.label.category",
                Kind.CHOICE,
                Show.CHANGED,
                choices="meetings.template_category",
            ),
            Fact(
                f"{_TEMPLATE_EDIT}.description",
                "card.label.description",
                Kind.BLOCK,
                Show.CHANGED,
            ),
            Fact(
                f"{_TEMPLATE_EDIT}.sections",
                "card.label.sections",
                Kind.OWN,
                Show.CHANGED,
                words=template_sections,
            ),
        ),
    ),
    "meeting_template.delete": View(
        nature=Nature.DELETE,
        family=_FAMILY,
        facts=(
            Fact(f"{_TEMPLATE_REMOVED}.template.name", "card.label.name"),
            Fact(
                f"{_TEMPLATE_REMOVED}.template.sections",
                "card.label.sections",
                Kind.OWN,
                words=template_sections,
            ),
        ),
        consequences=(
            PERMANENT,
            Consequence(
                "card.note.default_template_reset",
                _TEMPLATE_REMOVED,
                _is_the_default,
                Icons.WARNING,
            ),
        ),
    ),
    "meeting_transcript.delete": View(
        nature=Nature.DELETE,
        family=_FAMILY,
        facts=(Fact(f"{_TRANSCRIPT}.title", "card.label.meeting", icon=Icons.MEETING),),
        consequences=(
            Consequence(
                "card.note.no_transcript", f"{_TRANSCRIPT}.has_transcript", said_when_false
            ),
            Consequence(
                "card.note.minutes_kept_without_transcript",
                f"{_TRANSCRIPT}.has_transcript",
                icon=Icons.WARNING,
            ),
        ),
    ),
}
