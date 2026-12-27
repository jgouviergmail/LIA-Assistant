"""What a model rewrote of a draft, held to what the draft's own tool accepts (ADR-132).

A card is edited by an instruction (« rather at 8 », « shorter »): a model rewrites the
fields the draft declares, and the card comes back. For the e-mails, events, contacts and
tasks the rewritten fields are plain values the provider judges at confirmation. The drafts
held here are different: their tool validated them before the card was shown — an SMS's
length, a schedule that can fire, an auto-reply's dates, a filter that matches and acts —
and a rewritten draft must pass the SAME validation, or a confirmed card would carry what
its own tool refuses.

ONE contract per draft type (``EDIT_CONTRACTS``) says:

- which fields an instruction can change (the modifier's ``CONTENT_FIELDS`` reads them:
  one declaration);
- what the model is told (a line of ``prompts/v1/hitl_draft_edit_contexts.txt`` whose bounds
  are read at the constant the rule enforces, ADR-184);
- what it is shown, when that is not the content's own fields (a routine's schedule, said in
  the spoken vocabulary of ADR-268);
- what its answer becomes: the content's changes, rebuilt and checked with no network —
  or a refusal (``DraftEditRefused``) the person is told, the card staying as it was.

What stays the card's own is never the model's to change: whom an SMS goes to, the number a
call dials, the file, the sheet, the label a filter applies. The person cancels and asks again.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from functools import lru_cache
from typing import Any, Final
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import ValidationError, validate_call

from src.core.config import settings
from src.core.constants import (
    DEFAULT_USER_DISPLAY_TIMEZONE,
    SHEETS_WRITE_MAX_ROWS,
    TELEPHONY_OBJECTIVE_MAX_LENGTH,
    WORKSPACE_DOC_APPEND_MAX_CHARS,
)
from src.core.i18n import resolve_language
from src.core.prompt_store import parse_prompt_sections, read_prompt_file
from src.core.recurrence import (
    RecurrenceError,
    RecurrenceSpec,
    describe,
    parameters_from_recurrence,
    recurrence_from_parameters,
)
from src.core.time_utils import now_utc
from src.domains.agents.authority.disclosure import room_for_words
from src.domains.agents.draft_source import SourceTargetChangedError, captured_source_provider
from src.domains.agents.drive.write_checks import RANGE_TOO_SMALL, checked_write
from src.domains.agents.emails.mailbox_filters import (
    FILTER_CRITERIA_KEYS,
    filter_refusal,
    filter_summary,
)
from src.domains.agents.emails.mailbox_vacation import (
    _vacation_limits,
    _vacation_subject,
    _validate_vacation_request,
)
from src.domains.agents.registry.recurrence_parameters import RECURRENCE_DOCS
from src.domains.connectors.models import ConnectorType
from src.domains.scheduled_actions.recurrence_limits import routine_recurrence_limits
from src.domains.scheduled_actions.schemas import ScheduledActionCreate
from src.domains.sms.sensitive_filter import contains_access_secret


class EditRefusal(StrEnum):
    """Why an edit is not applied; each is told to the person in their language."""

    TOO_LONG = "too_long"
    SECRET_LIKE = "secret_like"
    RANGE_TOO_SMALL = "range_too_small"
    NOT_APPLIED = "not_applied"


class DraftEditRefused(Exception):
    """An edit the draft cannot hold: the card stays as it was, and the person is told why."""

    def __init__(self, reason: EditRefusal, *, limit: int | None = None) -> None:
        """Name the refusal.

        Args:
            reason: Why the edit is not applied.
            limit: The bound the edit crossed, when it crossed one.
        """
        super().__init__(reason.value)
        self.reason = reason
        self.limit = limit


Content = Mapping[str, Any]
#: (the draft as it stands, what the model changed, the person's language) -> the changes.
Settle = Callable[[Content, dict[str, Any], str], dict[str, Any]]


@dataclass(frozen=True)
class EditContract:
    """How one draft type is edited: what a model is told and shown, and what its answer becomes."""

    fields: tuple[str, ...]
    context: Callable[[Content], str]
    settle: Settle
    view: Callable[[Content], dict[str, Any]] | None = None
    clearable: frozenset[str] = frozenset()
    nothing_to_edit: Callable[[Content], bool] | None = None


@lru_cache(maxsize=1)
def _lines() -> dict[str, str]:
    """The context lines, read once from the store."""
    return dict(parse_prompt_sections(read_prompt_file("hitl_draft_edit_contexts"), 2))


def _not_applied(cause: Exception | None = None) -> DraftEditRefused:
    refusal = DraftEditRefused(EditRefusal.NOT_APPLIED)
    refusal.__cause__ = cause
    return refusal


def _text(written: object, *, limit: int, trimmed: bool = True) -> str:
    """Words a model wrote, as text within the bound of the tool that drafted them."""
    if not isinstance(written, str) or not written.strip():
        raise _not_applied()
    text = written.strip() if trimmed else written
    if len(text) > limit:
        raise DraftEditRefused(EditRefusal.TOO_LONG, limit=limit)
    return text


def _texts(values: Mapping[str, object]) -> dict[str, str]:
    """Values a model wrote where text is expected, as text — or a refusal when one is not."""
    if not all(isinstance(value, str) for value in values.values()):
        raise _not_applied()
    return {name: str(value) for name, value in values.items()}


def _provider(original: Content) -> ConnectorType | None:
    """The mailbox the card was built on; None for a card whose proof is gone."""
    try:
        return captured_source_provider(original)
    except SourceTargetChangedError:
        return None


def _on_outlook(original: Content) -> bool:
    return _provider(original) is ConnectorType.MICROSOFT_OUTLOOK


# --------------------------------------------------------------------- SMS, phone call


def _sms(original: Content, changes: dict[str, Any], language: str) -> dict[str, Any]:
    """The SMS's words, as the sending door accepts them (``sms_send_tools._words``)."""
    if "body" not in changes:
        return {}
    limit = room_for_words(settings.sms_send_max_body_chars, language)
    body = _text(changes["body"], limit=limit)
    if contains_access_secret(body):
        raise DraftEditRefused(EditRefusal.SECRET_LIKE)
    return {"body": body}


