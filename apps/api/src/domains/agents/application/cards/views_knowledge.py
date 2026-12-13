"""The cards of the knowledge space operations: spaces, linked sources, documents (ADR-410).

A knowledge space is a name, a purpose and the documents it holds; a source is
a folder (on Google Drive or OneDrive: the envelope does not say which, so no
card names a provider) or a Gmail label it follows. The envelopes of these operations
carry the scope the server checks again at execution (quotas, capacities,
limits): what the person reads is the thing, where it is, and the effects no
row shows — what is imported and paid for, what is kept, what may come back.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Final

from src.domains.agents.application.cards.model import (
    Consequence,
    Fact,
    Kind,
    Nature,
    Show,
    View,
    said_when_any,
    said_when_false,
    said_when_one_is,
    said_when_positive,
)
from src.domains.agents.application.cards.shared import DOWNLOAD_STARTS, PERMANENT, size_words
from src.domains.agents.display.icons import Icons
from src.domains.rag_spaces.document_access import (
    MANAGED_DOCUMENT_CODES,
    UNDELETABLE_DOCUMENT_KINDS,
)

_FAMILY: Final = "space"

_CREATED: Final = "space_create"
_EDITED: Final = "space_update"
_REMOVED: Final = "space_delete"
_LINKED: Final = "source_to_link"
_SYNCED: Final = "source_to_sync"
_UNLINKED: Final = "source_to_unlink"
_DELETED_SOURCE: Final = "source_to_delete"
_DOWNLOADED: Final = "document_to_download"
_UPLOADED: Final = "document_to_upload"
_ARCHIVED: Final = "archive_to_download"
_DELETED_DOCUMENTS: Final = "documents_to_delete"
_MOVED: Final = "documents_to_move"

_A_QUOTA: Final = "how many the account already holds: a bound the server checks again"
_AN_IDENTIFIER: Final = "an identifier: the card names the thing"

#: The documents another surface re-creates when one is deleted by hand: a
#: synced or meeting document « is re-created by its owner and may be dropped »
#: (``rag_spaces.document_access``); a kept answer is never deleted here.
_RECREATED_BY_THEIR_SOURCE: Final = tuple(
    sorted(set(MANAGED_DOCUMENT_CODES) - UNDELETABLE_DOCUMENT_KINDS)
)


def _source(root: str) -> tuple[Fact, ...]:
    """What every source card says: the source, what it is, the space it feeds."""
    return (
        Fact(f"{root}.source_name", "card.label.source"),
        Fact(f"{root}.kind", "card.label.kind", Kind.CHOICE, choices="source_kind"),
        Fact(f"{root}.space.name", "card.label.space", icon=Icons.FOLDER),
    )


def _documents(path: str) -> Fact:
    """The documents of an operation, by their names."""
    return Fact(path, "card.label.documents", icon=Icons.FILE)


def _paused(space: str) -> Consequence:
    """A destination space that is paused: what lands there serves no answer yet."""
    return Consequence(
        "card.note.target_paused", f"{space}.is_active", said_when_false, Icons.WARNING
    )


KNOWLEDGE_VIEWS: Final[Mapping[str, View]] = {
    "knowledge_space.create": View(
        nature=Nature.CREATE,
        family=_FAMILY,
        facts=(
            Fact(f"{_CREATED}.configuration.name", "card.label.name"),
            Fact(f"{_CREATED}.configuration.description", "card.label.description", Kind.BLOCK),
        ),
        hidden={f"{_CREATED}.owned_count": _A_QUOTA},
    ),
    "knowledge_space.update": View(
        nature=Nature.UPDATE,
        family=_FAMILY,
        facts=(
            Fact(f"{_EDITED}.space.name", "card.label.name"),
            Fact(
                f"{_EDITED}.space.description", "card.label.description", Kind.BLOCK, Show.CHANGED
            ),
            Fact(
                f"{_EDITED}.space.is_active",
                "card.label.status",
                Kind.CHOICE,
                Show.CHANGED,
                choices="space_activity",
            ),
            Fact(f"{_EDITED}.space.is_favorite", "card.label.favorite", show=Show.CHANGED),
        ),
        consequences=(
            Consequence(
                "card.note.space_paused",
                f"{_EDITED}.space.is_active",
                said_when_false,
                changed_only=True,
            ),
        ),
    ),
    "knowledge_space.delete": View(
        nature=Nature.DELETE,
        family=_FAMILY,
        facts=(
            Fact(f"{_REMOVED}.space.name", "card.label.space", icon=Icons.FOLDER),
            # The whole count is said even at zero: nothing lost is worth knowing.
            Fact(f"{_REMOVED}.documents", "card.label.documents", icon=Icons.FILE),
            Fact(
                f"{_REMOVED}.drive_sources[*].name",
                "card.label.drive_folders",
                icon=Icons.FOLDER_OPEN,
            ),
            Fact(f"{_REMOVED}.mail_sources[*].name", "card.label.gmail_labels"),
        ),
        consequences=(
            PERMANENT,
            Consequence("card.note.originals_kept", f"{_REMOVED}.drive_sources", said_when_any),
            Consequence("card.note.originals_kept", f"{_REMOVED}.mail_sources", said_when_any),
        ),
    ),
    "knowledge_source.link": View(
        nature=Nature.CREATE,
        family=_FAMILY,
        facts=_source(_LINKED),
        hidden={
            f"{_LINKED}.automatic_sync": "said by the sentence on what follows",
            f"{_LINKED}.owned_count": _A_QUOTA,
            f"{_LINKED}.source_linked": "the act itself, which the card's title names",
        },
        consequences=(
            # Nothing is indexed at linking (``indexed_now`` is always false).
            Consequence("card.note.source_follows", f"{_LINKED}.automatic_sync"),
            _paused(f"{_LINKED}.space"),
        ),
    ),
    "knowledge_source.sync": View(
        nature=Nature.RUN,
        family=_FAMILY,
        facts=_source(_SYNCED),
        hidden={
            f"{_SYNCED}.sync_accepted": "the act itself, which the card's title names",
            f"{_SYNCED}.sync_status": "the source's own state, which a sync moves to « syncing »",
        },
        consequences=(
            Consequence(
                "card.note.import_counts", f"{_SYNCED}.provider_quotas_and_embedding_costs"
            ),
            Consequence(
                "card.note.absent_removed",
                f"{_SYNCED}.removes_absent_content_after_complete_listing",
                icon=Icons.WARNING,
            ),
            _paused(f"{_SYNCED}.space"),
        ),
    ),
    "knowledge_source.unlink": View(
        nature=Nature.DELETE,
        family=_FAMILY,
        facts=_source(_UNLINKED),
        consequences=(
            # The service always retains them (``documents_retained``): said when there are some.
            Consequence("card.note.documents_kept", f"{_UNLINKED}.documents", said_when_positive),
        ),
    ),
    "knowledge_source.delete": View(
        nature=Nature.DELETE,
        family=_FAMILY,
        facts=(
            *_source(_DELETED_SOURCE),
            Fact(f"{_DELETED_SOURCE}.documents", "card.label.documents", icon=Icons.FILE),
        ),
        consequences=(
            Consequence(
                "card.note.source_documents_removed",
                f"{_DELETED_SOURCE}.documents",
                said_when_positive,
                Icons.WARNING,
            ),
        ),
    ),
    "knowledge_document.download": View(
        nature=Nature.RUN,
        family=_FAMILY,
        facts=(
            Fact(f"{_DOWNLOADED}.original_filename", "card.label.file", icon=Icons.FILE),
            Fact(f"{_DOWNLOADED}.space_name", "card.label.space", icon=Icons.FOLDER),
            Fact(f"{_DOWNLOADED}.file_size_bytes", "card.label.size", Kind.OWN, words=size_words),
        ),
        hidden={
            f"{_DOWNLOADED}.document_id": _AN_IDENTIFIER,
            f"{_DOWNLOADED}.space_id": _AN_IDENTIFIER,
            f"{_DOWNLOADED}.content_type": "the file's type, which its name says",
        },
        consequences=(DOWNLOAD_STARTS,),
    ),
    "knowledge_document.upload": View(
        nature=Nature.CREATE,
        family=_FAMILY,
        facts=(
            Fact(f"{_UPLOADED}.space.name", "card.label.space", icon=Icons.FOLDER),
            Fact(
                f"{_UPLOADED}.max_file_size_bytes",
                "card.label.max_file_size",
                Kind.OWN,
                words=size_words,
            ),
        ),
        hidden={
            f"{_UPLOADED}.space": "the destination's own record: named above, a pause said below",
            f"{_UPLOADED}.allowed_content_types": "the formats the browser's file picker offers",
            f"{_UPLOADED}.document_count": "the space's capacity, checked again at the upload",
            f"{_UPLOADED}.max_documents": "the space's capacity, checked again at the upload",
            f"{_UPLOADED}.browser_file_confirmation_required": "said by the sentence below",
            f"{_UPLOADED}.indexing_cost_may_apply": "said by the sentence below",
        },
        consequences=(
            Consequence("card.note.pick_file", f"{_UPLOADED}.browser_file_confirmation_required"),
            Consequence("card.note.indexing_counts", f"{_UPLOADED}.indexing_cost_may_apply"),
            _paused(f"{_UPLOADED}.space"),
        ),
    ),
    "knowledge_documents.archive": View(
        nature=Nature.RUN,
        family=_FAMILY,
        facts=(
            Fact(f"{_ARCHIVED}.space_name", "card.label.space", icon=Icons.FOLDER),
            _documents(f"{_ARCHIVED}.documents[*].original_filename"),
        ),
        hidden={
            f"{_ARCHIVED}.space_id": _AN_IDENTIFIER,
            f"{_ARCHIVED}.documents[*].document_id": _AN_IDENTIFIER,
            f"{_ARCHIVED}.documents[*].member_name": "its name in the archive, its own made unique",
            f"{_ARCHIVED}.documents[*].file_size_bytes": "the archive's sizes, bounded by the server",
            f"{_ARCHIVED}.documents[*].present": "said by the sentence on a missing file",
        },
        consequences=(
            Consequence(
                "card.note.missing_files",
                f"{_ARCHIVED}.documents[*].present",
                said_when_one_is(False),
                Icons.WARNING,
            ),
            DOWNLOAD_STARTS,
        ),
    ),
    "knowledge_documents.delete": View(
        nature=Nature.DELETE,
        family=_FAMILY,
        facts=(
            Fact(f"{_DELETED_DOCUMENTS}.space.name", "card.label.space", icon=Icons.FOLDER),
            _documents(f"{_DELETED_DOCUMENTS}.items[*].original_filename"),
        ),
        consequences=(
            Consequence(
                "card.note.may_be_recreated",
                f"{_DELETED_DOCUMENTS}.items[*].source_type",
                said_when_one_is(*_RECREATED_BY_THEIR_SOURCE),
            ),
        ),
    ),
    "knowledge_documents.move": View(
        nature=Nature.RUN,
        family=_FAMILY,
        facts=(
            _documents(f"{_MOVED}.items[*].original_filename"),
            Fact(f"{_MOVED}.source.name", "card.label.from_space", icon=Icons.FOLDER),
            Fact(f"{_MOVED}.target.name", "card.label.to_space", icon=Icons.FOLDER),
        ),
        hidden={f"{_MOVED}.target_documents": "the destination's capacity, checked again"},
        consequences=(
            _paused(f"{_MOVED}.target"),
            Consequence(
                "card.note.files_already_missing",
                f"{_MOVED}.missing_files",
                said_when_any,
                Icons.WARNING,
            ),
        ),
    ),
}
