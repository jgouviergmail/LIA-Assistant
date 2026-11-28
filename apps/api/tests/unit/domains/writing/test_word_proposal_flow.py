"""A free request on a selection of bullets proposes every selected paragraph, as revisions.

26 Nov 2026: selecting a list of bullets and sub-bullets and asking « résume » showed only the
first bullet in the proposal. The request is followed here from the browser's selection to the
revision the acceptance appends, with the model replaced by its answer.
"""

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from io import BytesIO
from uuid import uuid4

import pytest
from docx import Document
from langchain_core.language_models import BaseChatModel
from langchain_core.language_models.fake_chat_models import FakeListChatModel
from langchain_core.messages import BaseMessage
from pydantic import BaseModel

from src.core.constants import WRITING_ASSIST_SLOT
from src.domains.chat.service import TrackingContext
from src.domains.llm_config.constants import LLM_DEFAULTS
from src.domains.writing import assist_model
from src.domains.writing.assist_jobs import WritingDispatch
from src.domains.writing.assist_model import WritingModel, needs_word_passage
from src.domains.writing.assist_schemas import AssistCommand, WordPassageProposal
from src.domains.writing.proposal_word import (
    accepted_word_content,
    check_word_proposal,
    proposal_review,
    read_word_passage,
)
from src.domains.writing.review_schemas import WritingScope
from src.domains.writing.review_scope import capture_scope
from src.domains.writing.schemas import DocumentSummary, DocumentView
from src.domains.writing.word_files import import_word
from src.infrastructure.cache.pricing_cache import PricingCacheData
from src.infrastructure.observability.callbacks import TokenTrackingCallback

pytestmark = pytest.mark.unit

_INTERVIEW = [
    ("Heading 1", "Détails de l'entretien"),
    ("List Bullet", "D'autres indicateurs seraient intéressants à suivre :"),
    ("List Bullet 2", "Animation : disposer d'un comparatif par année"),
    ("List Bullet 2", "Animation : axes d'analyse du CA par canaux"),
    ("List Bullet 2", "Développement : suivre les indicateurs ADA"),
    ("List Bullet 2", "GC : carte géographique en temps réel"),
    ("Normal", "Conclusion inchangée."),
]


def _interview() -> tuple[bytes, DocumentView]:
    document = Document()
    for style, text in _INTERVIEW:
        document.add_paragraph(text, style=style)
    output = BytesIO()
    document.save(output)
    raw = output.getvalue()
    imported = import_word(uuid4(), "interview.docx", raw)
    now = datetime.now(UTC)
    summary = DocumentSummary(
        id=uuid4(),
        title="Entretien",
        format="docx",
        revision=1,
        created_at=now,
        updated_at=now,
        archived=False,
        has_original=True,
    )
    return raw, DocumentView(document=summary, text=imported.text, word_blocks=imported.word_blocks)


async def test_a_summary_of_a_bullet_selection_proposes_every_bullet_as_revisions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    raw, snapshot = _interview()
    blocks = snapshot.word_blocks
    scope = WritingScope(block_id=1, start=0, end_block_id=5, end=len(blocks[5].text))
    command = AssistCommand(
        command_id=uuid4(),
        expected_revision=1,
        operation="custom",
        instructions="résume",
        scope=scope,
    )
    content = snapshot.to_content()
    anchor = capture_scope(content, scope)
    call = WritingDispatch(
        uuid4(), snapshot.document.id, uuid4(), datetime.now(UTC), snapshot, anchor, command
    )
    assert needs_word_passage(call)
    word = read_word_passage(raw, content, anchor)
    read: list[list[dict[str, object]]] = []

    @asynccontextmanager
    async def lend_fake(llm: BaseChatModel) -> AsyncIterator[BaseChatModel]:
        yield llm

    async def respond[Reply: BaseModel](
        _llm: BaseChatModel,
        messages: list[BaseMessage],
        schema: type[Reply],
        _provider: str,
        **_kwargs: object,
    ) -> Reply:
        assert schema is WordPassageProposal
        read.append(json.loads(messages[-1].text)["passage"])
        return schema.model_validate(
            {
                "note": "Deux sous-points regroupés.",
                "citation_keys": [],
                "edits": [
                    {
                        "first": 1,
                        "last": 5,
                        "paragraphs": [
                            {"text": "Indicateurs à suivre :", "like": 1},
                            {"text": "Animation : comparatif annuel, CA par canaux", "like": 2},
                            {"text": "Développement : indicateurs ADA", "like": 4},
                            {"text": None, "like": 5},
                        ],
                    }
                ],
            }
        )

    monkeypatch.setattr(
        assist_model, "get_llm", lambda *_args, **_kwargs: FakeListChatModel(responses=[""])
    )
    monkeypatch.setattr(assist_model, "single_async_attempt", lend_fake)
    monkeypatch.setattr(assist_model, "get_structured_output", respond)
    tracker = TrackingContext("writing-flow-test", call.owner, "flow-test", None)
    model = WritingModel(
        LLM_DEFAULTS[WRITING_ASSIST_SLOT], PricingCacheData({}, 1.0, 0.0), 8_000, 1
    )

    proposal = await assist_model.generate_writing_proposal(
        call, model, "fr", (), TokenTrackingCallback(tracker, tracker.run_id), word
    )

    # The model read every selected paragraph, with its list level.
    assert [item["id"] for item in read[0]] == [1, 2, 3, 4, 5]
    assert [str(item["form"]).rsplit(" ", 1)[-1] for item in read[0]] == ["1", "2", "2", "2", "2"]
    assert proposal.replacement is None and proposal.revised_at is not None
    assert [(edit.first, edit.last) for edit in proposal.word_edits] == [(1, 5)]
    check_word_proposal(word, content, anchor, proposal, command_id=command.command_id)

    shown = proposal_review(
        raw,
        snapshot,
        anchor,
        proposal,
        identity=str(snapshot.document.id),
        proposal=uuid4(),
        upload_max_bytes=1_000_000,
    )
    assert shown.native is not None and shown.revision_ids
    assert shown.pending_word_revisions is False

    accepted = accepted_word_content(raw, snapshot, anchor, proposal, command_id=command.command_id)
    assert accepted.text.split("\n") == [
        "Détails de l'entretien",
        "Indicateurs à suivre :",
        "Animation : comparatif annuel, CA par canaux",
        "Développement : indicateurs ADA",
        "GC : carte géographique en temps réel",
        "Conclusion inchangée.",
    ]
    assert accepted.has_native_revisions is False
    assert accepted.word_review_delta is not None
