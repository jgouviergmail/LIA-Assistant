"""Fresh admission failure survives the deterministic confirmed-draft card boundary."""

from typing import Literal
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from src.core.constants import SUPPORTED_LANGUAGES
from src.core.i18n_draft_refusals import get_draft_refusal_message
from src.core.tool_outcome import explicit_success
from src.domains.agents.draft_source import SourceTargetChangedError
from src.domains.agents.effects import runtime
from src.domains.agents.effects.capability_admission import refusal_safe
from src.domains.agents.services.draft_result_adaptation import raised_failure, refusal_message
from src.domains.feature_switches.errors import CapabilityAdmissionError
from src.domains.feature_switches.registry import PlatformCapability

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("language", SUPPORTED_LANGUAGES)
@pytest.mark.parametrize(
    "reason,code",
    [("CAPABILITY_DISABLED", "CAPABILITY_DISABLED"), ("SERVICE_UNAVAILABLE", "DEPENDENCY_ERROR")],
)
def test_each_confirmed_card_keeps_the_known_reason_without_exception_text(
    language: str, reason: Literal["CAPABILITY_DISABLED", "SERVICE_UNAVAILABLE"], code: str
) -> None:
    """The user sees the translated refusal rather than generic execution-failed text."""
    error = CapabilityAdmissionError(reason, PlatformCapability.TELEPHONY)
    error.__cause__ = RuntimeError("private transport detail")
    result = raised_failure(error)
    assert not explicit_success(result)
    assert result["error_code"] == code
    shown = refusal_message(result, language)
    assert shown == get_draft_refusal_message(code, language)
    assert shown and code not in shown
    assert "private" not in str(result) + shown


@pytest.mark.parametrize("language", SUPPORTED_LANGUAGES)
async def test_confirmed_tool_call_card_keeps_capability_reason(language: str) -> None:
    """A tool_call draft receives the registered tool's failure envelope, not an exception."""

    async def refused() -> dict[str, object]:
        raise CapabilityAdmissionError("CAPABILITY_DISABLED", PlatformCapability.SKILLS)

    result = await refusal_safe("read_skill_resource", refused)()
    assert not explicit_success(result)
    assert refusal_message(result, language) == get_draft_refusal_message(
        "CAPABILITY_DISABLED", language
    )


@pytest.mark.parametrize(
    "reason,code",
    [("CAPABILITY_DISABLED", "CAPABILITY_DISABLED"), ("SERVICE_UNAVAILABLE", "DEPENDENCY_ERROR")],
)
async def test_claimed_refusal_keeps_its_known_disposition_for_replay(
    monkeypatch: pytest.MonkeyPatch,
    reason: Literal["CAPABILITY_DISABLED", "SERVICE_UNAVAILABLE"],
    code: str,
) -> None:
    """A refused claimed act must not become an unknown outcome in its durable record."""
    close = AsyncMock()
    monkeypatch.setattr(runtime._LEDGER, "close", close)
    ticket = runtime.ClaimTicket(effect_id=uuid4(), claim_token=uuid4())
    denied = CapabilityAdmissionError(reason, PlatformCapability.SKILLS)

    async def rejected() -> object:
        raise denied

    with pytest.raises(CapabilityAdmissionError) as caught:
        await runtime._perform_and_close(ticket, rejected, policy="draft")
    assert caught.value is denied
    close.assert_awaited_once()
    assert close.await_args is not None
    outcome = close.await_args.kwargs["outcome"]
    assert outcome.succeeded is False
    assert outcome.payload == {"success": False, "error_code": code}


async def test_a_claimed_source_refusal_keeps_its_known_disposition_for_replay(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A preview that no longer proves its source refused before any provider call."""
    close = AsyncMock()
    monkeypatch.setattr(runtime._LEDGER, "close", close)
    ticket = runtime.ClaimTicket(effect_id=uuid4(), claim_token=uuid4())
    changed = SourceTargetChangedError("The source changed. Read this item again.")

    async def refused() -> object:
        raise changed

    with pytest.raises(SourceTargetChangedError) as caught:
        await runtime._perform_and_close(ticket, refused, policy="confirm")
    assert caught.value is changed
    assert close.await_args is not None
    outcome = close.await_args.kwargs["outcome"]
    assert outcome.succeeded is False
    assert outcome.payload == {"success": False, "error_code": "STALE_STATE"}