def _sms_context(original: Content) -> str:
    recipients = [item for item in original.get("recipients") or [] if isinstance(item, dict)]
    named = ", ".join(str(item.get("name") or item.get("line") or "") for item in recipients)
    language = resolve_language(original.get("user_language"))
    limit = room_for_words(settings.sms_send_max_body_chars, language)
    return _lines()["sms"].format(recipients=named or "?", limit=limit)


def _phone_call(original: Content, changes: dict[str, Any], language: str) -> dict[str, Any]:
    """The call's objective, within the bound ``place_phone_call_tool`` enforces.

    The window recorded with the draft was stated for the former wording, and the model
    writing the confirmation question is its one reader: a re-said objective drops it, or the
    question could tell the person the old day beside the new one. Nothing is lost — a date
    the callee must hear lives in the objective, and neither the call nor the card reads the
    window.
    """
    if "objective" not in changes:
        return {}
    settled: dict[str, Any] = {
        "objective": _text(changes["objective"], limit=TELEPHONY_OBJECTIVE_MAX_LENGTH)
    }
    if original.get("date_window") is not None:
        settled["date_window"] = None
    return settled


def _phone_call_context(original: Content) -> str:
    return _lines()["phone_call"].format(
        callee=original.get("callee_name") or "?", limit=TELEPHONY_OBJECTIVE_MAX_LENGTH
    )


# ------------------------------------------------------------------------------ routine

#: The one translation, its arguments checked as it declares them: a model's JSON is no
#: typed call, and a wrong shape must be a refusal, never an error of its own.
_dictated = validate_call(recurrence_from_parameters)
#: The words a schedule is said with — the catalogue's, which a model is told one by one.
_SPOKEN_WORDS: Final = frozenset(RECURRENCE_DOCS)


def _zone(original: Content) -> ZoneInfo:
    try:
        return ZoneInfo(str(original.get("user_timezone") or DEFAULT_USER_DISPLAY_TIMEZONE))
    except ZoneInfoNotFoundError, ValueError:
        return ZoneInfo(DEFAULT_USER_DISPLAY_TIMEZONE)


def _schedule(original: Content, spoken: object) -> RecurrenceSpec:
    """The recurrence a re-said schedule means, within what a routine may ask.

    Only the declared words are a schedule (``today`` is the translation's own argument),
    and a word left empty is a word left out: a model fills what it does not use with null.
    """
    if not isinstance(spoken, dict) or not set(spoken) <= _SPOKEN_WORDS:
        raise RecurrenceError("a schedule is said as an object of the declared parameters")
    said = {word: value for word, value in spoken.items() if value is not None}
    recurrence = _dictated(**said, today=now_utc().astimezone(_zone(original)).date())
    recurrence.validate_against(routine_recurrence_limits())
    return recurrence


def _routine(original: Content, changes: dict[str, Any], language: str) -> dict[str, Any]:
    """A routine's title, instruction and schedule, as ``create_scheduled_action_tool`` checks them."""
    rescheduled = "schedule" in changes
    try:
        recurrence = (
            _schedule(original, changes["schedule"])
            if rescheduled
            else RecurrenceSpec.model_validate(original.get("recurrence"))
        )
        checked = ScheduledActionCreate(
            title=changes.get("title", original.get("title")),
            action_prompt=changes.get("action_prompt", original.get("action_prompt")),
            recurrence=recurrence,
        )
    except (RecurrenceError, ValidationError) as error:
        raise _not_applied(error) from error
    settled: dict[str, Any] = {
        name: getattr(checked, name) for name in ("title", "action_prompt") if name in changes
    }
    if rescheduled:
        settled["recurrence"] = recurrence.model_dump(mode="json")
        settled["schedule_human"] = describe(recurrence, language)
    return settled


