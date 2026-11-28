"""The read route prepares what its reader asked for, and nothing more."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID, uuid4

import pytest

from src.domains.users.models import User
from src.domains.writing import router
from src.domains.writing.native_schemas import NativeEditorDocument
from src.domains.writing.schemas import DocumentSummary, DocumentView, WordBlock

pytestmark = pytest.mark.unit

_PACKAGE = b"the retained Word package"


def _snapshot(document: UUID, kind: Literal["txt", "md", "docx"]) -> DocumentView:
    now = datetime(2026, 11, 26, 9, 0, tzinfo=UTC)
    return DocumentView(
        document=DocumentSummary(
            id=document,
            format=kind,
            title="Notes",
            revision=3,
            created_at=now,
            updated_at=now,
            archived=False,
            has_original=True,
        ),
        text="One paragraph",
        word_blocks=(
            (WordBlock(id=0, text="One paragraph", editable=True),) if kind == "docx" else ()
        ),
    )


class _Service:
    """The service the route reads through, recording every package it is asked for."""

    def __init__(self, snapshot: DocumentView, sources: list[object]) -> None:
        self._snapshot = snapshot
        self._sources = sources

    async def read(self, owner: UUID, document: UUID, revision: int | None) -> DocumentView:
        return self._snapshot

    async def native_source(self, owner: UUID, snapshot: DocumentView) -> bytes:
        self._sources.append(snapshot.document.id)
        return _PACKAGE


@pytest.fixture
def reads(monkeypatch: pytest.MonkeyPatch) -> dict[str, list[object]]:
    """Route the read through an in-memory service; record packages read and opened."""
    calls: dict[str, list[object]] = {"sources": [], "native": []}

    @asynccontextmanager
    async def session() -> AsyncIterator[None]:
        yield None

    def editor_document(raw: bytes, blocks: object, **options: object) -> NativeEditorDocument:
        calls["native"].append(raw)
        return NativeEditorDocument(revision=3, anchors=(), file_base64="AAAA")

    monkeypatch.setattr(router, "get_db_context", session)
    monkeypatch.setattr(router, "editor_document", editor_document)
    return calls


def _serve(
    monkeypatch: pytest.MonkeyPatch, calls: dict[str, list[object]], snapshot: DocumentView
) -> None:
    sources = calls["sources"]
    monkeypatch.setattr(router, "WritingService", lambda db: _Service(snapshot, sources))


async def test_text_representation_reads_no_package_and_builds_no_page(
    monkeypatch: pytest.MonkeyPatch, reads: dict[str, list[object]]
) -> None:
    document = uuid4()
    _serve(monkeypatch, reads, _snapshot(document, "docx"))

    result = await router.read_document(
        document, revision=3, user=User(id=uuid4()), representation="text"
    )

    assert reads == {"sources": [], "native": []}
    assert result.text == "One paragraph"
    assert [block.text for block in result.word_blocks] == ["One paragraph"]
    assert result.native_editor is None
    assert result.word_layout == ()
    assert result.word_structure == ()


async def test_native_representation_still_opens_the_package(
    monkeypatch: pytest.MonkeyPatch, reads: dict[str, list[object]]
) -> None:
    document = uuid4()
    snapshot = _snapshot(document, "docx")
    _serve(monkeypatch, reads, snapshot)

    async def render_file(view: DocumentView, raw: object) -> object:
        class _Rendered:
            content = _PACKAGE

        return _Rendered()

    monkeypatch.setattr(router, "render_file", render_file)

    result = await router.read_document(
        document, revision=3, user=User(id=uuid4()), representation="native"
    )

    assert reads["sources"] == [document]
    assert reads["native"] == [_PACKAGE]
    assert result.native_editor is not None


async def test_a_text_document_never_reads_a_package(
    monkeypatch: pytest.MonkeyPatch, reads: dict[str, list[object]]
) -> None:
    document = uuid4()
    _serve(monkeypatch, reads, _snapshot(document, "md"))

    representations: tuple[Literal["preview", "native", "text"], ...] = (
        "preview",
        "native",
        "text",
    )
    for representation in representations:
        result = await router.read_document(
            document, revision=None, user=User(id=uuid4()), representation=representation
        )
        assert result.text == "One paragraph"

    assert reads == {"sources": [], "native": []}
