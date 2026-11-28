"""A document's private, durable commands run against PostgreSQL."""

import asyncio
import hashlib
from datetime import UTC, datetime
from io import BytesIO
from uuid import UUID, uuid4

import pytest
from docx import Document
from docx.oxml.ns import qn
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.exceptions import BaseAPIException
from src.domains.writing.proposal_word import (
    accepted_word_content,
    modified_word_content,
    proposal_packages,
)
from src.domains.writing.review import ProposalMaterial, WritingReview
from src.domains.writing.review_schemas import (
    ProposedEdit,
    ReviewCommand,
    WordParagraphPlan,
    WordRangeEdit,
    WritingScope,
)
from src.domains.writing.schemas import (
    ArchiveDocument,
    CreateDocument,
    DocumentView,
    RestoreDocument,
    RevisionCommand,
    SaveDocument,
    WordReplacement,
)
from src.domains.writing.service import WritingService
from src.domains.writing.word_files import new_word
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration


@pytest.fixture
async def owners(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> tuple[UUID, UUID]:
    monkeypatch.setattr(settings, "writing_enabled", True)
    return (
        await commit_owner(async_engine, committed_user_ids),
        await commit_owner(async_engine, committed_user_ids),
    )


async def test_concurrent_autosaves_have_one_winner_and_replay_its_committed_revision(
    async_engine: AsyncEngine, owners: tuple[UUID, UUID]
) -> None:
    owner, stranger = owners
    create = CreateDocument(command_id=uuid4(), title="Private", format="md", text="# Intro\n")
    async with AsyncSession(async_engine) as db:
        original = await WritingService(db).create(owner, create)
        await db.commit()
    doc_id = original.document.id
    edits = [
        SaveDocument(command_id=uuid4(), expected_revision=1, text=line)
        for line in ("First tab 🌿\n", "Second tab e\u0301\n")
    ]

    async def attempt(edit: SaveDocument) -> str:
        async with AsyncSession(async_engine) as db:
            try:
                result = await WritingService(db).save(owner, doc_id, edit)
                await db.commit()
            except BaseAPIException as error:
                await db.rollback()
                assert error.status_code == 409
                return "conflict"
            assert result.document.revision == 2
            return result.text

    verdicts = await asyncio.gather(*(attempt(edit) for edit in edits))
    assert verdicts.count("conflict") == 1
    winner = edits[1] if verdicts[0] == "conflict" else edits[0]
    async with AsyncSession(async_engine) as db:
        service = WritingService(db)
        replay = await service.save(owner, doc_id, winner)
        assert (replay.document.revision, replay.text) == (2, winner.text)
        original_replay = await service.create(owner, create)
        assert (original_replay.document.id, original_replay.document.revision) == (doc_id, 1)
        with pytest.raises(BaseAPIException) as reuse:
            await service.save(
                owner, doc_id, winner.model_copy(update={"text": "Changed identity"})
            )
        assert reuse.value.status_code == 409
        with pytest.raises(BaseAPIException) as denied:
            await service.read(stranger, doc_id)
        assert denied.value.status_code == 404
        first = await service.read(owner, doc_id, revision=1)
    assert first.text == "# Intro\n"


async def test_restore_is_a_new_revision_and_rollback_leaves_no_partial_head(
    async_engine: AsyncEngine, owners: tuple[UUID, UUID]
) -> None:
    owner, _ = owners
    async with AsyncSession(async_engine) as db:
        original = await WritingService(db).create(
            owner, CreateDocument(command_id=uuid4(), title="Notes", format="txt", text="Original")
        )
        await db.commit()
    doc_id = original.document.id
    edit = SaveDocument(command_id=uuid4(), expected_revision=1, title="Changed", text="Human edit")
    async with AsyncSession(async_engine) as db:
        await WritingService(db).save(owner, doc_id, edit)
        await db.rollback()
    async with AsyncSession(async_engine) as db:
        assert (await WritingService(db).read(owner, doc_id)).text == "Original"
        await WritingService(db).save(owner, doc_id, edit)
        await db.commit()
    restore = RestoreDocument(command_id=uuid4(), expected_revision=2, source_revision=1)
    async with AsyncSession(async_engine) as db:
        result = await WritingService(db).restore(owner, doc_id, restore)
        await db.commit()
    assert (result.document.revision, result.document.title, result.text) == (
        3,
        "Notes",
        "Original",
    )
    async with AsyncSession(async_engine) as db:
        service = WritingService(db)
        assert (await service.read(owner, doc_id, revision=2)).text == "Human edit"
        assert (await service.restore(owner, doc_id, restore)).document.revision == 3


async def test_lower_character_ceiling_preserves_reads_and_zero_reopens_writing(
    async_engine: AsyncEngine, owners: tuple[UUID, UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner, _ = owners
    monkeypatch.setattr(settings, "writing_max_text_chars", 0)
    source = "Original text above the later ceiling."
    async with AsyncSession(async_engine) as db:
        saved = await WritingService(db).create(
            owner, CreateDocument(command_id=uuid4(), title="Draft", format="txt", text=source)
        )
        await db.commit()
    monkeypatch.setattr(settings, "writing_max_text_chars", 5)
    async with AsyncSession(async_engine) as db:
        service = WritingService(db)
        assert (await service.read(owner, saved.document.id)).text == source
        assert (await service.read(owner, saved.document.id, 1)).text == source
        update = SaveDocument(
            command_id=uuid4(), expected_revision=1, text=source + " New conclusion."
        )
        with pytest.raises(BaseAPIException) as blocked:
            await service.save(owner, saved.document.id, update)
        assert blocked.value.status_code == 413
        await db.rollback()
    monkeypatch.setattr(settings, "writing_max_text_chars", 0)
    async with AsyncSession(async_engine) as db:
        result = await WritingService(db).save(owner, saved.document.id, update)
        await db.commit()
        assert result.text == update.text
        assert result.document.revision == 2


@pytest.mark.parametrize("selected", [False, True])
async def test_word_formatting_is_versioned_and_restorable(
    async_engine: AsyncEngine,
    owners: tuple[UUID, UUID],
    monkeypatch: pytest.MonkeyPatch,
    selected: bool,
) -> None:
    """Formatting alone advances the head and older sources retain their original styles."""
    monkeypatch.setattr(settings, "writing_docx_enabled", True)
    owner, _ = owners
    prepared, original = await asyncio.to_thread(
        new_word, CreateDocument(command_id=uuid4(), title="Layout", format="docx", text="Words")
    )
    async with AsyncSession(async_engine) as db:
        created = await WritingService(db).create(
            owner, prepared, original=original, origin="create"
        )
        await db.commit()
    doc_id = created.document.id
    edit = WordReplacement.model_validate(
        {
            "id": 0,
            "text": "Words",
            **(
                {
                    "styles": [
                        {"start": 1, "end": 4, "formatting": {"italic": True, "font_size": 18}}
                    ],
                    "paragraph_styles": [
                        {"start": 1, "end": 4, "formatting": {"heading": 2, "alignment": "center"}}
                    ],
                }
                if selected
                else {"formatting": {"italic": True}}
            ),
        }
    )
    style = SaveDocument(
        command_id=uuid4(),
        expected_revision=1,
        word_edits=(edit,),
    )
    async with AsyncSession(async_engine) as db:
        result = await WritingService(db).save(owner, doc_id, style)
        await db.commit()
    assert (result.document.revision, result.text) == (2, "Words")
    async with AsyncSession(async_engine) as db:
        documents = WritingService(db)
        persisted = await documents.read(owner, doc_id)
        formatting = (
            persisted.word_blocks[0].styles[0].formatting
            if selected
            else persisted.word_blocks[0].formatting
        )
        assert formatting is not None and formatting.italic is True
        if selected:
            assert persisted.word_blocks[0].paragraph_styles == edit.paragraph_styles
        unchanged = await documents.save(
            owner, doc_id, SaveDocument(command_id=uuid4(), expected_revision=2, word_edits=(edit,))
        )
        assert unchanged.document.revision == 2
        restored = await documents.restore(
            owner,
            doc_id,
            RestoreDocument(command_id=uuid4(), expected_revision=2, source_revision=1),
        )
        await db.commit()
    assert restored.document.revision == 3
    assert restored.word_blocks == created.word_blocks
    async with AsyncSession(async_engine) as db:
        assert await WritingService(db).read(owner, doc_id, revision=2) == result


async def test_noop_restore_and_review_leave_history_and_old_snapshots_intact(
    async_engine: AsyncEngine, owners: tuple[UUID, UUID]
) -> None:
    """Every history row represents a real change; restoration never rewrites its ancestors."""
    owner, _ = owners
    async with AsyncSession(async_engine) as db:
        documents = WritingService(db)
        created = await documents.create(
            owner, CreateDocument(command_id=uuid4(), title="Notes", format="md", text="First")
        )
        doc_id = created.document.id
        for revision, text in enumerate(("Second", "Third"), start=1):
            await documents.save(
                owner,
                doc_id,
                SaveDocument(command_id=uuid4(), expected_revision=revision, text=text),
            )
        await db.commit()
    async with AsyncSession(async_engine) as db:
        documents = WritingService(db)
        baseline = [await documents.read(owner, doc_id, revision=n) for n in range(1, 4)]
        restored = await documents.restore(
            owner,
            doc_id,
            RestoreDocument(command_id=uuid4(), expected_revision=3, source_revision=1),
        )
        assert restored.document.revision == 4
        noop = RestoreDocument(command_id=uuid4(), expected_revision=4, source_revision=1)
        assert (await documents.restore(owner, doc_id, noop)).document.revision == 4
        assert (await documents.restore(owner, doc_id, noop)).document.revision == 4
        reviews = WritingReview(db)
        proposal = await reviews.propose(
            owner, doc_id, 4, WritingScope(), ProposedEdit(replacement="First")
        )
        await reviews.decide(
            owner,
            doc_id,
            proposal.id,
            ReviewCommand(command_id=uuid4(), expected_revision=4, decision="accept"),
        )
        await db.commit()
    async with AsyncSession(async_engine) as db:
        documents = WritingService(db)
        assert (await documents.history(owner, doc_id, 0)).total == 4
        assert [await documents.read(owner, doc_id, revision=n) for n in range(1, 4)] == baseline


async def test_library_archive_is_not_an_editorial_history_entry(
    async_engine: AsyncEngine, owners: tuple[UUID, UUID]
) -> None:
    owner, _ = owners
    async with AsyncSession(async_engine) as db:
        documents = WritingService(db)
        initial = await documents.create(
            owner, CreateDocument(command_id=uuid4(), title="Notes", format="txt", text="Words")
        )
        archived = await documents.archive(
            owner,
            initial.document.id,
            ArchiveDocument(command_id=uuid4(), expected_revision=1, archived=True),
        )
        assert archived.document.archived
        history = await documents.history(owner, initial.document.id, 0)
        assert history.total == 1
        assert [item.kind for item in history.revisions] == ["create"]
        beyond = await documents.history(owner, initial.document.id, 100)
        assert beyond.total == 1 and not beyond.revisions


async def _accept(
    engine: AsyncEngine,
    owner: UUID,
    document: UUID,
    suggestion: UUID,
    command: RevisionCommand,
    modified: tuple[bytes, bytes] | None = None,
) -> DocumentView:
    """Accept as the router does: read, build outside SQL, commit on a second session."""
    fingerprint = (
        None
        if modified is None
        else hashlib.sha256(modified[0]).digest() + hashlib.sha256(modified[1]).digest()
    )
    async with AsyncSession(engine) as db:
        material = await WritingReview(db).acceptance_material(
            owner, document, suggestion, command, fingerprint=fingerprint
        )
        await db.commit()
    if not isinstance(material, ProposalMaterial):
        return material
    if modified is None:
        content = await asyncio.to_thread(
            accepted_word_content,
            material.source,
            material.snapshot,
            material.payload.anchor,
            material.payload.change,
            command_id=command.command_id,
        )
    else:
        content = await asyncio.to_thread(
            modified_word_content,
            material.source,
            material.snapshot,
            modified[0],
            modified[1],
            command_id=command.command_id,
        )
    async with AsyncSession(engine) as db:
        result = await WritingReview(db).accept_word(
            owner, document, suggestion, command, content, fingerprint=fingerprint
        )
        await db.commit()
    return result


async def test_a_word_proposal_is_accepted_once_with_its_tracked_rendition(
    async_engine: AsyncEngine, owners: tuple[UUID, UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "writing_docx_enabled", True)
    owner, stranger = owners
    initial = "Short introduction\nShort body\nOptional text\nLocked"
    prepared, raw = await asyncio.to_thread(
        new_word, CreateDocument(command_id=uuid4(), title="Draft", format="docx", text=initial)
    )
    summary = ProposedEdit(
        word_edits=(
            WordRangeEdit(
                first=0,
                last=2,
                paragraphs=(
                    WordParagraphPlan(text="Clear introduction", like=0),
                    WordParagraphPlan(text="Detailed body", like=1),
                ),
            ),
        ),
        revised_at=datetime(2026, 11, 26, 9, 30, tzinfo=UTC),
        note="Two paragraphs merged.",
    )
    async with AsyncSession(async_engine) as db:
        documents = WritingService(db)
        created = await documents.create(owner, prepared, original=raw, origin="create")
        doc_id = created.document.id
        reviews = WritingReview(db)
        proposal = await reviews.propose(owner, doc_id, 1, WritingScope(), summary)
        await db.commit()
    accept = RevisionCommand(command_id=uuid4(), expected_revision=1)

    # Another account never reaches the proposal, and a stale head never accepts it.
    with pytest.raises(BaseAPIException) as hidden:
        await _accept(async_engine, stranger, doc_id, proposal.id, accept)
    assert hidden.value.status_code == 404
    with pytest.raises(BaseAPIException) as stale:
        await _accept(
            async_engine,
            owner,
            doc_id,
            proposal.id,
            RevisionCommand(command_id=uuid4(), expected_revision=2),
        )
    assert stale.value.status_code == 409

    result = await _accept(async_engine, owner, doc_id, proposal.id, accept)

    assert (result.document.revision, result.text) == (
        2,
        "Clear introduction\nDetailed body\nLocked",
    )
    assert await _accept(async_engine, owner, doc_id, proposal.id, accept) == result
    async with AsyncSession(async_engine) as db:
        documents = WritingService(db)
        assert ((await WritingReview(db).listing(owner, doc_id)).views())[0].state == "accepted"
        head = await documents.read(owner, doc_id)
        rendition = await documents.review_rendition(
            head, await documents.native_source(owner, head)
        )
        assert rendition is not None
        tracked = await asyncio.to_thread(rendition.materialize)
        # The download keeps the proposal as LIA's revisions, against the document it read.
        body = Document(BytesIO(tracked)).element.body
        authors = {node.get(qn("w:author")) for node in body.iter(qn("w:ins"), qn("w:del"))}
        assert authors == {"LIA"}
        initial_source = await documents.native_source(owner, created)
        assert await documents.review_rendition(created, initial_source) is None
        second = await WritingReview(db).propose(
            owner,
            doc_id,
            2,
            WritingScope(block_id=0),
            summary.model_copy(
                update={
                    "word_edits": (
                        WordRangeEdit(
                            first=0,
                            last=0,
                            paragraphs=(WordParagraphPlan(text="Precise introduction", like=0),),
                        ),
                    )
                }
            ),
        )
        await db.commit()

    # Accepting a proposal the person modified stores their packages, bound to the command.
    async with AsyncSession(async_engine) as db:
        material = await WritingReview(db).material(owner, doc_id, second.id)
    assert material.source is not None
    packages = await asyncio.to_thread(
        proposal_packages,
        material.source,
        material.snapshot.to_content(),
        material.payload.anchor,
        material.payload.change,
    )
    modified = RevisionCommand(command_id=uuid4(), expected_revision=2)
    accepted = await _accept(
        async_engine, owner, doc_id, second.id, modified, (packages.final, packages.revision)
    )
    assert accepted.text.split("\n")[0] == "Precise introduction"
    with pytest.raises(BaseAPIException) as reused:
        await _accept(
            async_engine, owner, doc_id, second.id, modified, (packages.revision, b"other")
        )
    assert reused.value.status_code == 409
