"""What a person reads once they confirmed: the execution result (ADR-276 lot 13).

A draft is shown twice — the card that asks (``preview_renderer``) and this,
the outcome of what they approved. Since 2026-12-08 the second IS the first:
the card the person confirmed, described again from what they approved
(``confirmation_card_spec``), its last line saying what became of it where the
card said how long its approval held (owner rule: « header et corps du
brouillon et de la confirmation doivent être homogènes »). Lot 13 gave the card ONE vocabulary,
Markdown, and left this one in HTML: it opened every field with ``<br/>`` AND
joined the fields with ``\\n``, so the chat — which renders Markdown with no
hard-break plugin and keeps newlines — showed a blank line between every field
(measured on production, 2026-09-09), and any surface rendering neither
vocabulary read the tag out as typed.

Both surfaces now build their rows with
:mod:`~src.domains.agents.drafts.markdown_grammar`, so the same email cannot
read as a clean list before confirmation and as a stack of blank lines after.

Two rules the shape obeys, each paid for:

- **The renderer owns its own edges.** It used to open on ``\\n\\n`` and rely on
  its caller's ``.strip()``; a second caller would have inherited the blank
  lines. Nothing here opens or closes on whitespace.
- **A message that formats itself is left alone.** ``DRAFT_SUCCESS_MESSAGES``
  is mostly plain text, which the header emphasises — but ``phone_call`` ships
  its own ``**name**``, and wrapping that in another pair renders as broken
  markup. One predicate decides, rather than a special case per type.

This module reads ``DRAFT_DISPLAY_REGISTRY`` (ADR-085) for the per-``DraftType``
display configuration: domain emoji, label fields, optional contextual
datetime, detailed-view fields, plus the noun/verb keys that compose a localized
header like ``"3 rappels supprimés"`` with proper gender/number agreement.

Extracted from ``nodes/response_node.py`` (2026-09-10): the node is a
frozen-size, maximum-complexity hotspot and this is a presentation concern
belonging beside the preview it must agree with.
"""

from __future__ import annotations

from contextlib import suppress
from typing import TYPE_CHECKING, Any

from src.core.constants import DEFAULT_USER_DISPLAY_TIMEZONE, DRAFT_RESULT_EXCERPT_MAX_CHARS
from src.core.i18n import _, resolve_language
from src.core.i18n_drafts import (
    DRAFT_CONCISE_OUTCOMES,
    EXCERPT_QUOTES,
    compose_result_header,
    get_concise_outcome,
    get_draft_preview_labels,
    label_separator,
)
from src.core.text_clip import clip_spelled, one_line
from src.domains.agents.application.cards.door import operation_title, result_lines
from src.domains.agents.drafts.card_head import card_head
from src.domains.agents.drafts.card_html import CardSurface, to_html_result
from src.domains.agents.drafts.card_spec import (
    Block,
    CardSpec,
    Note,
    PreviewLine,
    ResultItem,
    ResultSpec,
    ReturnedAnswer,
    Row,
    card_heading,
    linkable,
    shown_value,
    to_markdown_lines,
    without_title_row,
)
from src.domains.agents.drafts.dates import draft_datetime_formatter
from src.domains.agents.drafts.display import (
    get_draft_display_config,
    item_label,
    resolve_nested_value,
)
from src.domains.agents.drafts.markdown_grammar import (
    plain_row,
    readable,
)
from src.domains.agents.drafts.models import Draft, DraftAction, DraftType
from src.domains.agents.drafts.preview_renderer import confirmation_card_spec
from src.domains.agents.drafts.result_channel import result_body
from src.domains.agents.drafts.summary_renderer import render_summary
from src.domains.shared.markdown_literal import markdown_data_literal, untrusted_markdown
from src.infrastructure.observability.logging import get_logger

if TYPE_CHECKING:
    from src.core.i18n import Language
    from src.domains.agents.drafts.display import DraftDisplayConfig

__all__ = ["describe_execution_result", "render_execution_result", "returned_answers"]

logger = get_logger(__name__)

