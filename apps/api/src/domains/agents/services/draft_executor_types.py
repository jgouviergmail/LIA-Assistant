"""Draft-executor registry primitives (leaf module).

Holds the executor registry and its ``register_executor`` accessor, and
nothing else. It exists to break the cycle between the execution engine
(``draft_executor``) and the module that populates the registry by importing
the whole tool surface (``draft_executor_registry``): both depend on this leaf,
neither depends on the other at import time.
"""

from __future__ import annotations

from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from enum import Enum
from typing import Any, Final
from uuid import UUID

import structlog

logger = structlog.get_logger(__name__)

# Executor signature: (draft_content, user_id, deps) -> result dict
ExecutorFn = Callable[[dict[str, Any], UUID, Any], Coroutine[Any, Any, dict[str, Any]]]

# Registry of executor functions per draft type, populated lazily on first use.
EXECUTOR_REGISTRY: dict[str, ExecutorFn] = {}
SOURCE_POLICY_ATTRIBUTE: Final = "_lia_draft_source_policy"


class DraftSourceKind(str, Enum):
    """The authority a draft's executor must preserve, declared at registration."""

    RECORD = "record"
    DESTINATION = "destination"
    INTERNAL = "internal"
    TRANSPORT = "transport"
    TOOL_REPLAY = "tool_replay"
    RETIRED = "retired"
    DEFERRED = "deferred"


@dataclass(frozen=True, slots=True)
class DraftSourcePolicy:
    """The executor's source contract; declaration never substitutes for enforcement."""

    kind: DraftSourceKind
    reason: str


#: Executors whose effect is recorded by the TOOL they replay, not by
#: themselves (ADR-263). Gating them too would claim a second row for one
#: effect — and both claims would share the scope key, so the inner call would
#: be mistaken for a replay and never run. A closed list, asserted by a test:
#: an exemption is declared, never inherited from a flag someone passed.
EXECUTORS_GATED_BY_THEIR_TOOL: frozenset[str] = frozenset({"tool_call"})


def register_executor(
    draft_type: str, executor_fn: ExecutorFn, *, source_policy: DraftSourcePolicy | None = None
) -> None:
    """Register an executor function for a draft type.

    Args:
        draft_type: Draft type string (email, event, contact, ...).
        executor_fn: Async function(draft_content, user_id, deps) -> result dict.
        source_policy: Source authority; production boot refuses missing declarations.
    """
    # ADR-263: a confirmed draft is where the effect actually happens, so the
    # gate is installed here for the same reason it is installed on a tool at
    # registration — one door, not a call every caller must remember.
    from src.domains.agents.effects.runtime import gated_executor

    if draft_type in EXECUTORS_GATED_BY_THEIR_TOOL:
        EXECUTOR_REGISTRY[draft_type] = executor_fn
    else:
        EXECUTOR_REGISTRY[draft_type] = gated_executor(draft_type, executor_fn)
        if draft_type == "application_action":
            from src.domains.agents.application.draft_execution import (
                authorized_application_executor,
            )

            EXECUTOR_REGISTRY[draft_type] = authorized_application_executor(
                EXECUTOR_REGISTRY[draft_type]
            )
    setattr(EXECUTOR_REGISTRY[draft_type], SOURCE_POLICY_ATTRIBUTE, source_policy)
    logger.debug(
        "draft_executor_registered",
        draft_type=draft_type,
        executor_fn=executor_fn.__name__,
    )
