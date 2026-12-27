"""Native LLM entry uses the dedicated slot and refuses before paid work when a prompt cannot fit."""

import re
from unittest.mock import AsyncMock
from uuid import UUID

import pytest
from langchain_core.language_models.fake_chat_models import FakeListChatModel
from langchain_core.messages import AIMessage

from src.core.constants import (
    DISCUSSION_CONTEXT_PROPOSALS_MAX,
    DISCUSSION_QUOTE_MAX_CHARS,
    DISCUSSION_TOPIC_MAX_CHARS,
)
from src.domains.llm_config.constants import LLM_DEFAULTS
from src.domains.proactive_discussions.llm_contracts import (
    ContextInterpretation,
    DecisionEnvelope,
    PromptBudgetExceeded,
)
from src.domains.proactive_discussions.rule_controls import RuleCompilation
from src.infrastructure.llm.answer_text import NoFinishedAnswer
from src.infrastructure.owner_identity import OwnerIdentity, owner_identity_block
from src.infrastructure.proactive import discussion_llm
from src.infrastructure.proactive.discussion_llm import DiscussionLLM, prepare_call
from tests.helpers.model_answers import NO_ANSWER, in_blocks
from tests.helpers.owner_identity import FICTIONAL_OWNER

pytestmark = pytest.mark.unit


class Permit:
    def __init__(self):
        self.calls = []
        self.receipts = []

    async def admit(self, phase, config, tokens):
        self.calls.append((phase, config, tokens))

    def record(self, records, *, uncertain):
        self.receipts.append((records, uncertain))


async def test_oversized_complete_rules_never_create_or_call_a_model(monkeypatch):
    created = []
    monkeypatch.setattr(
        "src.infrastructure.proactive.discussion_llm.get_llm",
        lambda *args, **kwargs: created.append(args),
    )
    # The configured slot's window is the only room a prompt has.
    monkeypatch.setattr(
        "src.infrastructure.proactive.discussion_llm.get_effective_context_window_for_slot",
        lambda slot: 8000,
    )
    permit = Permit()
    model = DiscussionLLM(
        UUID(int=1),
        UUID(int=2),
        permit,
        authorize=AsyncMock(),
        source="proactive",
        identity=OwnerIdentity.empty(),
    )
    with pytest.raises(PromptBudgetExceeded):
        await model.decide("Binding rule " * 10000)
    assert created == [] and permit.calls == []


@pytest.mark.parametrize("phase", ["context", "decision", "message"])
def test_a_call_keeps_its_configured_slot_budget_and_timeout(monkeypatch, phase):
    slot = f"discussion_{phase}"
    cfg = LLM_DEFAULTS[slot].model_copy(
        update={"provider": "openai", "max_tokens": 100_000, "timeout_seconds": 95}
    )
    monkeypatch.setattr(
        "src.infrastructure.proactive.discussion_llm.get_llm_config_for_agent", lambda *args: cfg
    )
    monkeypatch.setattr(
        "src.infrastructure.proactive.discussion_llm.get_effective_context_window_for_slot",
        lambda slot: 1_000_000,
    )
    # Far past the former fixed envelopes, the prompt fits the configured slot.
    call = prepare_call(phase, "Fictional fact. " * 4000, None)
    assert call.slot == slot and call.input_tokens > 8000
    assert call.config.max_tokens == 100_000 and call.config.timeout_seconds == 95
    assert '"max_retries": 0' in call.config.provider_config


@pytest.mark.parametrize(
    ("phase", "prompt_name", "schema", "bound"),
    [
        ("context", None, ContextInterpretation, DISCUSSION_CONTEXT_PROPOSALS_MAX),
        ("decision", None, DecisionEnvelope, DISCUSSION_TOPIC_MAX_CHARS),
        ("context", "discussion_rules_prompt", RuleCompilation, DISCUSSION_QUOTE_MAX_CHARS),
        ("message", None, None, None),
    ],
)
def test_each_call_reads_the_bounds_its_answer_is_held_to_and_no_template(
    monkeypatch, phase, prompt_name, schema, bound
):
    # 25 Nov 2026: these bounds lived in the schemas alone, which not every model reads.
    monkeypatch.setattr(
        "src.infrastructure.proactive.discussion_llm.get_effective_context_window_for_slot",
        lambda slot: 1_000_000,
    )
    call = prepare_call(phase, "Fictional fact.", schema, prompt_name=prompt_name)
    system = str(call.messages[0].content)
    assert not re.search(r"\{\w+\}", system)
    if bound is not None:
        assert f"at most {bound}" in system


