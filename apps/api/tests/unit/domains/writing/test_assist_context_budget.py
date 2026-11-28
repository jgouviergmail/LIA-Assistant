"""A long passage is constrained before a document model can read it."""

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from typing import get_args
from uuid import uuid4

import pytest
from docx import Document
from docx.oxml.ns import qn
from langchain_core.language_models import BaseChatModel
from langchain_core.language_models.fake_chat_models import FakeListChatModel
from langchain_core.messages import AIMessage, BaseMessage
from pydantic import BaseModel

from src.core.config import settings
from src.core.config.writing import WritingSettings
from src.core.constants import (
    WRITING_ASSIST_ENVELOPE_MARGIN_TOKENS,
    WRITING_ASSIST_EXCERPT_CHARS_PER_TOKEN,
    WRITING_ASSIST_FRAMING_TOKENS,
    WRITING_ASSIST_INPUT_TOKENS,
    WRITING_ASSIST_OUTPUT_TOKENS,
    WRITING_ASSIST_PASSAGE_MARGIN_TOKENS,
    WRITING_ASSIST_SHORTENED_PASSAGE_SHARE,
    WRITING_ASSIST_SLOT,
    WRITING_MAX_REVIEW_NOTE_CHARS,
    WRITING_WORD_MAX_BLOCKS,
)
from src.core.exceptions import BaseAPIException
from src.core.token_budget import count_external_tokens
from src.domains.chat.service import TrackingContext
from src.domains.llm_config.cache import LLMConfigOverrideCache
from src.domains.llm_config.constants import LLM_DEFAULTS
from src.domains.writing import assist_model
from src.domains.writing.assist_jobs import WritingDispatch
from src.domains.writing.assist_model import (
    Evidence,
    WritingModel,
    messages_for_writing,
    needs_word_passage,
)
from src.domains.writing.assist_schemas import AssistCommand, WritingOperation
from src.domains.writing.proposal_word import read_word_passage
from src.domains.writing.review_schemas import WritingScope, WritingSource
from src.domains.writing.review_scope import capture_scope
from src.domains.writing.schemas import DocumentSummary, DocumentView, WordBlock
from src.domains.writing.word_files import import_word
from src.infrastructure.cache.pricing_cache import CachedModelPrice, PricingCacheData
from src.infrastructure.llm.anthropic_schema import uses_native_json_schema
from src.infrastructure.llm.structured_output_results import settle_native_result
from src.infrastructure.observability.callbacks import TokenTrackingCallback
from src.infrastructure.startup.errors import StartupCompletenessError

pytestmark = pytest.mark.unit


def _call(
    operation: WritingOperation, text: str, word_blocks: tuple[WordBlock, ...] = ()
) -> WritingDispatch:
    now = datetime.now(UTC)
    document = DocumentSummary(
        id=uuid4(),
        title="Draft",
        format="docx" if word_blocks else "md",
        revision=1,
        created_at=now,
        updated_at=now,
        archived=False,
        has_original=False,
    )
    current = DocumentView(document=document, text=text, word_blocks=word_blocks)
    command = AssistCommand(command_id=uuid4(), expected_revision=1, operation=operation)
    anchor = capture_scope(current.to_content(), command.scope)
    return WritingDispatch(uuid4(), document.id, uuid4(), now, current, anchor, command)


@pytest.mark.parametrize(
    ("language", "sample"), [("en", "A premise. "), ("fr", "Une idée. "), ("zh-CN", "一个例子。🌱")]
)
def test_long_read_reports_partial_but_a_whole_rewrite_is_refused(
    language: str, sample: str
) -> None:
    model = WritingModel(LLM_DEFAULTS[WRITING_ASSIST_SLOT], PricingCacheData({}, 1.0, 0.0), 3200, 1)
    messages, partial, _sources = messages_for_writing(
        _call("verify", sample * 3200), model, language, ()
    )
    assert all(isinstance(message.content, str) for message in messages)
    first, second = [message.text for message in messages]
    assert count_external_tokens(first) + count_external_tokens(second) <= model.input_limit
    payload = json.loads(second)
    assert partial is payload["partial"] is True
    assert payload["interface_language"] == language
    assert 0 < len(payload["passage"]) < len(sample) * 3200
    with pytest.raises(BaseAPIException) as refused:
        messages_for_writing(_call("rewrite", sample * 3200), model, language, ())
    detail: object = refused.value.detail
    assert isinstance(detail, dict) and detail.get("error_code") == "writing_selection_too_long"