def _routine_view(original: Content) -> dict[str, Any]:
    """The routine as its editor reads it: its schedule in the spoken vocabulary."""
    shown = {name: original.get(name, "") for name in ("title", "action_prompt")}
    try:
        recurrence = RecurrenceSpec.model_validate(original.get("recurrence"))
    except ValidationError:
        return shown
    return {**shown, "schedule": parameters_from_recurrence(recurrence)}


def _routine_context(original: Content) -> str:
    lines, limits = _lines(), routine_recurrence_limits()
    parameters = [
        lines["scheduled_action_parameter"].format(name=name, doc=doc)
        for name, doc in RECURRENCE_DOCS.items()
    ]
    told = lines["scheduled_action"].format(
        max_times=limits.max_times_per_day, min_step=limits.min_step_minutes
    )
    return "\n".join([told, *parameters])


# -------------------------------------------------------- vacation responder, mail filter

_VACATION_FIELDS: Final = ("subject", "body", "start_date", "end_date")


def _vacation(original: Content, changes: dict[str, Any], language: str) -> dict[str, Any]:
    """An auto-reply's words and dates, as ``set_vacation_responder_tool`` checks them."""
    settled = {name: changes[name] for name in _VACATION_FIELDS if name in changes}
    after = _texts({name: settled.get(name, original.get(name) or "") for name in _VACATION_FIELDS})
    provider = _provider(original)
    if provider is None:
        raise _not_applied()
    refusal = _validate_vacation_request(
        True, after["body"], after["start_date"], after["end_date"]
    ) or _vacation_limits(after["start_date"], after["end_date"], provider)
    if refusal is not None:
        raise _not_applied()
    if "subject" in settled:
        settled["subject"] = _vacation_subject(settled["subject"], provider)
    return settled


def _vacation_context(original: Content) -> str:
    lines = _lines()
    subject = "vacation_without_subject" if _on_outlook(original) else "vacation_with_subject"
    return f"{lines['vacation_responder']} {lines[subject]}"


def _being_turned_off(original: Content) -> bool:
    """A responder being turned off shows one sentence: nothing of it can change."""
    return not original.get("enable", True)


def _criteria(written: object) -> dict[str, str]:
    """What a filter matches, in the vocabulary its tool collects (``FILTER_CRITERIA_KEYS``)."""
    if not isinstance(written, dict) or not set(written) <= set(FILTER_CRITERIA_KEYS):
        raise _not_applied()
    if not all(isinstance(value, str) for value in written.values()):
        raise _not_applied()
    return {key: value.strip() for key, value in written.items() if value.strip()}


def _email_filter(original: Content, changes: dict[str, Any], language: str) -> dict[str, Any]:
    """A filter's criteria and switches, as ``create_email_filter_tool`` checks them."""
    switches = {name: changes[name] for name in ("archive", "mark_as_read") if name in changes}
    if not all(isinstance(value, bool) for value in switches.values()):
        raise _not_applied()
    recut = "criteria" in changes
    criteria = _criteria(changes["criteria"]) if recut else dict(original.get("criteria") or {})
    archive = switches.get("archive", bool(original.get("archive")))
    acts = bool(original.get("label_id")) or archive
    acts = acts or switches.get("mark_as_read", bool(original.get("mark_as_read")))
    if filter_refusal(criteria, has_action=acts, outlook=_on_outlook(original)) is not None:
        raise _not_applied()
    settled: dict[str, Any] = {**switches, **({"criteria": criteria} if recut else {})}
    if settled:
        label = str(original.get("label_name") or "")
        settled["filter_summary"] = filter_summary(criteria, label, archive)
    return settled


def _email_filter_context(original: Content) -> str:
    outlook = _on_outlook(original)
    keys = [key for key in FILTER_CRITERIA_KEYS if not (outlook and key == "query")]
    return _lines()["email_filter"].format(keys=", ".join(keys))


# ------------------------------------------------------------------ documents, spreadsheet


def _document_text(trimmed: bool) -> Settle:
    """The text a document receives, within the bound of ``workspace_docs_tools``."""

    def settle(original: Content, changes: dict[str, Any], language: str) -> dict[str, Any]:
        if "text" not in changes:
            return {}
        limit = WORKSPACE_DOC_APPEND_MAX_CHARS
        return {"text": _text(changes["text"], limit=limit, trimmed=trimmed)}

    return settle


