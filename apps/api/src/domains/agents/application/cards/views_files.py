"""The cards of the file operations: the gallery, kept answers, the account export, e-mail.

A generated file is named by its title, or by what it is when it has none —
never by the name it is stored under. A kept answer is its request and its
answer. The account's export is personal data, prepared then downloaded. A file
sent by e-mail is named as it will be sent, to whom and through which road.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from typing import Final

from src.domains.agents.application.cards.checks import every, starts_from, starts_from_nothing
from src.domains.agents.application.cards.engine import choice_words, enumerated
from src.domains.agents.application.cards.model import (
    CardContext,
    Consequence,
    Fact,
    Kind,
    Nature,
    View,
    said_when_set,
)
from src.domains.agents.application.cards.shared import DOWNLOAD_STARTS, size_words
from src.domains.agents.application.draft_models import ApplicationActionDraftContent
from src.domains.agents.application.export_download_schemas import ExportDownloadPatch
from src.domains.agents.display.icons import Icons

__all__ = ["FILE_VIEWS"]

_GALLERY: Final = "gallery"
_BOOKMARK: Final = "bookmark"
_ACCOUNT: Final = "account"
_EMAIL: Final = "email"

_ASSET: Final = "asset_to_download"
_ASSETS: Final = "assets_to_delete"
_RETENTION: Final = "asset_retention"
_KEPT: Final = "saved_answer_to_keep"
_UNKEPT: Final = "saved_answer_to_delete"
_ANSWER_FILE: Final = "saved_answer_to_download"
_ARCHIVE: Final = "archive_to_download"
_MAIL: Final = "email_to_send"
_EXPORT: Final = "account_export"

_ORIGINS: Final = "asset_origin"
_AN_IDENTIFIER: Final = "an identifier: the card names the thing"

#: What a person reads first of a personal export, whatever its road.
_PERSONAL_DATA: Final = Consequence("card.note.archive_personal_data", icon=Icons.WARNING)


def _file_names(items: object, context: CardContext) -> str:
    """Each generated file by its title, or by what it is when it has none.

    A name several files share is said once with their number (« Image
    générée (3) »), as a tally reads; the list as the reader's language
    enumerates it.
    """
    if not isinstance(items, list) or not all(isinstance(item, Mapping) for item in items):
        raise ValueError("Generated files that are not a list of files")
    names = Counter(
        str(item.get("title") or choice_words(_ORIGINS, item.get("origin"), context))
        for item in items
    )
    return enumerated(
        (name if count == 1 else f"{name} ({count})" for name, count in names.items()), context
    )


def _release(retention: object, context: CardContext) -> str:
    """When released files expire (« dans 48 h »); nothing when they are kept.

    A release gives each kept file a new deadline of ``release_ttl_hours``
    (``asset_retention_schemas``); a file already released keeps its own.
    """
    if not isinstance(retention, Mapping) or retention.get("kept") is not False:
        return ""
    hours = retention.get("release_ttl_hours")
    if isinstance(hours, bool) or not isinstance(hours, int):
        raise ValueError("A release with no deadline in hours")
    return context.labels["card.word.in_hours"].format(hours=hours)


def _shows_only_the_beginning(held: bool, kept: object) -> bool:
    """A preview shorter than the text it previews: the cut is stated (ADR-185).

    A kept answer publishes the exact length of its request and its answer
    beside their previews (``request_chars``, ``answer_chars``).
    """
    if not isinstance(kept, Mapping):
        return False
    return any(
        isinstance(preview, str) and isinstance(length, int) and length > len(preview)
        for preview, length in (
            (kept.get("request_preview"), kept.get("request_chars")),
            (kept.get("answer_preview"), kept.get("answer_chars")),
        )
    )


def _approval_ends_with_its_archive(draft: ApplicationActionDraftContent) -> bool:
    """The approval never outlives the archive it downloads (``prepare_export_download``).

    Its foot says until when it may be confirmed: never past the archive itself.
    """
    archive = ExportDownloadPatch.model_validate(draft.intent).archive_to_download
    return draft.expires_at <= archive.expires_at


def _answer(root: str) -> tuple[Fact, ...]:
    """What every kept-answer card says: the request, the answer, when it was given.

    The answer is LIA's own Markdown: read as its words, as the chat shows it.
    """
    return (
        Fact(f"{root}.request_preview", "card.label.request", Kind.BLOCK),
        Fact(f"{root}.answer_preview", "card.label.answer", Kind.PROSE),
        Fact(f"{root}.answered_at", "card.label.answered_on", Kind.MOMENT),
    )


FILE_VIEWS: Final[Mapping[str, View]] = {
    "generated_asset.download": View(
        nature=Nature.RUN,
        family=_GALLERY,
        facts=(
            Fact(f"{_ASSET}.title", "card.label.title"),
            Fact(f"{_ASSET}.origin", "card.label.kind", Kind.CHOICE, choices=_ORIGINS),
            Fact(f"{_ASSET}.file_size", "card.label.size", Kind.OWN, words=size_words),
            Fact(f"{_ASSET}.expires_at", "card.label.expires_on", Kind.MOMENT),
            Fact(f"{_ASSET}.shared_by_name", "card.label.shared_by", icon=Icons.PERSON),
        ),
        hidden={
            f"{_ASSET}.original_filename": "its stored name: the card names it by title and kind",
            f"{_ASSET}.mime_type": "its type, which its kind says",
            f"{_ASSET}.conversation_id": _AN_IDENTIFIER,
        },
        consequences=(DOWNLOAD_STARTS,),
    ),
    "generated_assets.delete": View(
        nature=Nature.DELETE,
        family=_GALLERY,
        facts=(Fact(f"{_ASSETS}.items", "card.label.files", Kind.OWN, words=_file_names),),
    ),
    "generated_assets.retention.update": View(
        nature=Nature.RUN,
        family=_GALLERY,
        facts=(
            Fact(f"{_RETENTION}.items", "card.label.files", Kind.OWN, words=_file_names),
            Fact(f"{_RETENTION}.kept", "card.label.keeping", Kind.CHOICE, choices="asset_keep"),
            Fact(
                _RETENTION,
                "card.label.release_in",
                Kind.OWN,
                words=_release,
                reads=("kept", "release_ttl_hours"),
                icon=Icons.TIMER,
            ),
        ),
        hidden={f"{_RETENTION}.usage": "the account's kept total, against its published quota"},
    ),
    "saved_answer.keep": View(
        nature=Nature.RUN,
        family=_BOOKMARK,
        facts=_answer(_KEPT),
        hidden={
            f"{_KEPT}.kept": "the act itself, which the card's title names",
            f"{_KEPT}.kept_count": "how many answers the account keeps: its quota, checked again",
        },
        consequences=(
            Consequence("card.note.already_kept", f"{_KEPT}.existing_id", said_when_set),
            Consequence("card.note.preview_cut", _KEPT, _shows_only_the_beginning),
            Consequence("card.note.copy_survives"),
            Consequence("card.note.indexing_counts", f"{_KEPT}.automatic_indexing_may_spend"),
        ),
    ),
    "saved_answer.delete": View(
        nature=Nature.DELETE,
        family=_BOOKMARK,
        facts=_answer(_UNKEPT),
        consequences=(
            Consequence("card.note.preview_cut", _UNKEPT, _shows_only_the_beginning),
            Consequence("card.note.original_answer_kept"),
        ),
    ),
    "saved_answer.download": View(
        nature=Nature.RUN,
        family=_BOOKMARK,
        facts=(
            *_answer(_ANSWER_FILE),
            Fact(f"{_ANSWER_FILE}.filename", "card.label.file", icon=Icons.FILE),
            Fact(f"{_ANSWER_FILE}.file_bytes", "card.label.size", Kind.OWN, words=size_words),
        ),
        hidden={
            f"{_ANSWER_FILE}.request": "which kept answer: an identifier, the card shows it",
            f"{_ANSWER_FILE}.content_type": "the file's type, which its name says",
        },
        # The file is the whole copy, whatever its preview shows.
        consequences=(Consequence("card.note.file_holds_whole"), DOWNLOAD_STARTS),
    ),
    "account_export.request": View(
        nature=Nature.RUN,
        family=_ACCOUNT,
        hidden={_EXPORT: "the act itself, which the card's title names"},
        consequences=(
            Consequence("card.note.export_reauth"),
            Consequence("card.note.export_ready_later"),
            _PERSONAL_DATA,
        ),
        # The executor's own condition (``execute_account_export_request``).
        consistent=starts_from(_EXPORT, False),
    ),
    "account_export.download": View(
        nature=Nature.RUN,
        family=_ACCOUNT,
        facts=(
            Fact(f"{_ARCHIVE}.created_at", "card.label.requested_on", Kind.MOMENT),
            Fact(f"{_ARCHIVE}.file_size_bytes", "card.label.size", Kind.OWN, words=size_words),
            Fact(f"{_ARCHIVE}.expires_at", "card.label.available_until", Kind.MOMENT),
        ),
        hidden={
            f"{_ARCHIVE}.completed_at": "when its preparation ended, before it was offered",
            f"{_ARCHIVE}.job_id": _AN_IDENTIFIER,
        },
        consequences=(_PERSONAL_DATA, DOWNLOAD_STARTS),
        # The executor's own condition (``serve_export_download_command``), and
        # the bound its preparation sets.
        consistent=every(starts_from_nothing(_ARCHIVE), _approval_ends_with_its_archive),
    ),
    "email_share.send": View(
        nature=Nature.RUN,
        family=_EMAIL,
        facts=(
            Fact(f"{_MAIL}.recipients", "card.label.recipients", icon=Icons.PERSON),
            Fact(f"{_MAIL}.route", "card.label.sent_through", Kind.CHOICE, choices="email_route"),
            Fact(f"{_MAIL}.request.subject", "card.label.subject"),
            Fact(f"{_MAIL}.request.message", "card.label.message", Kind.BLOCK),
            Fact(f"{_MAIL}.filename", "card.label.attachment", icon=Icons.ATTACHMENT),
            Fact(f"{_MAIL}.file_bytes", "card.label.size", Kind.OWN, words=size_words),
            Fact(f"{_MAIL}.answer_preview", "card.label.answer", Kind.PROSE),
        ),
        # An answer leaves whole, as a file, whatever its preview shows.
        consequences=(
            Consequence("card.note.file_holds_whole", f"{_MAIL}.answer_preview", said_when_set),
        ),
    ),
}