#: Body-like fields carry paragraphs; a BATCH row states what was done, it does
#: not reproduce the whole message (a single draft's result is its whole card).
_TEXT_FIELDS = frozenset({"body", "description", "notes"})
_TEXT_FIELD_MAX_CHARS = 200
#: The fields a batch row quotes as its excerpt (ADR-289): the text the action
#: carried — a body, a note, a peer message, a document's appended text.
_EXCERPT_FIELDS = _TEXT_FIELDS | frozenset({"message", "text"})

#: A batch row names its item; a 300-character title would push the outcome
#: off the screen.
_ITEM_LABEL_MAX_CHARS = 60

#: What the reader is told, per status.
#: The ``draft_type`` of a batch whose entries do not share one (ADR-288).
MIXED_BATCH_TYPE = "batch"

_STATUS_MARKS = {
    "waiting": "⏳",
    "success": "✅",
    "cancelled": "🚫",
    "partial_error": "⚠️",
    "error": "❌",
}


def _assert_concise_outcomes_complete() -> None:
    """Refuse a status mark no concise outcome was written for (ADR-085 pattern).

    Raises:
        RuntimeError: Naming the language and the statuses left out; it stops the import,
            and so the boot.
    """
    for language, words in DRAFT_CONCISE_OUTCOMES.items():
        missing = sorted(set(_STATUS_MARKS) - set(words))
        if missing:
            raise RuntimeError(
                f"DRAFT_CONCISE_OUTCOMES[{language!r}] has no word for {missing} "
                "(core/i18n_drafts.py)."
            )


_assert_concise_outcomes_complete()


def _headline(domain_emoji: str, mark: str, message: str) -> str:
    """The first line: what happened, named once.

    The message is emphasised so it reads as the title of the rows under it —
    unless it already carries emphasis of its own, in which case a second pair
    would nest and render as literal asterisks (``phone_call``). An empty
    message emphasises nothing rather than emitting ``****``.

    Args:
        domain_emoji: The draft family's emoji, or ``""`` for an unknown type.
        mark: The outcome mark (✅ 🚫 ⚠️ ❌).
        message: The localized outcome sentence.

    Returns:
        The headline, with no leading or trailing whitespace.
    """
    text = one_line(message)
    if text and "**" not in text:
        text = f"**{text}**"
    return " ".join(part for part in (domain_emoji, mark, text) if part)


def _detail_value(
    field: Any,
    draft: dict[str, Any],
    data: dict[str, Any],
    user_tz: str,
    user_lang: Language,
) -> str | None:
    """Resolve and format ONE detail field, or None when it has nothing to say.

    Args:
        field: The registry's :class:`DraftDisplayField`.
        draft: The stored draft content.
        data: The execution result's data dict (fallback source).
        user_tz: The person's IANA timezone.
        user_lang: Their language.

    Returns:
        The value as text, or None when the field is absent or blank — a label
        above emptiness states less than silence.
    """
    from src.core.time_utils import format_datetime_for_display

    value = (
        resolve_nested_value(draft, field.content_key)
        if "." in field.content_key
        else (draft.get(field.content_key) or data.get(field.content_key))
    )
    if value is None or not str(value).strip():
        return None

    # ``readable`` and not ``str``: a recipient list used to reach this
    # surface as ``['paul@example.org']`` while the confirmation CARD, which
    # shares this grammar, spelled it out. Same draft, two spellings.
    text = readable(value)
    if field.is_datetime and isinstance(value, str) and "T" in value:
        # Keep raw ISO if formatting fails.
        with suppress(ValueError, TypeError):
            text = format_datetime_for_display(value, user_tz, user_lang, include_time=True)

    last_key = field.content_key.rsplit(".", 1)[-1]
    if last_key in _TEXT_FIELDS:
        # Cut on a word, ellipsis included, like the label and the excerpt
        # beside it — never folded: a body keeps its paragraphs. Spelled
        # first, so what is spelled out never passes the bound.
        text = clip_spelled(text, _TEXT_FIELD_MAX_CHARS)
    return text


