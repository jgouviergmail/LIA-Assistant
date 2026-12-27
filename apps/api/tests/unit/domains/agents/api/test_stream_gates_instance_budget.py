"""The pre-stream gate distinguishes a personal limit from an instance pause.

Both block, but they mean opposite things to the visitor: "you reached your
quota, contact your administrator" is wrong and actively misleading when the
whole deployment paused until tomorrow — there is nothing the visitor or the
administrator can do about it today.

What must hold:
- the gate carries a DEDICATED error code for the instance ceiling, so the
  frontend can localize the right sentence in all 6 languages;
- the backend never ships the user-visible sentence itself (the reason field
  stays technical, for logs and the admin API);
- the personal-limit path is untouched;
- a ceiling reached DURING the turn is said in the same words: an HTTP 429 of LIA's
  own read « the provider is busy, try again » until 2026-12-22, and carried no code.
"""

from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest

from src.core.constants import (
    INSTANCE_BUDGET_EXHAUSTED_ERROR_CODE,
    INSTANCE_DAILY_BUDGET_LIMIT_NAME,
    USAGE_LIMIT_EXCEEDED_ERROR_CODE,
)
from src.core.exceptions_domains import UsageLimitExceededError
from src.core.field_names import FIELD_ERROR_TYPE
from src.domains.agents.api import background_runner
from src.domains.agents.api.error_messages import SSEErrorMessages
from src.domains.agents.api.stream_gates import failed_turn_chunk, usage_limit_error_chunk
from src.domains.usage_limits.schemas import UsageLimitStatus
from src.domains.usage_limits.service import UsageLimitCheckResult
from src.infrastructure.llm.usage_guard import enforce_usage_limit

pytestmark = pytest.mark.unit

_SRC = Path(__file__).resolve().parents[5] / "src"
_INSTANCE_PAUSED = UsageLimitCheckResult(
    allowed=False,
    status=UsageLimitStatus.BLOCKED_INSTANCE_BUDGET,
    blocked_reason="Instance daily budget exhausted",
    exceeded_limit=INSTANCE_DAILY_BUDGET_LIMIT_NAME,
)
_OVER_ITS_OWN_LIMIT = UsageLimitCheckResult(
    allowed=False,
    status=UsageLimitStatus.BLOCKED_LIMIT,
    blocked_reason="Usage limit exceeded: cycle_tokens",
    exceeded_limit="cycle_tokens",
)
_every_ceiling = pytest.mark.parametrize(
    "blocked", [_INSTANCE_PAUSED, _OVER_ITS_OWN_LIMIT], ids=["instance", "account"]
)


def _patch_check(result: UsageLimitCheckResult) -> object:
    return patch(
        "src.domains.usage_limits.service.UsageLimitService.check_user_allowed",
        AsyncMock(return_value=result),
    )


async def test_an_exhausted_instance_uses_its_own_error_code() -> None:
    with _patch_check(_INSTANCE_PAUSED):
        chunk = await usage_limit_error_chunk(uuid4())
    assert chunk is not None
    assert chunk.metadata["error_code"] == INSTANCE_BUDGET_EXHAUSTED_ERROR_CODE
    assert chunk.metadata["limit"] == INSTANCE_DAILY_BUDGET_LIMIT_NAME


async def test_a_personal_limit_keeps_the_historical_error_code() -> None:
    with _patch_check(_OVER_ITS_OWN_LIMIT):
        chunk = await usage_limit_error_chunk(uuid4())
    assert chunk is not None
    assert chunk.metadata["error_code"] == USAGE_LIMIT_EXCEEDED_ERROR_CODE


async def test_the_gate_no_longer_short_circuits_on_the_per_user_flag() -> None:
    with _patch_check(_INSTANCE_PAUSED):
        chunk = await usage_limit_error_chunk(uuid4())
    # The old early-return on `usage_limits_enabled` would have skipped the
    # check entirely and let an exhausted instance keep spending.
    assert chunk is not None
    assert chunk.metadata["error_code"] == INSTANCE_BUDGET_EXHAUSTED_ERROR_CODE


async def _refused_during_the_turn(blocked: UsageLimitCheckResult) -> UsageLimitExceededError:
    """The error the door of every model call raises on this verdict."""
    with _patch_check(blocked), pytest.raises(UsageLimitExceededError) as refused:
        await enforce_usage_limit(uuid4(), layer="structured_output")
    return refused.value


@_every_ceiling
async def test_a_ceiling_reached_during_the_turn_is_said_as_the_gate_says_it(
    blocked: UsageLimitCheckResult,
) -> None:
    with _patch_check(blocked):
        before_the_turn = await usage_limit_error_chunk(uuid4())

    during_the_turn = failed_turn_chunk(await _refused_during_the_turn(blocked), "fr")

    assert during_the_turn == before_the_turn


def test_any_other_failure_is_said_in_the_persons_language() -> None:
    failure = RuntimeError("a provider's own words")

    said = failed_turn_chunk(failure, "de")

    assert said.type == "error"
    assert said.content == SSEErrorMessages.stream_error(failure, language="de")
    assert said.metadata == {FIELD_ERROR_TYPE: "stream_error"}


@_every_ceiling
async def test_a_run_that_ends_or_never_starts_on_a_ceiling_names_it(
    blocked: UsageLimitCheckResult, monkeypatch: pytest.MonkeyPatch
) -> None:
    refused = await _refused_during_the_turn(blocked)
    published = AsyncMock()
    monkeypatch.setattr(background_runner, "with_invocation_identity", lambda chunk, _run: chunk)

    ended = background_runner._terminal_chunks(background_runner._Progress(), "error", refused)
    await background_runner._report_startup_failure(
        SimpleNamespace(publish=published),  # type: ignore[arg-type]
        SimpleNamespace(),  # type: ignore[arg-type]
        refused,
    )

    named = failed_turn_chunk(refused, "fr")
    assert ended[0] == named
    assert published.await_args_list[0].args == (named,)


def test_one_function_writes_what_a_failed_turn_says() -> None:
    """A second one would say « busy, try again » of a ceiling, as three of them did."""
    writers = {
        path.relative_to(_SRC).as_posix()
        for path in (_SRC / "domains/agents/api").rglob("*.py")
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "stream_error"
    }

    assert writers == {"domains/agents/api/stream_gates.py"}


async def test_an_allowed_user_gets_no_chunk() -> None:
    allowed = UsageLimitCheckResult(
        allowed=True, status=UsageLimitStatus.OK, blocked_reason=None, exceeded_limit=None
    )
    with _patch_check(allowed):
        assert await usage_limit_error_chunk(uuid4()) is None
