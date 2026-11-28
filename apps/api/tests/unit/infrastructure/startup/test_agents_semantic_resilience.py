"""``init_semantic_services`` is a resilience boundary: it must never kill the boot.

The step's own docstring and handler say so — semantic tool selection is an
optimization, and its initialization failure degrades to full-catalogue
selection. But the except tuple listed only (RuntimeError, ValueError,
AttributeError): the selector's FIRST real failure mode — the embeddings
provider refusing the call (GoogleGenerativeAIError on a depleted quota,
HTTP 429) — extends plain Exception and sailed straight through, turning a
provider-side quota state into "Application startup failed. Exiting." on
every worker. Measured 2026-08-15 on the demonstrator: fresh tmpfs boot,
Gemini prepaid credits depleted, the API died in an import/respawn loop and
never served a single request.

Surviving is only half of it (ADR-163 amendment 2026-11-26): a worker that
survived ranked no tool for the rest of its life — three workers of four for six
hours on 2026-11-25. A failed boot attempt now hands the lifespan a background
recovery to own, which the shutdown stops.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.core.config import settings
from src.domains.agents.services import tool_selector
from src.infrastructure.startup.agents import init_semantic_services
from src.infrastructure.startup.shutdown import stop_semantic_selector_recovery

pytestmark = pytest.mark.unit


class _ProviderError(Exception):
    """Stands in for GoogleGenerativeAIError: Exception, not RuntimeError."""


def _failing_registry() -> MagicMock:
    registry = MagicMock()
    registry.initialize_semantic_tool_selector = AsyncMock(
        side_effect=_ProviderError("429 RESOURCE_EXHAUSTED: prepayment credits depleted")
    )
    return registry


async def test_provider_exception_does_not_kill_the_boot() -> None:
    registry = _failing_registry()

    # Must not raise: the boot continues with the selector degraded.
    recovery = await init_semantic_services(registry)

    registry.initialize_semantic_tool_selector.assert_awaited_once()
    assert isinstance(recovery, asyncio.Task), "a failed attempt hands back its recovery"
    await stop_semantic_selector_recovery(recovery)
    assert recovery.cancelled()


async def test_cancellation_still_propagates() -> None:
    """except Exception must not swallow a shutdown: CancelledError is a
    BaseException and has to keep unwinding the lifespan."""
    registry = MagicMock()
    registry.initialize_semantic_tool_selector = AsyncMock(side_effect=asyncio.CancelledError())

    with pytest.raises(asyncio.CancelledError):
        await init_semantic_services(registry)


async def test_a_ready_selector_starts_no_recovery() -> None:
    registry = MagicMock()
    registry.initialize_semantic_tool_selector = AsyncMock(return_value=None)

    assert await init_semantic_services(registry) is None


async def test_no_registry_starts_no_recovery() -> None:
    assert await init_semantic_services(None) is None


async def test_the_recovery_retries_through_the_registry_until_ready(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The boot's refusal, then the recovery's attempt that the registry serves."""
    registry = MagicMock()
    registry.initialize_semantic_tool_selector = AsyncMock(
        side_effect=[_ProviderError("429 RESOURCE_EXHAUSTED"), None]
    )

    async def ready_selector() -> SimpleNamespace:
        return SimpleNamespace(is_initialized=lambda: True)

    monkeypatch.setattr(tool_selector, "get_tool_selector", ready_selector)
    monkeypatch.setattr(settings, "semantic_tool_selector_retry_first_seconds", 0.001)
    monkeypatch.setattr(settings, "semantic_tool_selector_retry_max_seconds", 0.001)

    recovery = await init_semantic_services(registry)
    assert recovery is not None
    await asyncio.wait_for(recovery, timeout=5)

    assert registry.initialize_semantic_tool_selector.await_count == 2
    assert recovery.done() and not recovery.cancelled()


async def test_stopping_without_a_recovery_is_a_no_op() -> None:
    await stop_semantic_selector_recovery(None)