def _link_line(label: str, link: str, *, emoji: str = "", key: str | None = None) -> PreviewLine:
    """A link the execution returned: a link note, or its address as data.

    Only a URL that cannot end the link early is drawn as a link: « …/x)
    ![](https://…) » would have drawn an image after it (review 14).
    """
    return Note(label, href=link, emoji=emoji) if linkable(link) else Row(label, link, key=key)


def _execution_links(
    config: DraftDisplayConfig | None, data: dict[str, Any], user_lang: Language
) -> tuple[PreviewLine, ...]:
    """What the execution made known, that no draft could hold, as lines of its card.

    The link fields the registry declares (a meeting's join address, the one the
    provider actually created), then where the thing now lives (``html_link``).

    Args:
        config: The type's display configuration, or None for an unknown type.
        data: The execution result's data dict.
        user_lang: The person's language.

    Returns:
        The lines, possibly none.
    """
    labels = get_draft_preview_labels(user_lang)
    lines = [
        _link_line(
            labels.get(field.label_key, field.content_key),
            str(data[field.content_key]),
            emoji=field.emoji,
            key=field.label_key,
        )
        for field in (config.detail_fields if config else ())
        if field.is_link and data.get(field.content_key)
    ]
    html_link = data.get("html_link")
    if html_link:
        lines.append(_link_line(_("Link", user_lang), str(html_link), emoji="🔗"))
    return tuple(lines)


def _draft_card(
    draft_type: str, content: object, user_lang: Language, user_tz: str
) -> CardSpec | None:
    """The card the person confirmed, described again from what they approved.

    Args:
        draft_type: The draft's type.
        content: What they approved (the record's ``_draft_content``).
        user_lang: The reader's language.
        user_tz: Their IANA timezone.

    Returns:
        The card as the chat showed it (``confirmation_card_spec``), or
        ``None`` when the record carries no approved draft of a known type —
        or one its renderer cannot draw again: best-effort, as the confirmation
        card is (``draft_critique._card_prefix``), the outcome then heads alone.
    """
    if not isinstance(content, dict) or not content:
        return None
    try:
        return confirmation_card_spec(
            Draft(type=DraftType(draft_type), content=content), user_lang, user_tz
        )
    except (ValueError, TypeError, KeyError, AttributeError) as error:
        logger.warning(
            "draft_result_card_unavailable", draft_type=draft_type, error_type=type(error).__name__
        )
        return None


def _batch_locale(batch_results: list[dict[str, Any]]) -> tuple[Language, str]:
    """The language and timezone any item of the batch carries.

    Args:
        batch_results: The per-item results.

    Returns:
        ``(language, timezone)``: the declared language and the default
        timezone when no item carries one (ADR-323).
    """
    raw_lang: str | None = None
    user_tz = DEFAULT_USER_DISPLAY_TIMEZONE
    for item in batch_results:
        item_data = item.get("data") if isinstance(item.get("data"), dict) else {}
        content = (item_data or {}).get("_draft_content") or {}
        raw_lang = content.get("user_language") or raw_lang
        user_tz = content.get("user_timezone") or user_tz
        if content.get("user_language") and content.get("user_timezone"):
            break
    return resolve_language(raw_lang), user_tz


def _item_label(config: DraftDisplayConfig | None, content: dict[str, Any]) -> str:
    """The human-readable name of ONE batch item.

    Args:
        config: The type's display configuration.
        content: That item's stored draft content.

    Returns:
        The label on one line (its typography's spaces kept), cut on a word
        at the bound, ellipsis included — or ``""`` when the registry's keys
        resolve to nothing.
    """
    return clip_spelled(item_label(config, content), _ITEM_LABEL_MAX_CHARS)


def _item_secondary(
    config: DraftDisplayConfig | None,
    content: dict[str, Any],
    user_lang: Language,
    user_tz: str,
) -> str:
    """The contextual datetime of a batch item, when the type declares one.

    Args:
        config: The type's display configuration.
        content: That item's stored draft content.
        user_lang: The person's language.
        user_tz: Their IANA timezone.

    Returns:
        The formatted datetime, or ``""``.
    """
    from src.core.time_utils import format_value_if_datetime_string

    if config is None or not config.item_secondary_datetime_key:
        return ""
    key = config.item_secondary_datetime_key
    value = resolve_nested_value(content, key) if "." in key else content.get(key)
    if not value or not isinstance(value, str):
        return ""
    formatted = format_value_if_datetime_string(
        value,
        user_timezone=user_tz,
        locale=user_lang,
        include_time=True,
        include_day_name=False,
    )
    return formatted if formatted != value else ""