@pytest.mark.parametrize("source", ["proactive", "user"])
async def test_native_structured_decision_uses_dedicated_slot_and_bills_even_skip(
    monkeypatch, source
):
    cfg = LLM_DEFAULTS["discussion_decision"].model_copy(update={"provider": "perplexity"})
    monkeypatch.setattr(
        "src.infrastructure.proactive.discussion_llm.get_llm_config_for_agent", lambda *args: cfg
    )
    monkeypatch.setattr(
        "src.infrastructure.proactive.discussion_llm.get_effective_context_window_for_slot",
        lambda slot: cfg.max_tokens + 32000,  # room for the prompt beside the slot's own output
    )
    captured = []

    def factory(slot, config_override):
        captured.append((slot, config_override))
        return FakeListChatModel(
            responses=['{"decision":{"action":"skip","reason":"No natural opening"}}']
        )

    monkeypatch.setattr("src.infrastructure.proactive.discussion_llm.get_llm", factory)
    billed = AsyncMock(return_value=None)
    monkeypatch.setattr("src.infrastructure.proactive.discussion_llm.bill_captured_usage", billed)
    permit = Permit()
    authorize = AsyncMock()
    result = await DiscussionLLM(
        UUID(int=1),
        UUID(int=2),
        permit,
        authorize=authorize,
        source=source,
        identity=FICTIONAL_OWNER,
    ).decide("Only a fictional unchanged fact.")
    assert result.action == "skip" and captured[0][0] == "discussion_decision"
    assert '"max_retries": 0' in captured[0][1].provider_config
    assert len(permit.calls) == 1 and len(permit.receipts) == 1
    assert billed.await_count == 1 and authorize.await_count >= 2
    # The register's authorship is the call site's declaration, never a default.
    assert billed.await_args.kwargs["source"] == source


class TestTheOpeningIsAFinishedAnswer:
    """The first words of a discussion nobody asked for: whole, or not said."""

    @staticmethod
    async def _opening(monkeypatch: pytest.MonkeyPatch, reply: AIMessage) -> tuple[str, AsyncMock]:
        billed = AsyncMock(return_value=None)
        for name, value in {
            "get_effective_context_window_for_slot": lambda _slot: 1_000_000,
            "get_llm": lambda *_args, **_kwargs: object(),
            "invoke_with_instrumentation": AsyncMock(return_value=reply),
            "bill_captured_usage": billed,
        }.items():
            monkeypatch.setattr(discussion_llm, name, value)
        model = DiscussionLLM(
            UUID(int=1),
            UUID(int=2),
            Permit(),
            authorize=AsyncMock(),
            source="proactive",
            identity=FICTIONAL_OWNER,
        )
        try:
            return await model.message("Only a fictional fact."), billed
        finally:
            assert billed.await_count == 1

    async def test_it_is_the_words_of_the_answer(self, monkeypatch: pytest.MonkeyPatch) -> None:
        words, billed = await self._opening(monkeypatch, in_blocks("How did it go?"))

        assert words == "How did it go?"
        assert billed.await_args.kwargs["failed"] is False

    @pytest.mark.parametrize("reply", NO_ANSWER)
    async def test_an_unfinished_one_is_refused_and_billed(
        self, monkeypatch: pytest.MonkeyPatch, reply: AIMessage
    ) -> None:
        with pytest.raises(NoFinishedAnswer):
            await self._opening(monkeypatch, reply)

    async def test_words_that_come_with_a_tool_call_are_not_an_opening(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        reply = AIMessage("Let me look.", tool_calls=[{"name": "f", "args": {}, "id": "c1"}])

        with pytest.raises(ValueError, match="not a complete assistant message"):
            await self._opening(monkeypatch, reply)


@pytest.mark.parametrize(
    ("phase", "prompt_name", "schema"),
    [
        ("context", None, ContextInterpretation),
        ("decision", None, DecisionEnvelope),
        ("context", "discussion_rules_prompt", RuleCompilation),
        ("message", None, None),
    ],
)
def test_every_phase_reads_who_the_person_is_and_counts_it(
    monkeypatch: pytest.MonkeyPatch,
    phase: str,
    prompt_name: str | None,
    schema: type | None,
) -> None:
    """The 2026-12-08 incident: the owner's own mail read as a friend's (ADR-412)."""
    monkeypatch.setattr(
        "src.infrastructure.proactive.discussion_llm.get_effective_context_window_for_slot",
        lambda slot: 1_000_000,
    )
    told = prepare_call(
        phase, "Fictional fact.", schema, prompt_name=prompt_name, identity=FICTIONAL_OWNER
    )
    silent = prepare_call(phase, "Fictional fact.", schema, prompt_name=prompt_name)

    system = str(told.messages[0].content)
    assert system.endswith(owner_identity_block(FICTIONAL_OWNER))
    # The payload stays the facts alone; the envelope counts what the person is told.
    assert told.messages[1].content == silent.messages[1].content == "Fictional fact."
    assert told.input_tokens > silent.input_tokens
    assert (
        prepare_call(
            phase,
            "Fictional fact.",
            schema,
            prompt_name=prompt_name,
            identity=OwnerIdentity.empty(),
        )
        .messages[0]
        .content
        == silent.messages[0].content
    )