def _document_context(line: str) -> Callable[[Content], str]:
    def told(original: Content) -> str:
        return _lines()[line].format(
            title=original.get("document_title") or "?", limit=WORKSPACE_DOC_APPEND_MAX_CHARS
        )

    return told


def _spreadsheet(original: Content, changes: dict[str, Any], language: str) -> dict[str, Any]:
    """The rows a sheet receives, as ``write_spreadsheet_tool`` checks them: within the cells
    the card names, which an edit does not change."""
    if "values" not in changes:
        return {}
    # The executor's own reading: anything but an update adds rows below the table.
    mode = "update" if original.get("mode") == "update" else "append"
    values, refusal = checked_write(mode, str(original.get("a1_range") or ""), changes["values"])
    if refusal == RANGE_TOO_SMALL:
        raise DraftEditRefused(EditRefusal.RANGE_TOO_SMALL)
    if values is None:
        raise _not_applied()
    return {"values": values}


def _spreadsheet_context(original: Content) -> str:
    lines = _lines()
    written_over = original.get("mode") == "update" and original.get("a1_range")
    mode = (
        lines["spreadsheet_mode_update"].format(a1_range=original.get("a1_range"))
        if written_over
        else lines["spreadsheet_mode_append"]
    )
    return lines["spreadsheet_write"].format(
        sheet=original.get("sheet_name") or "?",
        title=original.get("spreadsheet_title") or "?",
        mode=mode,
        limit=SHEETS_WRITE_MAX_ROWS,
    )


# ------------------------------------------------------------------------- the contracts

#: The drafts whose edit goes back through their tool's rules. A type added here becomes
#: editable everywhere at once: the modifier's ``CONTENT_FIELDS`` reads ``fields``.
EDIT_CONTRACTS: Final[Mapping[str, EditContract]] = {
    "sms": EditContract(("body",), _sms_context, _sms),
    "phone_call": EditContract(("objective",), _phone_call_context, _phone_call),
    "scheduled_action": EditContract(
        ("title", "action_prompt", "schedule"), _routine_context, _routine, view=_routine_view
    ),
    "vacation_responder": EditContract(
        _VACATION_FIELDS,
        _vacation_context,
        _vacation,
        clearable=frozenset({"subject", "start_date", "end_date"}),
        nothing_to_edit=_being_turned_off,
    ),
    "email_filter": EditContract(
        ("criteria", "archive", "mark_as_read"), _email_filter_context, _email_filter
    ),
    "document_append": EditContract(
        ("text",), _document_context("document_append"), _document_text(trimmed=True)
    ),
    "document_replace": EditContract(
        ("text",), _document_context("document_replace"), _document_text(trimmed=False)
    ),
    "spreadsheet_write": EditContract(("values",), _spreadsheet_context, _spreadsheet),
}


def settled_changes(
    draft_type: str, original: Content, changes: dict[str, Any], language: str
) -> dict[str, Any]:
    """What the model changed, held to what the draft's own tool accepts.

    Args:
        draft_type: The draft's type.
        original: The draft as it stands.
        changes: The fields the modifier's model returned.
        language: The person's language, for what the card words itself (a schedule).

    Returns:
        The content's changes — only fields the draft declares, rebuilt and checked; the
        model's own for a draft this module holds no contract for.

    Raises:
        DraftEditRefused: The draft cannot hold this edit.
    """
    contract = EDIT_CONTRACTS.get(draft_type)
    return changes if contract is None else contract.settle(original, changes, language)


def edit_context(draft_type: str, original: Content) -> str | None:
    """What the model is told of this draft, or None for one this module holds no contract for."""
    contract = EDIT_CONTRACTS.get(draft_type)
    return None if contract is None else contract.context(original)


def edit_view(draft_type: str, original: Content) -> dict[str, Any] | None:
    """What the model is shown as the draft's editable content, when not its own fields."""
    contract = EDIT_CONTRACTS.get(draft_type)
    return None if contract is None or contract.view is None else contract.view(original)


def clearable_fields(draft_type: str) -> frozenset[str]:
    """The fields of this draft an empty value removes (an optional date, a subject)."""
    contract = EDIT_CONTRACTS.get(draft_type)
    return frozenset() if contract is None else contract.clearable


def editable_now(draft_type: str, content: Content | None) -> bool:
    """Whether this very card has something an instruction can change.

    Args:
        draft_type: The draft's type.
        content: The draft's content, when the caller holds it.

    Returns:
        False only for a card that shows nothing editable (a responder being turned off).
    """
    contract = EDIT_CONTRACTS.get(draft_type)
    if contract is None or contract.nothing_to_edit is None or content is None:
        return True
    return not contract.nothing_to_edit(content)


__all__ = [
    "EDIT_CONTRACTS",
    "DraftEditRefused",
    "EditContract",
    "EditRefusal",
    "clearable_fields",
    "edit_context",
    "edit_view",
    "editable_now",
    "settled_changes",
]
