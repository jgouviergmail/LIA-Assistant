"""The file and knowledge drafts no test builds, through the production schemas (ADR-410).

Each starts from a recorded draft and changes one stored fact the way the
service would have read it — a file gone from storage, a document a source
imported, an image a connection shared in a conversation, an export whose
preparation ended — then lets the operation's own schema write both sides
(``public_scope``) and the factory seal the envelope.
"""

from __future__ import annotations

from datetime import timedelta
from uuid import uuid4

from src.domains.agents.application.action_preparation import build_action_content
from src.domains.agents.application.asset_delete_schemas import AssetDeleteInput, AssetDeletePatch
from src.domains.agents.application.asset_delete_spec import ASSET_DELETE_OPERATION
from src.domains.agents.application.asset_download_schemas import AssetDownloadPatch
from src.domains.agents.application.asset_download_spec import ASSET_DOWNLOAD_OPERATION
from src.domains.agents.application.bookmark_download_schemas import BookmarkDownloadPatch
from src.domains.agents.application.bookmark_download_spec import BOOKMARK_DOWNLOAD_OPERATION
from src.domains.agents.application.document_archive_schemas import DocumentArchivePatch
from src.domains.agents.application.document_archive_spec import DOCUMENT_ARCHIVE_OPERATION
from src.domains.agents.application.document_delete_schemas import DocumentDeletePatch
from src.domains.agents.application.document_delete_spec import DOCUMENT_DELETE_OPERATION
from src.domains.agents.application.document_move_schemas import DocumentMovePatch
from src.domains.agents.application.document_move_spec import DOCUMENT_MOVE_OPERATION
from src.domains.agents.application.export_download_schemas import ExportDownloadPatch
from src.domains.agents.application.export_download_spec import EXPORT_DOWNLOAD_OPERATION
from tests.unit.domains.agents.application.cards.drafts import prepared, recorded

__all__ = [
    "archive_with_a_missing_file",
    "deletion_of_a_synced_document",
    "deletion_of_untitled_images",
    "export_ready_to_download",
    "image_shared_in_a_conversation",
    "kept_answer_to_download",
    "move_with_a_missing_file",
]


def _intent(operation_id: str) -> dict[str, object]:
    intent = recorded(operation_id)["intent"]
    assert isinstance(intent, dict)
    return intent


def image_shared_in_a_conversation(sharer: str) -> dict[str, object]:
    """A generated image a connection shared, made in a conversation (ADR-316)."""
    selected = AssetDownloadPatch.model_validate(
        _intent("generated_asset.download")
    ).asset_to_download
    item = selected.item.model_copy(update={"shared_by_name": sharer, "conversation_id": uuid4()})
    patch = AssetDownloadPatch(asset_to_download=selected.model_copy(update={"item": item}))
    return prepared(
        build_action_content(
            uuid4(),
            ASSET_DOWNLOAD_OPERATION,
            patch,
            {"asset_to_download": None},
            {"asset_to_download": patch.asset_to_download.public_scope()},
        )
    )


def deletion_of_untitled_images(
    untitled: int, *, titled: tuple[str, ...] = ()
) -> dict[str, object]:
    """Generated images deleted together: some titled, the others named by what they are."""
    selected = AssetDeletePatch.model_validate(_intent("generated_assets.delete")).assets_to_delete
    item, witness = selected.items[0], selected.files[0]
    titles: tuple[str | None, ...] = (*titled, *([None] * untitled))
    ids = tuple(uuid4() for _ in titles)
    items = tuple(
        item.model_copy(update={"id": identity, "title": title})
        for identity, title in zip(ids, titles, strict=True)
    )
    files = tuple(witness.model_copy(update={"id": identity}) for identity in ids)
    patch = AssetDeletePatch(
        assets_to_delete=selected.model_copy(
            update={"request": AssetDeleteInput(ids=ids), "items": items, "files": files}
        )
    )
    return prepared(
        build_action_content(
            uuid4(),
            ASSET_DELETE_OPERATION,
            patch,
            {"assets_to_delete": patch.assets_to_delete.public_scope()},
            {"assets_to_delete": patch.assets_to_delete.public_scope(after=True)},
        )
    )


