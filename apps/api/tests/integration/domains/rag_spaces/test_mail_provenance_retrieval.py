"""A retrieved mail passage is told the message it belongs to, at reading.

ADR-262 amendment 2026-12-21: the date and the sender of a passage of a followed thread
are derived from the passages already stored, in the search's own snapshot; nothing is
written, and only a mail document is read so.
"""

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock
from uuid import UUID

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.domains.rag_spaces.mail_provenance import MailProvenance
from src.domains.rag_spaces.mail_render import render_thread
from src.domains.rag_spaces.models import RAGDocumentSourceType
from src.domains.rag_spaces.processing import split_into_passages
from src.domains.rag_spaces.repository import RAGChunkRepository
from src.domains.rag_spaces.retrieval import retrieve_rag_context
from tests.helpers.committed_users import commit_owner
from tests.helpers.rag_passages import SYNTHETIC_VECTOR, build_passages, seed_document

pytestmark = pytest.mark.integration

_START = datetime(2026, 3, 2, 9, 0, tzinfo=UTC)


async def _index(
    engine: AsyncEngine, identities: list[UUID], text: str, *, source_type: str
) -> UUID:
    """Commit a document of the given source, its passages written through the door."""
    owner = await commit_owner(engine, identities)
    async with AsyncSession(engine) as db:
        document = await seed_document(db, owner)
        document.source_type = source_type
        await RAGChunkRepository(db).bulk_create_chunks(
            build_passages(document, split_into_passages(text))
        )
        await db.commit()
    return owner


def _thread(bodies: Sequence[str]) -> str:
    messages: list[dict[str, Any]] = [
        {
            "id": f"m{index}",
            "subject": "Quarterly plan" if index == 0 else "",
            "from": f"Sender {index} <s{index}@example.test>",
            "internalDate": str(int((_START + timedelta(hours=index)).timestamp() * 1000)),
            "body": body,
            "payload": {},
        }
        for index, body in enumerate(bodies)
    ]
    return render_thread({"id": "thread", "messages": messages}, max_chars=1_000_000).markdown


async def _search(owner: UUID, monkeypatch: pytest.MonkeyPatch) -> dict[str, object]:
    """Every passage of the account, by the real search path (one vector for all)."""
    monkeypatch.setattr(
        "src.domains.rag_spaces.retrieval.embed_rag_query_cached",
        AsyncMock(return_value=list(SYNTHETIC_VECTOR)),
    )
    context = await retrieve_rag_context(owner, "What did the third message say?", limit=50)
    assert context is not None
    return {chunk.content: chunk.provenance for chunk in context.chunks}


async def test_a_passage_of_the_third_message_is_labelled_with_it(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Its opening passage carries its header; its last passage, thousands of characters on, not."""
    filler = " ".join(["Routine words about the delivery calendar."] * 60)
    bodies = [
        f"First message. {filler}",
        f"Second message. {filler}",
        f"zebra opening. {filler} zebra closing.",
    ]
    owner = await _index(
        async_engine, committed_user_ids, _thread(bodies), source_type=RAGDocumentSourceType.MAIL
    )

    found = await _search(owner, monkeypatch)

    third = MailProvenance(sent_at=_START + timedelta(hours=2), sender="Sender 2 <s2@example.test>")
    for marker in ("zebra opening", "zebra closing"):
        labels = [provenance for content, provenance in found.items() if marker in content]
        assert labels == [third], marker
    assert all(provenance is not None for provenance in found.values())


async def test_a_document_that_is_not_mail_gets_no_provenance(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    """An uploaded note copying a header line is still a note."""
    text = "# Notes\n\n## 2026-03-02T09:00+00:00 Ana\n\nCopied from a thread, kept as a note."
    owner = await _index(
        async_engine, committed_user_ids, text, source_type=RAGDocumentSourceType.UPLOAD
    )

    found = await _search(owner, monkeypatch)

    assert found and all(provenance is None for provenance in found.values())