def _excerpt(text: str, user_lang: Language) -> str:
    """One bounded line of a text the action carried, quoted (ADR-289).

    Args:
        text: The body, the note — paragraphs and all.
        user_lang: The person's language, which owns its quotation marks.

    Returns:
        The text on one line (its typography's spaces kept), cut on a word
        at the excerpt bound, ellipsis included, between the language's own
        quotation marks.
    """
    flat = clip_spelled(one_line(text), DRAFT_RESULT_EXCERPT_MAX_CHARS)
    opening, closing = EXCERPT_QUOTES[user_lang]
    return f"{opening}{flat}{closing}"


def _item_fields(
    config: DraftDisplayConfig | None,
    content: dict[str, Any],
    user_lang: Language,
    user_tz: str,
) -> tuple[tuple[Row, ...], str | None]:
    """The key fields of ONE batch item, and the excerpt of its text.

    ADR-289: the person who approved two e-mails reads, in the answer, who
    received what. The fields are the ones the registry declares for the
    type, minus what the row already says (its label, its datetime), the
    first text field becoming a bounded excerpt.

    Args:
        config: The type's display configuration.
        content: That item's stored draft content.
        user_lang: The person's language.
        user_tz: Their IANA timezone.

    Returns:
        The rows and the excerpt (``None`` when the type carries no text).
    """
    if config is None:
        return (), None
    labels = get_draft_preview_labels(user_lang)
    shown = set(config.item_label_fields)
    if config.item_secondary_datetime_key:
        shown.add(config.item_secondary_datetime_key)
    rows: list[Row] = []
    excerpt: str | None = None
    for field in config.detail_fields:
        if field.content_key in shown:
            continue
        text = _detail_value(field, content, {}, user_tz, user_lang)
        if text is None:
            continue
        if field.content_key.rsplit(".", 1)[-1] in _EXCERPT_FIELDS:
            if excerpt is None:
                excerpt = _excerpt(text, user_lang)
            continue
        rows.append(Row(labels.get(field.label_key, field.content_key), text, key=field.label_key))
    return tuple(rows), excerpt


def _returned_by(item: dict[str, Any], draft_type: str, data: dict[str, Any]) -> str | None:
    """What one entry of a batch returned to the person.

    Only what RAN returned anything: a refused or failed entry has no answer.

    Args:
        item: The entry's result.
        draft_type: The batch's draft type, for an entry that carries none.
        data: The entry's data.

    Returns:
        The returned words, or None.
    """
    if item.get("status") != "success":
        return None
    return result_body(str(item.get("draft_type") or draft_type), data)


def _describe_items(
    draft_type: str,
    config: DraftDisplayConfig | None,
    batch_results: list[dict[str, Any]],
    user_lang: Language,
    user_tz: str,
) -> tuple[ResultItem, ...]:
    """One described entry per batch item, each marked with its own outcome.

    Args:
        draft_type: The draft type string (for the diagnostic log).
        config: The batch's display configuration.
        batch_results: The per-item results.
        user_lang: The person's language.
        user_tz: Their IANA timezone.

    Returns:
        The entries, in batch order.
    """
    items: list[ResultItem] = []
    for item in batch_results:
        item_data = item.get("data") if isinstance(item.get("data"), dict) else {}
        content = (item_data or {}).get("_draft_content") or {}
        # ADR-288: a sequence mixes types and decisions — an entry is named by
        # ITS type (the batch's only when it carries none) and a cancelled
        # entry keeps its row under the cancelled mark.
        own_type = item.get("draft_type")
        row_config = get_draft_display_config(str(own_type)) if own_type else None
        row_config = row_config or config
        status = item.get("status")
        mark = _STATUS_MARKS.get(str(status), _STATUS_MARKS["error"])
        # Read before the label, so an entry nothing names keeps its own answer.
        body = _returned_by(item, draft_type, item_data or {})
        if str(own_type or draft_type) == DraftType.APPLICATION_ACTION.value and content:
            items.append(_application_item(item, content, mark, user_lang, user_tz))
            continue
        label = _item_label(row_config, content)
        if not label:
            logger.warning(
                "draft_result_format_empty_label",
                draft_type=own_type or draft_type,
                available_keys=sorted(content.keys()),
            )
            items.append(ResultItem(mark, str(item.get("message", "")), "", (), None, body))
            continue
        fields, excerpt = _item_fields(row_config, content, user_lang, user_tz)
        secondary = _item_secondary(row_config, content, user_lang, user_tz)
        items.append(ResultItem(mark, label, secondary, fields, excerpt, body))
    return tuple(items)