def archive_with_a_missing_file() -> dict[str, object]:
    """An archive one of whose files is gone from storage: it is listed in a report."""
    selected = DocumentArchivePatch.model_validate(
        _intent("knowledge_documents.archive")
    ).archive_to_download
    first, *others = selected.documents
    gone = first.model_copy(update={"present": False, "file_digest": None})
    patch = DocumentArchivePatch(
        archive_to_download=selected.model_copy(update={"documents": (gone, *others)})
    )
    return prepared(
        build_action_content(
            uuid4(),
            DOCUMENT_ARCHIVE_OPERATION,
            patch,
            {"archive_to_download": None},
            {"archive_to_download": patch.archive_to_download.public_scope()},
        )
    )


def move_with_a_missing_file() -> dict[str, object]:
    """A move one of whose files is already gone from storage (``missing_files``)."""
    selected = DocumentMovePatch.model_validate(
        _intent("knowledge_documents.move")
    ).documents_to_move
    first, *others = selected.documents.files
    files = (first.model_copy(update={"file_digest": None}), *others)
    documents = selected.documents.model_copy(update={"files": files})
    patch = DocumentMovePatch(
        documents_to_move=selected.model_copy(update={"documents": documents})
    )
    return prepared(
        build_action_content(
            uuid4(),
            DOCUMENT_MOVE_OPERATION,
            patch,
            {"documents_to_move": patch.documents_to_move.public_scope()},
            {"documents_to_move": patch.documents_to_move.public_scope(after=True)},
        )
    )


def deletion_of_a_synced_document(source_type: str) -> dict[str, object]:
    """A document a followed source imported, deleted by hand (``require_deletable_document``)."""
    selected = DocumentDeletePatch.model_validate(
        _intent("knowledge_documents.delete")
    ).documents_to_delete
    first, *others = selected.items
    items = (first.model_copy(update={"source_type": source_type}), *others)
    patch = DocumentDeletePatch(documents_to_delete=selected.model_copy(update={"items": items}))
    return prepared(
        build_action_content(
            uuid4(),
            DOCUMENT_DELETE_OPERATION,
            patch,
            {"documents_to_delete": patch.documents_to_delete.public_scope()},
            {"documents_to_delete": patch.documents_to_delete.public_scope(after=True)},
        )
    )


def kept_answer_to_download(answer: str) -> dict[str, object]:
    """A kept answer to download, its preview LIA's own Markdown (``bookmark_download``)."""
    selected = BookmarkDownloadPatch.model_validate(
        _intent("saved_answer.download")
    ).saved_answer_to_download
    patch = BookmarkDownloadPatch(
        saved_answer_to_download=selected.model_copy(update={"answer_preview": answer})
    )
    return prepared(
        build_action_content(
            uuid4(),
            BOOKMARK_DOWNLOAD_OPERATION,
            patch,
            {"saved_answer_to_download": None},
            {"saved_answer_to_download": patch.saved_answer_to_download.public_scope()},
        )
    )


def export_ready_to_download() -> dict[str, object]:
    """An export whose preparation ended, as ``prepare_export_download`` freezes it."""
    archive = ExportDownloadPatch.model_validate(
        _intent("account_export.download")
    ).archive_to_download
    ready = archive.model_copy(update={"completed_at": archive.created_at + timedelta(minutes=5)})
    patch = ExportDownloadPatch(archive_to_download=ready)
    draft = build_action_content(
        uuid4(),
        EXPORT_DOWNLOAD_OPERATION,
        patch,
        {"archive_to_download": None},
        patch.model_dump(mode="json"),
    )
    return prepared(
        draft.model_copy(update={"expires_at": min(draft.expires_at, ready.expires_at)})
    )
