"""A proposal's routes on PostgreSQL: shown before, revised and after, then decided once."""

import asyncio
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from io import BytesIO
from uuid import UUID, uuid4
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from fastapi import UploadFile
from lxml import etree
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.exceptions import BaseAPIException
from src.domains.users.models import User
from src.domains.writing import review_router
from src.domains.writing.proposal_word import (
    accepted_word_content,
    proposal_packages,
    rendered_package,
)
from src.domains.writing.review import ProposalMaterial, WritingReview
from src.domains.writing.review_schemas import (
    AcceptWordProposal,
    ProposedEdit,
    ReviewCommand,
    WordParagraphPlan,
    WordRangeEdit,
    WritingScope,
)
from src.domains.writing.schemas import CreateDocument, RevisionCommand, SaveDocument
from src.domains.writing.service import WritingService
from src.domains.writing.word_files import new_word
from src.domains.writing.word_package import WORD
from src.domains.writing.word_proposal import WordProposalPackages
from src.domains.writing.word_revisions import paragraph_properties
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration

_EDIT = ProposedEdit(
    word_edits=(
        WordRangeEdit(
            first=0,
            last=1,
            paragraphs=(WordParagraphPlan(text="One clear paragraph", like=0),),
        ),
    ),
    revised_at=datetime(2026, 11, 26, 9, 30, tzinfo=UTC),
    note="Two paragraphs merged.",
)