def _word_document(*texts: str, locked: tuple[int, ...] = ()) -> bytes:
    """A Word package; a bookmark inside a paragraph makes the parser read it as locked."""
    document = Document()
    for index, text in enumerate(texts):
        paragraph = document.add_paragraph(text)
        if index in locked:
            run = paragraph.runs[0]._r
            run.addprevious(
                run.makeelement(qn("w:bookmarkStart"), {qn("w:id"): "1", qn("w:name"): "Ref"})
            )
            run.addnext(run.makeelement(qn("w:bookmarkEnd"), {qn("w:id"): "1"}))
    output = BytesIO()
    document.save(output)
    return output.getvalue()


def test_word_edits_read_the_passage_as_paragraphs_with_their_editability() -> None:
    raw = _word_document("First paragraph", "Protected field", locked=(1,))
    blocks = import_word(uuid4(), "Draft.docx", raw).word_blocks
    text = "\n".join(block.text for block in blocks)
    model = WritingModel(LLM_DEFAULTS[WRITING_ASSIST_SLOT], PricingCacheData({}, 1.0, 0.0), 3200, 1)
    call = _call("proofread", text, blocks)
    assert needs_word_passage(call)
    word = read_word_passage(raw, call.snapshot.to_content(), call.anchor)

    messages, partial, _sources = messages_for_writing(call, model, "en", (), word)

    payload = json.loads(messages[1].text)
    assert partial is False
    assert payload["context"] == ""
    assert "scope" not in payload
    assert payload["paragraph_room"] == WRITING_WORD_MAX_BLOCKS - 2
    assert payload["passage"] == [
        {"id": 0, "text": "First paragraph", "editable": True},
        {"id": 1, "text": "Protected field", "editable": False},
    ]
    review = _call("verify", text, blocks)
    assert not needs_word_passage(review)
    notes, partial, _sources = messages_for_writing(review, model, "en", ())
    assert partial is False
    assert json.loads(notes[1].text)["passage"] == text
    assert json.loads(notes[1].text)["scope"] == {"block_id": None, "start": 0, "end": len(text)}


