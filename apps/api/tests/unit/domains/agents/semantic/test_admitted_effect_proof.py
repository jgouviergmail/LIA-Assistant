"""The real invocation door advances only its owner's admitted-effect clock."""

import asyncio
from datetime import UTC, datetime

import pytest
from langgraph.errors import GraphInterrupt

from src.domains.agents.effects import invocation
from src.domains.agents.semantic.plan_proof_scope import (
    effective_source_cutoff,
    effective_source_revision,
    plan_proof_config,
    plan_proof_scope,
)

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "outcome", ["success", "failure", "error", "timeout", "cancel", "interrupt"]
)
async def test_an_admitted_draft_commit_bounds_every_completion_path(outcome: str) -> None:
    config = plan_proof_config({})
    observed: list[datetime] = []

    async def act() -> dict[str, bool]:
        assert effective_source_cutoff(config) is not None
        observed.append(datetime.now(UTC))
        await asyncio.sleep(0)
        if outcome == "error":
            raise RuntimeError("Controlled provider failure")
        if outcome == "timeout":
            raise TimeoutError
        if outcome == "cancel":
            raise asyncio.CancelledError
        if outcome == "interrupt":
            raise GraphInterrupt()
        return {"success": outcome == "success"}

    with plan_proof_scope(config):
        if outcome in {"error", "timeout", "cancel", "interrupt"}:
            with pytest.raises(
                (RuntimeError, TimeoutError, asyncio.CancelledError, GraphInterrupt)
            ):
                await invocation.invoke_authorized("draft:email", "confirm", act)
        else:
            assert await invocation.invoke_authorized("draft:email", "confirm", act) == {
                "success": outcome == "success"
            }
    cutoff = effective_source_cutoff(config)
    assert cutoff is not None and observed
    assert datetime.fromisoformat(cutoff) > observed[0]
    assert effective_source_revision(config) is not None

    async def read() -> None:
        return None

    # A cancelled or interrupted effect must close its active marker as well.
    with plan_proof_scope(config) as window:
        await invocation.invoke_authorized("get_proof_fixture_tool", "read", read)
    assert window.usable


@pytest.mark.parametrize("door", ["authorize_external_work", "admit_native_tool"])
async def test_a_prebody_refusal_does_not_invalidate_proof(
    monkeypatch: pytest.MonkeyPatch, door: str
) -> None:
    config = plan_proof_config({})
    calls: list[str] = []

    async def refuse(*args: object) -> None:
        raise PermissionError("Controlled admission refusal")

    async def act() -> str:
        calls.append("body")
        return "done"

    monkeypatch.setattr(invocation, door, refuse)
    with plan_proof_scope(config), pytest.raises(PermissionError):
        await invocation.invoke_authorized("draft:email", "confirm", act)
    assert calls == []
    assert effective_source_cutoff(config) is None


@pytest.mark.parametrize("policy", ["read", "draft"])
async def test_nonacting_invocation_preserves_existing_proof(policy: str) -> None:
    config = plan_proof_config({})

    async def act() -> str:
        return "prepared"

    with plan_proof_scope(config):
        assert (
            await invocation.invoke_authorized("get_proof_fixture_tool", policy, act) == "prepared"
        )
    assert effective_source_cutoff(config) is None


async def test_parallel_owners_and_completed_contexts_do_not_share_clocks() -> None:
    first, second = plan_proof_config({}), plan_proof_config({})
    started, release = asyncio.Event(), asyncio.Event()

    async def act() -> None:
        started.set()
        await release.wait()

    async def first_owner() -> None:
        with plan_proof_scope(first):
            await invocation.invoke_authorized("draft:email", "confirm", act)

    pending = asyncio.create_task(first_owner())
    await started.wait()
    try:
        assert effective_source_cutoff(first) is not None
        assert effective_source_cutoff(second) is None
    finally:
        release.set()
        await pending
    previous = effective_source_cutoff(first)

    async def outside() -> None:
        return None

    await invocation.invoke_authorized("draft:email", "confirm", outside)
    assert effective_source_cutoff(first) == previous
    assert effective_source_cutoff(second) is None