def _completed_batch_headline(
    draft_type: str, config: DraftDisplayConfig | None, data: dict[str, Any], user_lang: Language
) -> str:
    """What a batch is headed with: the count, the noun and the verb agreed."""
    success_count = data.get("success_count", 0)
    total_count = data.get("total_count", 0)
    if config is not None:
        return compose_result_header(
            success_count=success_count,
            total_count=total_count,
            noun_key=config.noun_key,
            verb_past_key=config.verb_past_key,
            language=user_lang,
        )
    if draft_type == MIXED_BATCH_TYPE:
        # ADR-288: several types decided one at a time — counted as actions.
        return compose_result_header(
            success_count=success_count,
            total_count=total_count,
            noun_key="action",
            verb_past_key="executed",
            language=user_lang,
        )
    # Unknown draft type — the legacy bare "X/Y" header.
    return f"{success_count}/{total_count}"


def _batch_headline(
    draft_type: str, config: DraftDisplayConfig | None, data: dict[str, Any], user_lang: Language
) -> str:
    from src.core.i18n_application import APPLICATION_WAITING_COUNT

    completed = _completed_batch_headline(draft_type, config, data, user_lang)
    waiting = data.get("waiting_count", 0)
    if type(waiting) is int and waiting > 0:
        return f"{completed} · {APPLICATION_WAITING_COUNT[user_lang].format(count=waiting)}"
    return completed


def _describe_batch(
    status: str,
    draft_type: str,
    domain_emoji: str,
    config: DraftDisplayConfig | None,
    data: dict[str, Any],
) -> ResultSpec:
    """The description of a batch result: the count on top, one entry per item."""
    batch_results = data.get("batch_results", []) or []
    user_lang, user_tz = _batch_locale(batch_results)
    return ResultSpec(
        emoji=domain_emoji,
        mark=_STATUS_MARKS.get(status, _STATUS_MARKS["partial_error"]),
        headline=_batch_headline(draft_type, config, data, user_lang),
        separator=label_separator(user_lang),
        lines=(),
        items=_describe_items(draft_type, config, batch_results, user_lang, user_tz),
    )


def _outcome_words(status: str, message: str) -> str:
    """The outcome's sentence: LIA's own for a done act; any other may quote a source.

    Args:
        status: The record's status.
        message: Its sentence.

    Returns:
        The sentence as the headline carries it, a quoted answer drawn as data.
    """
    return message if status == "success" else _drawn(message)