@pytest.fixture
async def owner(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> User:
    """An account whose routes open their sessions on the test database."""

    @asynccontextmanager
    async def session() -> AsyncIterator[AsyncSession]:
        async with AsyncSession(async_engine, expire_on_commit=False) as db:
            yield db
            await db.commit()

    monkeypatch.setattr(review_router, "get_db_context", session)
    monkeypatch.setattr(settings, "writing_enabled", True)
    monkeypatch.setattr(settings, "writing_docx_enabled", True)
    return User(id=await commit_owner(async_engine, committed_user_ids))


async def _word_proposal(
    engine: AsyncEngine, owner: User, change: ProposedEdit = _EDIT
) -> tuple[UUID, UUID]:
    prepared, raw = await asyncio.to_thread(
        new_word,
        CreateDocument(
            command_id=uuid4(),
            title="Draft",
            format="docx",
            text="First paragraph\nSecond paragraph\nKept paragraph",
        ),
    )
    async with AsyncSession(engine) as db:
        created = await WritingService(db).create(owner.id, prepared, original=raw, origin="create")
        proposal = await WritingReview(db).propose(
            owner.id, created.document.id, 1, WritingScope(), change
        )
        await db.commit()
    return created.document.id, proposal.id


def _refusal(error: pytest.ExceptionInfo[BaseAPIException]) -> tuple[int, object]:
    return error.value.status_code, error.value.detail


async def test_a_word_proposal_is_shown_as_revisions_then_accepted_once(
    async_engine: AsyncEngine, owner: User
) -> None:
    document, suggestion = await _word_proposal(async_engine, owner)

    shown = await review_router.read_proposal_review(document, suggestion, owner)

    # The material names the proposal it shows, and the request an acceptance may send.
    assert shown.proposal_id == suggestion and shown.upload_max_bytes > 0
    assert shown.format == "docx" and shown.initial is None and shown.final is None
    assert shown.native is not None and shown.revision_ids
    assert shown.pending_word_revisions is False
    assert (shown.revision_author, shown.revision_date) == ("LIA", "2026-11-26T09:30:00Z")

    modified_text = ReviewCommand(
        command_id=uuid4(), expected_revision=1, decision="accept", text="Other words"
    )
    with pytest.raises(BaseAPIException) as flat:
        await review_router.decide_proposal(document, suggestion, modified_text, owner)
    assert _refusal(flat) == (409, {"error_code": "writing_word_scope_conflict"})

    accept = ReviewCommand(command_id=uuid4(), expected_revision=1, decision="accept")
    result = await review_router.decide_proposal(document, suggestion, accept, owner)

    assert (result.document.revision, result.text) == (2, "One clear paragraph\nKept paragraph")
    assert await review_router.decide_proposal(document, suggestion, accept, owner) == result
    listed = await review_router.read_proposals(document, owner)
    assert [(item.id, item.state) for item in listed] == [(suggestion, "accepted")]


async def test_a_note_only_word_proposal_is_dismissed_never_accepted(
    async_engine: AsyncEngine, owner: User
) -> None:
    document, suggestion = await _word_proposal(
        async_engine, owner, ProposedEdit(note="A finding about the second paragraph.")
    )

    shown = await review_router.read_proposal_review(document, suggestion, owner)
    assert shown.native is None and shown.revision_ids == ()

    accept = ReviewCommand(command_id=uuid4(), expected_revision=1, decision="accept")
    with pytest.raises(BaseAPIException) as note_only:
        await review_router.decide_proposal(document, suggestion, accept, owner)
    assert _refusal(note_only)[1] == {"error_code": "writing_review_note_only"}

    reject = ReviewCommand(command_id=uuid4(), expected_revision=1, decision="reject")
    kept = await review_router.decide_proposal(document, suggestion, reject, owner)
    assert kept.document.revision == 1


async def test_a_modified_word_proposal_is_accepted_from_the_packages_the_reader_exported(
    async_engine: AsyncEngine, owner: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    document, suggestion = await _word_proposal(async_engine, owner)
    async with AsyncSession(async_engine) as db:
        material = await WritingReview(db).material(owner.id, document, suggestion)
    assert material.source is not None
    packages = await asyncio.to_thread(
        proposal_packages,
        material.source,
        material.snapshot.to_content(),
        material.payload.anchor,
        material.payload.change,
    )
    command = AcceptWordProposal(command_id=uuid4(), expected_revision=1).model_dump_json()

    def upload(data: bytes, name: str) -> UploadFile:
        return UploadFile(file=BytesIO(data), filename=name)

    with pytest.raises(BaseAPIException) as unreadable:
        await review_router.accept_modified_proposal(
            document, suggestion, "{", upload(packages.final, "final.docx"), None, owner
        )
    assert _refusal(unreadable) == (422, {"error_code": "writing_invalid_file"})
    with monkeypatch.context() as small:
        small.setattr(settings, "max_request_body_bytes", 16)
        with pytest.raises(BaseAPIException) as large:
            await review_router.accept_modified_proposal(
                document, suggestion, command, upload(packages.final, "final.docx"), None, owner
            )
    assert _refusal(large)[0] == 413

    result = await review_router.accept_modified_proposal(
        document,
        suggestion,
        command,
        upload(packages.final, "final.docx"),
        upload(packages.revision, "tracked.docx"),
        owner,
    )

    assert (result.document.revision, result.text) == (2, "One clear paragraph\nKept paragraph")
    async with AsyncSession(async_engine) as db:
        documents = WritingService(db)
        source = await documents.native_source(owner.id, result)
        assert await documents.review_rendition(result, source) is not None


async def test_a_text_proposal_is_shown_as_the_two_documents(
    async_engine: AsyncEngine, owner: User
) -> None:
    async with AsyncSession(async_engine) as db:
        created = await WritingService(db).create(
            owner.id,
            CreateDocument(command_id=uuid4(), title="Notes", format="md", text="A typo here"),
        )
        proposal = await WritingReview(db).propose(
            owner.id,
            created.document.id,
            1,
            WritingScope(start=2, end=6),
            ProposedEdit(replacement="word"),
        )
        await db.commit()

    shown = await review_router.read_proposal_review(created.document.id, proposal.id, owner)

    assert (shown.format, shown.initial, shown.final) == ("md", "A typo here", "A word here")
    assert shown.native is None


async def _packages(
    engine: AsyncEngine, owner: User, document: UUID, suggestion: UUID
) -> tuple[ProposalMaterial, WordProposalPackages]:
    async with AsyncSession(engine) as db:
        material = await WritingReview(db).material(owner.id, document, suggestion)
    assert material.source is not None
    return material, await asyncio.to_thread(
        proposal_packages,
        material.source,
        material.snapshot.to_content(),
        material.payload.anchor,
        material.payload.change,
    )


def _upload(data: bytes, name: str) -> UploadFile:
    return UploadFile(file=BytesIO(data), filename=name)


def _accept_command() -> str:
    return AcceptWordProposal(command_id=uuid4(), expected_revision=1).model_dump_json()


def _rewritten(raw: bytes, edit: Callable[[etree._Element], None]) -> bytes:
    """The same package, its body changed by ``edit``."""
    out = BytesIO()
    with ZipFile(BytesIO(raw)) as source, ZipFile(out, "w", ZIP_DEFLATED) as target:
        for item in source.infolist():
            data = source.read(item.filename)
            if item.filename == "word/document.xml":
                root = etree.fromstring(data)
                edit(root)
                data = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
            target.writestr(item, data)
    return out.getvalue()


def _revision(tag: str, author: str, date: str, identity: str) -> etree._Element:
    return etree.Element(
        WORD + tag, {WORD + "id": identity, WORD + "author": author, WORD + "date": date}
    )


def _person_left_a_revision(root: etree._Element) -> None:
    """A word the person typed in the reader, still a revision: the engine skipped it."""
    paragraph = next(root.iter(WORD + "p"))
    inserted = _revision("ins", "Jeanne", "2026-11-26T10:00:00Z", "900")
    run = etree.SubElement(inserted, WORD + "r")
    etree.SubElement(run, WORD + "t").text = "Note "
    paragraph.insert(1, inserted)


def _last_mark_deleted(root: etree._Element) -> None:
    """The body's last paragraph mark deleted: no paragraph follows it to merge into."""
    last = list(root.iter(WORD + "p"))[-1]
    props = paragraph_properties(last)
    mark = props.find(WORD + "rPr")
    if mark is None:
        mark = etree.SubElement(props, WORD + "rPr")
    mark.append(_revision("del", "Ana", "2026-11-20T10:00:00Z", "901"))


async def test_an_uploaded_acceptance_is_held_to_the_proposal_it_accepts(
    async_engine: AsyncEngine, owner: User
) -> None:
    document, suggestion = await _word_proposal(async_engine, owner)
    material, packages = await _packages(async_engine, owner, document, suggestion)
    assert material.source is not None
    unchanged = await asyncio.to_thread(
        rendered_package, material.source, material.snapshot.to_content()
    )

    # Every change removed: nothing is accepted, the person dismisses the proposal instead.
    with pytest.raises(BaseAPIException) as nothing:
        await review_router.accept_modified_proposal(
            document, suggestion, _accept_command(), _upload(unchanged, "final.docx"), None, owner
        )
    assert _refusal(nothing) == (409, {"error_code": "writing_review_unchanged"})
    # A reader that exported before deciding the changes still holds LIA's own revisions.
    with pytest.raises(BaseAPIException) as unresolved:
        await review_router.accept_modified_proposal(
            document,
            suggestion,
            _accept_command(),
            _upload(packages.revision, "final.docx"),
            None,
            owner,
        )
    assert _refusal(unresolved) == (409, {"error_code": "writing_review_unresolved"})

    # A tracked file that does not describe the accepted document is not kept as its rendition.
    result = await review_router.accept_modified_proposal(
        document,
        suggestion,
        _accept_command(),
        _upload(packages.final, "final.docx"),
        _upload(unchanged, "tracked.docx"),
        owner,
    )

    assert result.document.revision == 2
    async with AsyncSession(async_engine) as db:
        documents = WritingService(db)
        source = await documents.native_source(owner.id, result)
        assert await documents.review_rendition(result, source) is None


async def test_a_reader_that_left_a_revision_undecided_is_refused_and_a_bad_rendition_dropped(
    async_engine: AsyncEngine, owner: User
) -> None:
    document, suggestion = await _word_proposal(async_engine, owner)
    _, packages = await _packages(async_engine, owner, document, suggestion)
    undecided = await asyncio.to_thread(_rewritten, packages.final, _person_left_a_revision)
    broken = await asyncio.to_thread(_rewritten, packages.revision, _last_mark_deleted)

    # A revision the head did not hold, whoever wrote it, is one the reader left undecided.
    with pytest.raises(BaseAPIException) as refused:
        await review_router.accept_modified_proposal(
            document, suggestion, _accept_command(), _upload(undecided, "final.docx"), None, owner
        )
    assert _refusal(refused) == (409, {"error_code": "writing_review_unresolved"})

    # A rendition whose revisions cannot all be accepted describes nothing: it is dropped,
    # and the acceptance itself goes through.
    result = await review_router.accept_modified_proposal(
        document,
        suggestion,
        _accept_command(),
        _upload(packages.final, "final.docx"),
        _upload(broken, "tracked.docx"),
        owner,
    )
    assert result.document.revision == 2
    async with AsyncSession(async_engine) as db:
        documents = WritingService(db)
        source = await documents.native_source(owner.id, result)
        assert await documents.review_rendition(result, source) is None


async def test_a_text_proposal_modified_back_to_the_document_is_not_accepted(
    async_engine: AsyncEngine, owner: User
) -> None:
    async with AsyncSession(async_engine) as db:
        created = await WritingService(db).create(
            owner.id,
            CreateDocument(command_id=uuid4(), title="Notes", format="md", text="A typo here"),
        )
        proposal = await WritingReview(db).propose(
            owner.id,
            created.document.id,
            1,
            WritingScope(start=2, end=6),
            ProposedEdit(replacement="word", note=""),
        )
        await db.commit()
    shown = await review_router.read_proposal_review(created.document.id, proposal.id, owner)
    assert (shown.proposal_id, shown.initial, shown.final) == (
        proposal.id,
        "A typo here",
        "A word here",
    )

    with pytest.raises(BaseAPIException) as unchanged:
        await review_router.decide_proposal(
            created.document.id,
            proposal.id,
            ReviewCommand(
                command_id=uuid4(), expected_revision=1, decision="accept", text="A typo here"
            ),
            owner,
        )
    assert _refusal(unchanged) == (409, {"error_code": "writing_review_unchanged"})
    listed = await review_router.read_proposals(created.document.id, owner)
    assert [item.state for item in listed] == ["pending"]


async def test_a_proposal_is_reached_only_through_its_own_document(
    async_engine: AsyncEngine, owner: User
) -> None:
    document, suggestion = await _word_proposal(async_engine, owner)
    other, _ = await _word_proposal(async_engine, owner)

    for read in (
        review_router.read_proposal_review(other, suggestion, owner),
        review_router.decide_proposal(
            other,
            suggestion,
            ReviewCommand(command_id=uuid4(), expected_revision=1, decision="accept"),
            owner,
        ),
    ):
        with pytest.raises(BaseAPIException) as hidden:
            await read
        assert _refusal(hidden) == (404, {"error_code": "writing_proposal_not_found"})
    assert (await review_router.read_proposal_review(document, suggestion, owner)).native


async def test_a_text_document_is_never_accepted_from_uploaded_packages(
    async_engine: AsyncEngine, owner: User
) -> None:
    async with AsyncSession(async_engine) as db:
        created = await WritingService(db).create(
            owner.id,
            CreateDocument(command_id=uuid4(), title="Notes", format="md", text="A typo here"),
        )
        proposal = await WritingReview(db).propose(
            owner.id,
            created.document.id,
            1,
            WritingScope(start=2, end=6),
            ProposedEdit(note="A note"),
        )
        await db.commit()
    _, raw = await asyncio.to_thread(
        new_word, CreateDocument(command_id=uuid4(), title="W", format="docx", text="Words")
    )

    with pytest.raises(BaseAPIException) as refused:
        await review_router.accept_modified_proposal(
            created.document.id, proposal.id, _accept_command(), _upload(raw, "x.docx"), None, owner
        )
    assert _refusal(refused) == (409, {"error_code": "writing_word_scope_conflict"})
    # A note proposes nothing to accept, even as a text the person wrote.
    with pytest.raises(BaseAPIException) as note:
        await review_router.decide_proposal(
            created.document.id,
            proposal.id,
            ReviewCommand(
                command_id=uuid4(), expected_revision=1, decision="accept", text="Other words"
            ),
            owner,
        )
    assert _refusal(note) == (409, {"error_code": "writing_review_note_only"})


async def test_an_acceptance_built_on_a_head_that_moved_meanwhile_is_refused(
    async_engine: AsyncEngine, owner: User
) -> None:
    document, suggestion = await _word_proposal(async_engine, owner)
    command = RevisionCommand(command_id=uuid4(), expected_revision=1)
    async with AsyncSession(async_engine) as db:
        material = await WritingReview(db).acceptance_material(
            owner.id, document, suggestion, command
        )
        await db.commit()
    assert isinstance(material, ProposalMaterial)
    content = await asyncio.to_thread(
        accepted_word_content,
        material.source,
        material.snapshot,
        material.payload.anchor,
        material.payload.change,
        command_id=command.command_id,
    )
    # The person saves while the acceptance is being built outside SQL.
    async with AsyncSession(async_engine) as db:
        await WritingService(db).save(
            owner.id,
            document,
            SaveDocument(command_id=uuid4(), expected_revision=1, title="Renamed"),
        )
        await db.commit()

    async with AsyncSession(async_engine) as db:
        with pytest.raises(BaseAPIException) as moved:
            await WritingReview(db).accept_word(owner.id, document, suggestion, command, content)
        assert moved.value.status_code == 409
        await db.rollback()
    async with AsyncSession(async_engine) as db:
        listed = (await WritingReview(db).listing(owner.id, document)).views()
        assert [item.state for item in listed] == ["pending"]