def test_writing_budget_resolves_defaults_env_and_admin_before_reserving(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env_path = tmp_path / ".env"
    for name in ("INPUT", "OUTPUT", "FRAMING"):
        monkeypatch.delenv(f"WRITING_ASSIST_{name}_TOKENS", raising=False)
    env_path.write_text(
        "WRITING_ASSIST_INPUT_TOKENS=40000\n"
        "WRITING_ASSIST_OUTPUT_TOKENS=5000\n"
        "WRITING_ASSIST_FRAMING_TOKENS=1500\n",
        encoding="utf-8",
    )
    model_name = LLM_DEFAULTS[WRITING_ASSIST_SLOT].model
    pricing = PricingCacheData({model_name: CachedModelPrice(1.0, 1.0, 1.0)}, 1.0, 0.0)
    monkeypatch.setattr(assist_model, "capture_pricing_snapshot", lambda: pricing)
    monkeypatch.setattr(LLMConfigOverrideCache, "_overrides", {})
    monkeypatch.setattr(
        assist_model, "settings", settings.model_copy(update=WritingSettings().model_dump())
    )
    fallback = assist_model.model_for_writing()
    assert fallback.input_limit == WRITING_ASSIST_INPUT_TOKENS
    assert fallback.config.max_tokens == WRITING_ASSIST_OUTPUT_TOKENS
    assert fallback.config.writing_framing_tokens == WRITING_ASSIST_FRAMING_TOKENS

    monkeypatch.setattr(
        assist_model,
        "settings",
        settings.model_copy(update=WritingSettings(_env_file=env_path).model_dump()),
    )
    inherited = assist_model.model_for_writing()
    assert (inherited.input_limit, inherited.config.max_tokens) == (40_000, 5_000)
    assert inherited.config.writing_framing_tokens == 1_500

    monkeypatch.setattr(
        LLMConfigOverrideCache,
        "_overrides",
        {
            WRITING_ASSIST_SLOT: {
                "writing_input_tokens": 60_000,
                "max_tokens": 6_000,
                "writing_framing_tokens": 2_000,
                "context_window": 65_000,
            }
        },
    )
    overridden = assist_model.model_for_writing()
    assert (overridden.input_limit, overridden.config.max_tokens) == (57_000, 6_000)
    assert overridden.config.writing_framing_tokens == 2_000
    assert overridden.reserved_micros == pytest.approx(65_000, abs=1)


def test_summary_reads_entire_document_or_refuses_the_scope() -> None:
    source = ('Paragraph with "quotes", accents and 中文.\n' * 1200) + "Last finding.🌱"
    defaults = LLM_DEFAULTS[WRITING_ASSIST_SLOT]
    pricing = PricingCacheData({}, 1.0, 0.0)
    call = _call("summarize", source)
    messages, partial, _sources = messages_for_writing(
        call, WritingModel(defaults, pricing, 40_000, 1), "en", ()
    )
    assert json.loads(messages[1].text)["passage"] == source
    assert not partial
    with pytest.raises(BaseAPIException) as refused:
        messages_for_writing(call, WritingModel(defaults, pricing, 8_000, 1), "en", ())
    assert refused.value.status_code == 413
    detail: object = refused.value.detail
    assert isinstance(detail, dict) and detail.get("error_code") == "writing_summary_too_long"


async def test_a_complete_long_word_summary_becomes_a_note_without_editing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    blocks = (WordBlock(id=0, text="Source with a conclusion.", editable=True),)
    call = _call("summarize", blocks[0].text, blocks)
    config = LLM_DEFAULTS[WRITING_ASSIST_SLOT].model_copy(
        update={"provider": "anthropic", "model": "claude-sonnet-5-5"}
    )
    model = WritingModel(config, PricingCacheData({}, 1.0, 0.0), 8_000, 1)
    sentence = "A finding from the document.\n"
    note = sentence * (WRITING_MAX_REVIEW_NOTE_CHARS // len(sentence) + 10) + "Conclusion."
    tracker = TrackingContext("writing-summary-test", call.owner, "summary-test", None)
    callback = TokenTrackingCallback(tracker, tracker.run_id)
    observed: list[str] = []
    response_fields: set[str] = set()

    @asynccontextmanager
    async def lend_fake(llm: BaseChatModel) -> AsyncIterator[BaseChatModel]:
        yield llm

    async def respond[Reply: BaseModel](
        _llm: BaseChatModel,
        messages: list[BaseMessage],
        schema: type[Reply],
        provider: str,
        **kwargs: object,
    ) -> Reply:
        assert kwargs["user_id"] == call.owner
        observed.append(json.loads(messages[-1].text)["passage"])
        response_fields.update(schema.model_fields)
        assert uses_native_json_schema(config.model, schema)
        answer: dict[str, object] = {"note": note, "citation_keys": []}
        if "replacement" in schema.model_fields:
            answer["replacement"] = None
        return settle_native_result(
            {
                "raw": AIMessage(
                    content=json.dumps(answer), response_metadata={"stop_reason": "end_turn"}
                )
            },
            schema,
            provider,
            json_output=True,
        )

    monkeypatch.setattr(
        assist_model, "get_llm", lambda *_args, **_kwargs: FakeListChatModel(responses=[""])
    )
    monkeypatch.setattr(assist_model, "single_async_attempt", lend_fake)
    monkeypatch.setattr(assist_model, "get_structured_output", respond)

    proposal = await assist_model.generate_writing_proposal(call, model, "fr", (), callback)
    assert observed == [blocks[0].text]
    assert response_fields == {"note", "citation_keys"}
    assert proposal.note == note
    assert proposal.replacement is None and not proposal.word_edits


def test_complete_summary_keeps_supplementary_evidence_limits_separate() -> None:
    source = "Introduction. Findings. A qualification in the final conclusion."
    model = WritingModel(
        LLM_DEFAULTS[WRITING_ASSIST_SLOT], PricingCacheData({}, 1.0, 0.0), 8_000, 1
    )
    evidence = (Evidence(WritingSource(key="source1", title="Reference"), "Evidence. " * 10_000),)
    messages, partial, admitted = messages_for_writing(
        _call("summarize", source), model, "fr", evidence
    )
    payload = json.loads(messages[1].text)
    assert partial and admitted
    assert payload["response_mode"] == "summary"
    assert payload["passage"] == source
    assert payload["passage_partial"] is payload["context_partial"] is False
    assert payload["evidence_partial"] is True
    assert sum(count_external_tokens(message.text) for message in messages) <= model.input_limit


@pytest.mark.parametrize("selected", [False, True])
def test_model_receives_authoritative_unicode_scope_for_insertions_and_selections(
    selected: bool,
) -> None:
    source = "🌱 Introduction. Same words. Conclusion. Same words."
    start = source.rindex("Same words.")
    end = len(source) if selected else start
    call = _call("rewrite" if selected else "complete", source)
    # Browser offsets count the astral character twice; the resolved anchor does not.
    scope = WritingScope(start=start + 1, end=end + 1)
    call = replace(
        call,
        command=call.command.model_copy(update={"scope": scope}),
        anchor=capture_scope(call.snapshot.to_content(), scope),
    )
    model = WritingModel(
        LLM_DEFAULTS[WRITING_ASSIST_SLOT], PricingCacheData({}, 1.0, 0.0), 8_000, 1
    )
    messages, partial, _ = messages_for_writing(call, model, "fr", ())
    payload = json.loads(messages[1].text)
    assert payload["scope"] == {"block_id": None, "start": start, "end": end}
    assert payload["passage"] == source[start:end]
    assert payload["context"] == source
    assert not partial


def _long_report() -> str:
    """A document far longer than any context budget below, every sentence unique."""
    return "".join(f"Fact {index} stays in the report. " for index in range(4000))


def _at(call: WritingDispatch, scope: WritingScope) -> WritingDispatch:
    return replace(
        call,
        command=call.command.model_copy(update={"scope": scope}),
        anchor=capture_scope(call.snapshot.to_content(), scope),
    )


def _payload(call: WritingDispatch, input_limit: int) -> dict[str, object]:
    model = WritingModel(
        LLM_DEFAULTS[WRITING_ASSIST_SLOT], PricingCacheData({}, 1.0, 0.0), input_limit, 1
    )
    messages, partial, _sources = messages_for_writing(call, model, "en", ())
    assert sum(count_external_tokens(message.text) for message in messages) <= model.input_limit
    payload: dict[str, object] = json.loads(messages[1].text)
    assert partial is payload["partial"]
    return payload


def test_context_holds_the_words_before_a_cursor_at_the_end_of_a_long_document() -> None:
    source = _long_report()
    cursor = WritingScope(start=len(source), end=len(source))
    payload = _payload(_at(_call("complete", source), cursor), 3200)
    context = payload["context"]
    assert isinstance(context, str) and context
    assert payload["passage"] == "" and payload["context_partial"] is True
    # The budget is spent on the words the insertion continues, not on the first page.
    assert source.endswith(context)


@pytest.mark.parametrize("selected", [0, 400])
def test_context_is_centred_on_an_anchor_in_the_middle_of_a_long_document(selected: int) -> None:
    source = _long_report()
    start = source.index("Fact 2000 ")
    end = start + selected
    call = _at(
        _call("rewrite" if selected else "complete", source), WritingScope(start=start, end=end)
    )
    payload = _payload(call, 3200)
    context = payload["context"]
    assert isinstance(context, str) and source.count(context) == 1
    assert payload["passage"] == source[start:end] and payload["context_partial"] is True
    left = source.index(context)
    before, after = start - left, left + len(context) - end
    assert before > 0 and after > 0
    assert abs(before - after) <= 1


def test_context_surrounds_a_cursor_inside_a_late_word_paragraph() -> None:
    blocks = tuple(
        WordBlock(id=index, text=f"Paragraph {index} of the contract.", editable=True)
        for index in range(1500)
    )
    text = "\n".join(block.text for block in blocks)
    scope = WritingScope(block_id=1200, start=9, end=9)
    payload = _payload(_at(_call("complete", text, blocks), scope), 3200)
    context = payload["context"]
    assert isinstance(context, str) and context in text
    assert payload["scope"] == {"block_id": 1200, "start": 9, "end": 9}
    # The offsets are the paragraph's; the window is found in the whole document.
    assert "Paragraph 1199 of the contract.\nParagraph 1200 of the contract." in context
    assert "Paragraph 1200 of the contract.\nParagraph 1201 of the contract." in context


def test_a_selection_longer_than_the_window_keeps_the_words_before_it() -> None:
    source = _long_report()
    start = source.index("Fact 2000 ")
    end = start + 20_000
    payload = _payload(_at(_call("rewrite", source), WritingScope(start=start, end=end)), 12_000)
    context = payload["context"]
    assert isinstance(context, str) and source.count(context) == 1
    assert payload["passage"] == source[start:end]
    left = source.index(context)
    right = left + len(context)
    # The passage already carries the selection: the window opens on what leads to it.
    assert left < start < right < end
    assert abs((start - left) - (right - start)) <= 1


def _legacy_head(value: str, limit: int) -> str:
    """The head excerpt as it was cut before the window existed, kept as the oracle."""
    if limit <= 0:
        return ""
    part = value[: limit * WRITING_ASSIST_EXCERPT_CHARS_PER_TOKEN]
    while part and count_external_tokens(part) > limit:
        part = part[: len(part) // 2]
    return part


@pytest.mark.parametrize("sample", ["A premise. ", "Une idée. ", "一个例子。🌱", "x"])
@pytest.mark.parametrize("limit", [-1, 0, 1, 7, 400, 5000])
def test_the_head_excerpt_is_cut_exactly_as_before(sample: str, limit: int) -> None:
    for repeats in (0, 1, 3, 2000):
        value = sample * repeats
        assert assist_model._limited_excerpt(value, limit) == _legacy_head(value, limit)


@pytest.mark.parametrize("opening", ["Fact 0 ", "Fact 3 "])
@pytest.mark.parametrize("selected", [0, 400])
def test_an_anchor_on_the_first_page_keeps_the_head_excerpt_it_had(
    opening: str, selected: int
) -> None:
    source = _long_report()
    start = source.index(opening)
    scope = WritingScope(start=start, end=start + selected)
    call = _at(_call("rewrite" if selected else "complete", source), scope)
    model = WritingModel(LLM_DEFAULTS[WRITING_ASSIST_SLOT], PricingCacheData({}, 1.0, 0.0), 3200, 1)
    messages, _partial, _sources = messages_for_writing(call, model, "en", ())
    framing = count_external_tokens(messages[0].text + call.command.instructions)
    remaining = (
        model.input_limit
        - framing
        - count_external_tokens(call.anchor.before)
        - WRITING_ASSIST_ENVELOPE_MARGIN_TOKENS
    )
    assert remaining > 0
    assert json.loads(messages[1].text)["context"] == _legacy_head(source, remaining // 2)


def test_a_reading_longer_than_its_budget_keeps_the_share_it_always_kept() -> None:
    source = _long_report()
    call = _call("verify", source)
    model = WritingModel(LLM_DEFAULTS[WRITING_ASSIST_SLOT], PricingCacheData({}, 1.0, 0.0), 3200, 1)
    messages, partial, _sources = messages_for_writing(call, model, "en", ())
    payload = json.loads(messages[1].text)
    framing = count_external_tokens(messages[0].text + call.command.instructions)
    numerator, denominator = WRITING_ASSIST_SHORTENED_PASSAGE_SHARE
    budget = model.input_limit - framing - WRITING_ASSIST_PASSAGE_MARGIN_TOKENS
    assert partial and payload["passage_partial"] is True
    assert payload["passage"] == _legacy_head(source, budget * numerator // denominator)
    # A whole-document reading has no words around it: its context stays the head it was.
    remaining = (
        model.input_limit
        - framing
        - count_external_tokens(payload["passage"])
        - WRITING_ASSIST_ENVELOPE_MARGIN_TOKENS
    )
    assert remaining > 0
    assert payload["context"] == _legacy_head(source, remaining // 2)


def test_the_window_is_a_slice_of_the_text_centred_on_the_anchor() -> None:
    for size in (0, 1, 10, 41):
        for span in range(size + 1):
            for start in range(size + 1):
                for end in range(start, size + 1):
                    left, right = assist_model._window(size, start, end, span)
                    assert 0 <= left <= right <= size and right - left == span
                    if end - start > span:
                        # Too long to hold: the window opens on where the selection begins.
                        assert left <= start <= right
                        continue
                    assert left <= start and end <= right
                    if left > 0 and right < size:
                        assert abs((start - left) - (right - end)) <= 1


@pytest.mark.parametrize("operation", ["verify", "outline"])
async def test_a_review_of_a_locked_word_paragraph_never_carries_a_replacement(
    operation: WritingOperation, monkeypatch: pytest.MonkeyPatch
) -> None:
    blocks = (
        WordBlock(id=0, text="Editable intro", editable=True),
        WordBlock(id=1, text="Locked field text", editable=False),
    )
    call = _call(operation, "\n".join(block.text for block in blocks), blocks)
    scope = WritingScope(block_id=1)
    call = replace(
        call,
        command=call.command.model_copy(update={"scope": scope}),
        anchor=capture_scope(call.snapshot.to_content(), scope),
    )
    model = WritingModel(
        LLM_DEFAULTS[WRITING_ASSIST_SLOT], PricingCacheData({}, 1.0, 0.0), 8_000, 1
    )
    tracker = TrackingContext("writing-locked-test", call.owner, "locked-test", None)
    requests: list[dict[str, object]] = []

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
        requests.append(json.loads(messages[-1].text))
        # A model that answers with words to write although it was asked for a review.
        return schema.model_validate(
            {"note": "A finding.", "citation_keys": [], "replacement": "LIA's words"}
        )

    monkeypatch.setattr(
        assist_model, "get_llm", lambda *_args, **_kwargs: FakeListChatModel(responses=[""])
    )
    monkeypatch.setattr(assist_model, "single_async_attempt", lend_fake)
    monkeypatch.setattr(assist_model, "get_structured_output", respond)

    proposal = await assist_model.generate_writing_proposal(
        call, model, "en", (), TokenTrackingCallback(tracker, tracker.run_id)
    )

    assert [request["response_mode"] for request in requests] == ["review"]
    assert requests[0]["passage"] == "Locked field text"
    assert requests[0]["scope"] == {"block_id": 1, "start": 0, "end": len("Locked field text")}
    assert proposal.note == "A finding."
    assert proposal.replacement is None and not proposal.word_edits


@pytest.mark.parametrize("defect", ["missing", "unknown", "duplicate", "empty"])
def test_operation_guidance_refuses_incomplete_or_ambiguous_editorial_rules(
    defect: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    rows = [f"{operation}|Editorial guidance." for operation in get_args(WritingOperation)]
    if defect == "missing":
        rows.pop()
    elif defect == "unknown":
        rows.append("unsupported|Editorial guidance.")
    elif defect == "duplicate":
        rows.append(rows[0])
    else:
        rows[0] = "custom|"
    monkeypatch.setattr(assist_model, "load_prompt", lambda _name: "\n".join(rows))
    with pytest.raises(StartupCompletenessError):
        assist_model._load_operation_guidance()