def _describe_draft(
    status: str, draft_type: str, message: str, data: dict[str, Any]
) -> ResultSpec | None:
    """A confirmed draft's outcome: the card the person confirmed, closed by it.

    Its top and its lines are the confirmation card's (owner rule 2026-12-08),
    then where the thing it made lives; the outcome is its last line. A refusal
    names what was not done too: beside work that ran, a bare « Action
    annulée » was read as that work cancelled (measured 2026-10-30).

    Args:
        status: The record's status.
        draft_type: The draft's type.
        message: The record's sentence.
        data: The record's data.

    Returns:
        The description, or ``None`` for a status nobody declared or a record
        that does not carry what was approved.
    """
    mark = _STATUS_MARKS.get(status)
    content = data.get("_draft_content")
    if mark is None or not isinstance(content, dict):
        return None
    user_lang = resolve_language(content.get("user_language"))
    user_tz = content.get("user_timezone") or DEFAULT_USER_DISPLAY_TIMEZONE
    card = _draft_card(draft_type, content, user_lang, user_tz)
    if card is None:
        return None
    return ResultSpec(
        emoji=card.emoji,
        mark=mark,
        headline=_outcome_words(status, message),
        separator=card.separator,
        lines=(
            *card.lines,
            *_execution_links(get_draft_display_config(draft_type), data, user_lang),
        ),
        items=(),
        body=result_body(draft_type, data) if status == "success" else None,
        title=card.title,
        icon=card.icon,
    )


def _application_lines(
    content: dict[str, Any],
    user_lang: Language,
    user_tz: str,
    returned: dict[str, Any] | None = None,
) -> tuple[PreviewLine, ...]:
    """The facts of an application operation, as its confirmation card said them.

    ``returned`` is what a successful execution returned, which the operation's
    view reads as it declares (``View.returned``).
    """
    return result_lines(
        content,
        get_draft_preview_labels(user_lang),
        draft_datetime_formatter(content.get("user_timezone") or user_tz, user_lang),
        returned,
    )


def _describe_application(status: str, message: str, data: dict[str, Any]) -> ResultSpec | None:
    """An application operation's outcome: the card the person confirmed, closed by it.

    Done, refused, failed or waiting, the card is headed as its confirmation
    was and lists the facts it showed (ADR-410, owner rule 2026-12-08) — never
    what it warned of nor how long the approval held: said of an act that was
    refused or failed, a consequence would claim what did not happen.

    Args:
        status: The record's status.
        message: Its sentence (``DraftExecutionResult`` wrote the operation's own).
        data: The record's data.

    Returns:
        The description, or ``None`` for a status nobody declared or a record
        that does not carry what was approved.
    """
    mark = _STATUS_MARKS.get(status)
    content = data.get("_draft_content")
    if mark is None or not isinstance(content, dict):
        return None
    user_lang = resolve_language(None)
    head = card_head(Draft(type=DraftType.APPLICATION_ACTION, content=content), user_lang)
    # What the act returned is read on a success alone: a refused or failed act
    # returned nothing the person asked for.
    values = data.get("values") if status == "success" else None
    facts = _application_lines(
        content,
        user_lang,
        DEFAULT_USER_DISPLAY_TIMEZONE,
        values if isinstance(values, dict) else None,
    )
    return ResultSpec(
        emoji=head.emoji,
        mark=mark,
        headline=_outcome_words(status, message),
        separator=head.separator,
        lines=without_title_row(facts, head.title),
        items=(),
        title=head.title,
        icon=head.icon,
    )


def _application_item(
    item: dict[str, Any], content: dict[str, Any], mark: str, user_lang: Language, user_tz: str
) -> ResultItem:
    """One application operation among several decisions: its title, its facts, its reason.

    Args:
        item: The entry's record.
        content: What the person approved for it.
        mark: The entry's outcome mark.
        user_lang: The reader's language.
        user_tz: Their IANA timezone.

    Returns:
        The entry: named by its operation, its rows as fields, its first text
        as the excerpt — and, when it did not succeed, why.
    """
    lines = _application_lines(content, user_lang, user_tz)
    text = next((line.text for line in lines if isinstance(line, Block)), None)
    reason = "" if item.get("status") in ("success", "cancelled") else str(item.get("message", ""))
    return ResultItem(
        mark,
        operation_title(str(content.get("operation_id", "")), user_lang),
        reason,
        tuple(line for line in lines if isinstance(line, Row)),
        _excerpt(text, user_lang) if text else None,
    )


