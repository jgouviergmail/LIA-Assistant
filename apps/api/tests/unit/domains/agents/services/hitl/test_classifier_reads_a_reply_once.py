"""The reply to a confirmation is read by one generation, and an unread one stays safe.

Until 2026-12-22 any failure of the structured door sent the same question again, bare: a call
that may still be running and billed (ADR-221), an answer its provider had cut or declined
(ADR-275), a call a spending ceiling or a revoked execution had just refused (ADR-272,
ADR-378). And what broke the second time had the type the provider's SDK gives it, which no
caller caught: the person's reply ended the turn instead of the safe decision written for it.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from langchain_core.language_models import BaseChatModel
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

from src.core.conversation_execution import ExecutionRevoked
from src.core.exceptions_domains import UsageLimitExceededError
from src.core.field_names import (
    FIELD_ACTION_REQUESTS,
    FIELD_DRAFT_ID,
    FIELD_INTERRUPT_DATA,
    FIELD_TYPE,
)
from src.domains.agents.services.hitl_classifier import HitlResponseClassifier
from src.domains.agents.services.orchestration.approval_decision import parse_approval_decision
from src.infrastructure.llm import structured_output
from src.infrastructure.llm.providers.adapter import ProviderType
from tests.helpers.provider_wire import Wire, provider_answering

pytestmark = pytest.mark.unit

_MODULE = "src.domains.agents.services.hitl_classifier"
_REPLY = "well, send it but later"
_ACTIONS = [{"tool_name": "send_email_tool", "tool_args": {}}]

_WHOLE = '{"decision": "APPROVE", "confidence": 0.9, "reasoning": "it is legitimate"}'
_HALF = '{"decision": "APPROVE", "confidence": 0.9, "reasoning": "it is le'
_NO_VERDICT = '{"decision": "PERHAPS", "confidence": 0.9, "reasoning": "it is legitimate"}'

#: One client per way the door asks: a compiled form, a declared one, a JSON asked in words.
_CLIENTS: tuple[tuple[ProviderType, str], ...] = (
    ("openai", "gpt-4.1-mini"),
    ("anthropic", "claude-haiku-4-5"),
    ("perplexity", "sonar"),
)
#: No answer to read, whatever the client: what asking again would buy is known, or unknown.
_NOT_ASKED_AGAIN = {
    "cut": Wire(_HALF, "cut"),
    "declined": Wire(_WHOLE, "declined"),
    "silent": Wire("", "silent"),
}


@pytest.fixture(autouse=True)
def ceiling() -> Iterator[AsyncMock]:
    """The ceilings the door asks before it spends: open, unless a test closes them."""
    with patch.object(structured_output, "enforce_usage_limit", AsyncMock()) as asked:
        yield asked


@contextmanager
def _slot(llm: BaseChatModel, provider: str) -> Iterator[None]:
    """The classifier's slot served by this client, the optional decision model left out."""
    configuration = SimpleNamespace(provider=provider, model="m", temperature=0.0)
    with (
        patch(f"{_MODULE}.get_llm", return_value=llm),
        patch(f"{_MODULE}.get_llm_config_for_agent", return_value=configuration),
        patch(
            "src.domains.agents.services.hitl.jev_rejection.try_reject_all",
            AsyncMock(return_value=(None, None)),
        ),
    ):
        yield


@pytest.mark.parametrize("ending", _NOT_ASKED_AGAIN)
@pytest.mark.parametrize(("provider", "model"), _CLIENTS)
async def test_what_asking_again_cannot_heal_is_asked_once(
    provider: ProviderType, model: str, ending: str
) -> None:
    async with provider_answering(provider, model, _NOT_ASKED_AGAIN[ending]) as exchange:
        with _slot(exchange.llm, provider), pytest.raises(ValueError):
            await HitlResponseClassifier().classify(_REPLY, _ACTIONS, "Europe/Paris")

    assert len(exchange.requests) == 1


@pytest.mark.parametrize(
    "refusal", [UsageLimitExceededError(), ExecutionRevoked()], ids=["ceiling", "revoked"]
)
async def test_a_refused_call_is_not_sent_by_another_door(
    ceiling: AsyncMock, refusal: Exception
) -> None:
    ceiling.side_effect = refusal
    async with provider_answering("perplexity", "sonar", Wire(_WHOLE, "finished")) as exchange:
        with _slot(exchange.llm, "perplexity"), pytest.raises(type(refusal)):
            await HitlResponseClassifier().classify(_REPLY, _ACTIONS, "Europe/Paris")

    assert exchange.requests == []


async def test_an_answer_that_is_no_verdict_is_asked_for_once_more() -> None:
    """The one second chance left: the model finished, and what it wrote names no decision."""
    answers = iter([AIMessage(_NO_VERDICT), AIMessage(_WHOLE)])
    with _slot(GenericFakeChatModel(messages=answers), "perplexity"):
        result = await HitlResponseClassifier().classify(_REPLY, _ACTIONS, "Europe/Paris")

    assert result.decision == "APPROVE"


async def test_and_never_a_third_time() -> None:
    async with provider_answering("perplexity", "sonar", Wire(_NO_VERDICT, "finished")) as exchange:
        with _slot(exchange.llm, "perplexity"), pytest.raises(ValueError):
            await HitlResponseClassifier().classify(_REPLY, _ACTIONS, "Europe/Paris")

    assert len(exchange.requests) == 2


#: What each confirmation does with a reply nobody could read: nothing is ever carried out.
_SAFE_DECISIONS: dict[str, dict[str, Any]] = {
    "draft_critique": {
        "action": "edit",
        "draft_id": "d1",
        "modification_instructions": _REPLY,
    },
    "for_each_confirmation": {"decision": "EDIT", "exclude_criteria": _REPLY},
    "tool_confirmation": {"action": "cancel", "reason": "classification_failed"},
    "clarification": {"clarification": _REPLY},
    "plan_approval": {
        "decision": "REJECT",
        "rejection_reason": "classification failed (UnreadReplyError)",
    },
}


@pytest.mark.parametrize("ending", _NOT_ASKED_AGAIN)
@pytest.mark.parametrize("confirmation", _SAFE_DECISIONS)
async def test_an_unread_reply_ends_in_the_safe_decision(confirmation: str, ending: str) -> None:
    """On the client LIA builds: what its provider raises, not a built-in error standing for it."""
    action = {FIELD_TYPE: confirmation, FIELD_DRAFT_ID: "d1"}
    pending = {FIELD_INTERRUPT_DATA: {FIELD_ACTION_REQUESTS: [action]}}
    store = MagicMock(get_interrupt=AsyncMock(return_value=pending))
    async with provider_answering("openai", "gpt-4.1-mini", _NOT_ASKED_AGAIN[ending]) as exchange:
        with (
            _slot(exchange.llm, "openai"),
            patch("src.infrastructure.cache.redis.get_redis_cache", AsyncMock()),
            patch("src.domains.agents.utils.HITLStore", return_value=store),
        ):
            decision = await parse_approval_decision(
                _REPLY, uuid4(), "run", user_timezone="Europe/Paris"
            )

    assert decision == _SAFE_DECISIONS[confirmation]
