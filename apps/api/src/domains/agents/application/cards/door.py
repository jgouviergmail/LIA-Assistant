"""What the rest of the application asks of an application operation's card (ADR-410).

One door for every surface that shows an application operation:

- the card a person confirms — its title, its look, its lines
  (:func:`operation_title`, :func:`card_look`, :func:`card_lines`);
- the card of its outcome — what heads it and what it lists
  (:func:`done_headline`, :func:`cancel_headline`, :func:`result_lines`).

A card and its outcome read the same declaration through the same engine, so
what a person approved and what they are told was done cannot diverge.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import Final

import structlog
from pydantic import ValidationError

from src.core.i18n import resolve_language
from src.core.i18n_application_cards import (
    APPLICATION_CARD_TITLES,
    CARD_LANGUAGE_KEY,
    card_cancel_key,
    card_summary_key,
)
from src.core.i18n_drafts import get_draft_cancel_message, get_draft_summary_label
from src.core.i18n_effects import render_effect_label
from src.core.time_utils import format_time_with_date_context, resolve_zone
from src.domains.agents.application.cards.engine import owed_row, read_card, read_returned
from src.domains.agents.application.cards.model import CardContext, FormatInstant, View
from src.domains.agents.application.cards.registry import OPERATION_VIEWS, look_of
from src.domains.agents.application.draft_models import ApplicationActionDraftContent
from src.domains.agents.display.icons import Icons
from src.domains.agents.drafts.card_spec import Note, PreviewLine
from src.domains.agents.effects.labels import (
    APPLICATION_EXECUTOR,
    APPLICATION_LABEL_PREFIX,
    build_effect_label,
)

__all__ = [
    "cancel_headline",
    "card_lines",
    "card_look",
    "done_headline",
    "operation_summary_key",
    "operation_title",
    "result_lines",
    "validity_note",
]

logger = structlog.get_logger(__name__)

#: The summary label of an operation nobody titled: the family's generic one.
_GENERIC_SUMMARY_KEY: Final = "application_action"
_UNAVAILABLE_KEY: Final = "application_unavailable"
_VALIDITY_KEY: Final = "card.validity"


def operation_summary_key(operation_id: object) -> str:
    """The summary-label key of an operation's title.

    Args:
        operation_id: What a draft's content names as its operation.

    Returns:
        The operation's own key, or the generic one for an unknown operation.
    """
    if isinstance(operation_id, str) and operation_id in APPLICATION_CARD_TITLES["en"]:
        return card_summary_key(operation_id)
    return _GENERIC_SUMMARY_KEY


def operation_title(operation_id: str, language: str | None = None) -> str:
    """What an operation's card is headed with.

    Args:
        operation_id: The operation (``reminder.create``).
        language: The reader's language; the declared one when absent.

    Returns:
        The operation's title (« Créer un rappel »), or the generic one for
        an operation nobody titled — never empty.
    """
    return get_draft_summary_label(operation_summary_key(operation_id), language)


def _view_of(content: Mapping[str, object] | None) -> View | None:
    operation = content.get("operation_id") if isinstance(content, Mapping) else None
    return OPERATION_VIEWS.get(operation) if isinstance(operation, str) else None


def card_look(content: Mapping[str, object] | None) -> tuple[str, str] | None:
    """The emoji and the icon an operation's card is headed with.

    Args:
        content: The draft's content.

    Returns:
        ``(emoji, icon)``, or ``None`` for an operation with no declared card.
    """
    view = _view_of(content)
    return look_of(view) if view is not None else None


def _context(
    draft: ApplicationActionDraftContent, labels: Mapping[str, str], format_dt: FormatInstant
) -> CardContext:
    return CardContext(
        labels=labels,
        format_dt=format_dt,
        language=labels[CARD_LANGUAGE_KEY],
        timezone=draft.user_timezone,
        reader=str(draft.actor_id),
    )


def _said(
    view: View, draft: ApplicationActionDraftContent, context: CardContext
) -> tuple[list[PreviewLine], tuple[PreviewLine, ...]]:
    """What a declared card says of one approved change, and what its approval warns of.

    Returns:
        The facts — every change accounted for, an undeclared one shown raw —
        then the consequences, which the confirmation card alone states.
    """
    reading = read_card(view, draft.before, draft.after, context, command=draft.intent)
    if reading.unaccounted:
        # Facts only: the paths may spell a key the person named.
        logger.warning(
            "application_card_change_unaccounted",
            operation_id=draft.operation_id,
            undeclared_count=len(reading.unaccounted),
        )
    owed = (owed_row(path, draft.before, draft.after, context) for path in reading.unaccounted)
    return [*reading.lines, *owed], reading.consequences


def validity_note(expires_at: datetime, context: CardContext, now: datetime | None = None) -> Note:
    """How long an approval holds: the hour when it ends today, its day otherwise.

    Args:
        expires_at: When the command expires (timezone-aware).
        context: The reader's words, language and zone.
        now: The instant the card is drawn at; the current one when absent.

    Returns:
        The card's foot (« Valable jusqu’à 14:30 »).
    """
    zone = resolve_zone(context.timezone)
    moment = format_time_with_date_context(
        expires_at.astimezone(zone),
        now.astimezone(zone) if now is not None else None,
        context.language,
    )
    return Note(context.labels[_VALIDITY_KEY].format(moment=moment), icon=Icons.TIMER)


def card_lines(
    view: View,
    draft: ApplicationActionDraftContent,
    labels: Mapping[str, str],
    format_dt: FormatInstant,
) -> list[PreviewLine]:
    """The lines of a declared card a person confirms.

    Args:
        view: The operation's declared card.
        draft: The validated envelope.
        labels: The reader's labels table (``get_draft_preview_labels``).
        format_dt: The reader's own formatter of instants.

    Returns:
        The facts, what the approval warns of, then how long it holds; the one
        « unavailable » sentence when the envelope's sides disagree or a value
        has no reading — a card is never a dump.
    """
    unavailable: list[PreviewLine] = [Note(labels[_UNAVAILABLE_KEY])]
    if view.consistent is not None and not view.consistent(draft):
        return unavailable
    try:
        context = _context(draft, labels, format_dt)
        facts, warned = _said(view, draft, context)
        return [*facts, *warned, validity_note(draft.expires_at, context)]
    except (ValueError, KeyError) as error:
        # A value with no declared reading, or a word the vocabulary lacks (which
        # the boot refuses): said, never dumped, never a broken turn.
        logger.error(
            "application_card_unreadable",
            operation_id=draft.operation_id,
            error_type=type(error).__name__,
        )
        return unavailable


def result_lines(
    content: Mapping[str, object] | None,
    labels: Mapping[str, str],
    format_dt: FormatInstant,
    returned: Mapping[str, object] | None = None,
) -> tuple[PreviewLine, ...]:
    """What the outcome of an operation lists under its headline.

    Args:
        content: The draft's content, as the person approved it.
        labels: The reader's labels table.
        format_dt: The reader's own formatter of instants.
        returned: What a SUCCESSFUL execution returned, read as the view
            declares it (``View.returned``); None for any other outcome.

    Returns:
        The facts the confirmation card said — never what it warned of: said of
        an act that was refused or failed, a consequence would claim what did
        not happen — then what the act returned. Nothing for an operation with
        no declared card or a content that cannot be read: the headline then
        stands alone.
    """
    view = _view_of(content)
    if view is None:
        return ()
    try:
        draft = ApplicationActionDraftContent.model_validate(content)
        context = _context(draft, labels, format_dt)
        facts, _warned = _said(view, draft, context)
    except (ValidationError, ValueError, KeyError) as error:
        logger.warning(
            "application_result_card_unreadable",
            operation_id=str(content.get("operation_id")) if content else None,
            error_type=type(error).__name__,
        )
        return ()
    if returned is None or not view.returned:
        return tuple(facts)
    try:
        return (*facts, *read_returned(view, returned, context))
    except (ValueError, KeyError) as error:
        # What the act returned is read on its own: a value it cannot read is left
        # out, never the facts the person confirmed with it.
        logger.warning(
            "application_result_returned_unreadable",
            operation_id=draft.operation_id,
            error_type=type(error).__name__,
        )
        return tuple(facts)


def done_headline(content: Mapping[str, object] | None, language: str | None = None) -> str | None:
    """What a confirmed operation's outcome is headed with.

    The effect register's own sentence for that act (« Rappel créé »), built
    and rendered through the register's own doors: the card and the register
    cannot name one act two ways.

    Args:
        content: The draft's content.
        language: The reader's language; the declared one when absent.

    Returns:
        The sentence, or ``None`` when the content names no known acting
        operation — the caller then keeps the family's generic sentence.
    """
    if not isinstance(content, Mapping):
        return None
    label = build_effect_label(APPLICATION_EXECUTOR, {"draft": dict(content)})
    if not str(label.get("i18n_key", "")).startswith(APPLICATION_LABEL_PREFIX):
        return None
    return render_effect_label(label, resolve_language(language))


def cancel_headline(
    content: Mapping[str, object] | None, language: str | None = None
) -> str | None:
    """What a refused operation's outcome is headed with, by what it would have done.

    Args:
        content: The draft's content.
        language: The reader's language; the declared one when absent.

    Returns:
        The classic cards' own words (« Création annulée »), or ``None`` for
        an operation with no declared card.
    """
    view = _view_of(content)
    if view is None:
        return None
    return get_draft_cancel_message(card_cancel_key(view.nature.value), language)