def describe_execution_result(result: dict[str, Any] | None) -> ResultSpec | None:
    """Describe what a person reads once a confirmed draft has run (ADR-289).

    Args:
        result: Draft execution result dict with:
            - status: ``"success"`` | ``"cancelled"`` | ``"error"`` |
              ``"partial_error"``
            - message: Localized message
            - draft_type: Type of draft (contact, event, email, reminder_delete…)
            - action: Optional, e.g. ``"confirm_batch"``
            - data: Result data dict (may contain ``html_link``,
              ``_draft_content``, ``batch_results``, ``success_count``,
              ``total_count``)

    Returns:
        The description, or ``None`` when there is nothing to say — an empty
        payload, or a status nobody declared.
    """
    if not result:
        return None

    status = result.get("status", "unknown")
    message = result.get("message", "")
    draft_type = result.get("draft_type", "action")
    data = result.get("data", {}) if isinstance(result.get("data"), dict) else {}
    action = result.get("action", "")

    config = get_draft_display_config(draft_type)
    domain_emoji = config.emoji if config else ""

    if action == DraftAction.CONFIRM_BATCH.value and status in (
        "success",
        "partial_error",
        "waiting",
    ):
        return _describe_batch(status, draft_type, domain_emoji, config, data)

    described = (
        _describe_application(status, message, data)
        if draft_type == DraftType.APPLICATION_ACTION.value
        else _describe_draft(status, draft_type, message, data)
    )
    if described is not None:
        return described

    # No approved draft to show: the outcome heads the card, its permalink under it.
    if status == "success":
        user_lang = resolve_language(None)
        return ResultSpec(
            emoji=domain_emoji,
            mark=_STATUS_MARKS["success"],
            headline=message,
            separator=label_separator(user_lang),
            lines=_execution_links(config, data, user_lang),
            items=(),
            body=result_body(draft_type, data),
        )

    # The specs below carry no row: their separator joins nothing. Their
    # message is an executor's words, and an error may quote what a provider
    # answered: it is drawn as data, like every value of a card.
    if status == "partial_error":
        # Non-batch partial_error fallback (defensive — batch is handled above).
        counted = f"{data.get('success_count', 0)}/{data.get('total_count', 0)}"
        return ResultSpec(
            domain_emoji,
            _STATUS_MARKS["partial_error"],
            f"{_drawn(message)} ({counted})",
            "",
            (),
            (),
        )

    if status in ("cancelled", "error", "waiting"):
        return ResultSpec(domain_emoji, _STATUS_MARKS[status], _drawn(message), "", (), ())

    return None


def _item_markdown(item: ResultItem, separator: str) -> str:
    """One Markdown row per batch item: its outcome, its name, its key fields.

    The name, the fields and the excerpt are the item's own data, drawn as
    themselves like a single result's rows (``to_markdown_lines``).
    """
    if not item.label:
        return plain_row(item.mark)
    parts = [f"{item.mark} **{_drawn(item.label)}**"]
    if item.secondary:
        parts.append(_drawn(item.secondary))
    fields = " · ".join(f"{row.label}{separator}{_drawn(row.value)}" for row in item.fields)
    if fields:
        parts.append(fields)
    if item.excerpt:
        parts.append(_drawn(item.excerpt))
    return plain_row(" — ".join(parts))


def _drawn(value: object) -> str:
    """A batch item's value on its row, drawn as itself.

    Args:
        value: What the item holds.

    Returns:
        The shown value (``shown_value``), every inline mark referenced.
    """
    return markdown_data_literal(shown_value(value))


def _joined(headline: str, rows: list[str]) -> str:
    """Assemble a headline and its rows.

    Args:
        headline: The first line.
        rows: The Markdown rows, possibly empty.

    Returns:
        The headline alone, or the headline, one blank line, and the rows —
        never opening or closing on whitespace, since a block carries its own
        trailing newline.
    """
    if not rows:
        return headline
    return (headline + "\n\n" + "\n".join(rows)).rstrip()


def _to_markdown(spec: ResultSpec) -> str:
    """The lot-13 Markdown form of a described result.

    A draft's result opens as its confirmation card opened (``card_heading``),
    lists the same lines and ends on its outcome, where the card ended on how
    long its approval held (owner rule 2026-12-08). With no draft to show, or
    for a batch, the outcome is the heading.
    """
    if spec.title:
        rows = to_markdown_lines(spec.lines, spec.separator)
        rows.append(plain_row(_headline("", spec.mark, spec.headline)))
        # Stripped as the confirmation card is: a block carries its own blank lines.
        preview = "\n".join(rows).strip()
        return f"{card_heading(spec.emoji, spec.title)}\n\n{preview}"
    headline = _headline(spec.emoji, spec.mark, spec.headline)
    rows = to_markdown_lines(spec.lines, spec.separator)
    rows.extend(_item_markdown(item, spec.separator) for item in spec.items)
    return _joined(headline, rows)


def _to_concise(result: dict[str, Any], spec: ResultSpec) -> str:
    """The concise form of a described result: what became of the act, in one line (ADR-420).

    A device whose key asks for concise answers may read its answer aloud: it is told the
    outcome and the act's own summary (``summary_renderer``), the one line that named what was
    about to happen — never the card's rows, its body or its links. The outcome word and the
    summary are joined by the reader's punctuation, the act's values drawn as themselves. A
    lot, or an outcome with no approved act to name, is its headline alone.
    """
    data = result.get("data")
    content = data.get("_draft_content") if isinstance(data, dict) else None
    if spec.items or not spec.title or not isinstance(content, dict):
        return spec.headline
    try:
        draft = Draft(type=DraftType(str(result.get("draft_type"))), content=content)
    except ValueError:
        return spec.headline
    language = resolve_language(content.get("user_language"))
    outcome = get_concise_outcome(str(result.get("status")), language)
    summary = markdown_data_literal(render_summary(draft, language))
    return f"{outcome}{label_separator(language)}{summary}"


def _answers_of(spec: ResultSpec) -> tuple[ReturnedAnswer, ...]:
    """The answers a described result returned: its own, or one per batch entry."""
    if spec.body is not None:
        return (ReturnedAnswer("", spec.body),)
    return tuple(ReturnedAnswer(item.label, item.body) for item in spec.items if item.body)


def returned_answers(result: dict[str, Any] | None) -> tuple[ReturnedAnswer, ...]:
    """What an execution returned to be READ, beside the act its card states.

    Args:
        result: The draft execution result (see :func:`describe_execution_result`).

    Returns:
        One answer for a single draft whose type declares a body
        (``drafts/result_channel``), one per entry of a batch that returned
        one, in batch order; empty for an act whose card says everything.
    """
    spec = describe_execution_result(result)
    return _answers_of(spec) if spec is not None else ()


def render_execution_result(
    result: dict[str, Any] | None,
    surface: CardSurface = CardSurface.PLAIN,
    *,
    with_body: bool = True,
) -> str:
    """What a person reads once a confirmed draft has run.

    ADR-289: described once (:func:`describe_execution_result`), drawn per
    surface — Markdown for a surface that renders no markup, one line for a
    device asking for concise answers (ADR-420), the chat's ``lia-card``
    otherwise. An answer the execution returned
    (``drafts/result_channel``) follows the act, whole, as Markdown that can
    fetch and forge nothing (``untrusted_markdown``): a report quotes whatever
    its source holds. A batch's answers follow in batch order, each under the
    name of its entry.

    Args:
        result: The draft execution result (see :func:`describe_execution_result`).
        surface: Where the result is drawn.
        with_body: Whether the returned answers follow the act; a reader that
            composes them apart (the model's account) asks for the act alone.

    Returns:
        Markdown, or one line of HTML followed by the answers' Markdown, with
        no leading or trailing whitespace. ``""`` when there is nothing to say.
    """
    spec = describe_execution_result(result)
    if spec is None or result is None:
        return ""
    if surface is CardSurface.CHAT:
        drawn = to_html_result(spec)
    elif surface is CardSurface.CONCISE:
        drawn = _to_concise(result, spec)
    else:
        drawn = _to_markdown(spec)
    parts = [drawn]
    for answer in _answers_of(spec) if with_body else ():
        if answer.label:
            parts.append(f"**{_drawn(answer.label)}**")
        parts.append(untrusted_markdown(answer.text))
    return "\n\n".join(parts)
