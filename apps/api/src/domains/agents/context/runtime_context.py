"""Typed, run-scoped context for the agent graph (ADR-231).

Replaces the untyped ``config["configurable"]`` bag that carried the run context:
17 keys written at a single chokepoint and read across 43 files, four of them
private (``__deps``, ``__browser_context``, ``__user_message``,
``__side_channel_queue``) — an enforced but unpublished contract, the class
ADR-184 named. The same identity travelled under two keys and two types:
``user_id`` as a ``uuid.UUID`` from the chokepoint but a ``str`` from the parallel
executor, plus a ``langgraph_user_id`` duplicate justified by a LangMem
integration that is not installed.

Two measured properties of LangGraph shape this design:

- **The context is never checkpointed.** Verified with a sentinel value written
  nowhere in the state: it appears neither in the latest checkpoint nor anywhere
  in the history. So nothing that must survive an interrupt resume may live here
  — that belongs in ``MessagesState``.
- **The context is never copied.** Object identity is preserved through node,
  subgraph and tool, so live run dependencies (an ``asyncio.Queue``, the tool
  dependency container, an open transport) are safe as fields.

The dataclass is frozen: a run's context is read-only for the nodes that consume
it. Mutating a field's *contents* (appending to a queue) remains possible and is
the intended way to use the live dependencies.
"""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass, field, replace
from typing import Any

from langgraph.runtime import get_runtime
from langgraph.store.base import BaseStore

from src.core.application_origin import ApplicationOrigin
from src.core.constants import (
    DEFAULT_TIMEZONE,
    EXECUTION_ENGINES,
    EXECUTION_MODE_PIPELINE,
    RESPONSE_DISPLAY_MODE_DEFAULT,
)
from src.core.conversation_target import ConversationRef
from src.core.exchange_rhythm import ExchangeRhythm, effective_exchange_rhythm
from src.core.i18n import resolve_language
from src.core.tool_context_scope import ToolContextScope, tool_context_scope
from src.domains.agents.context.memory_judgement import TurnMemoryJudgement
from src.infrastructure.owner_identity import OwnerIdentity

# ``BaseStore`` and ``asyncio`` are imported at RUNTIME, not under TYPE_CHECKING:
# every tool's parameter is annotated ``ToolRuntime[LiaRuntimeContext, Any]``, and
# Pydantic resolves that annotation when it builds the tool's schema. Deferring
# either import breaks every such tool with
# "`<tool>` is not fully defined; you should define `BaseStore`". Neither module
# imports back into this package, so there is no cycle to avoid.

__all__ = [
    "LiaRuntimeContext",
    "TurnEngine",
    "assert_runtime_context",
    "derive_sub_agent_context",
    "executed_mode_of",
    "runtime_context_if_running",
    "runtime_owner_identity",
    "runtime_source_conversation_id",
    "runtime_tool_context_scope",
    "runtime_user_id_str",
    "runtime_voice_enabled",
    "tool_owner_identity",
    "tool_runtime_context",
    "tool_user_id_str",
]


class TurnEngine:
    """The engine that plans one turn, learned after the context is built.

    The context is frozen and built before the graph runs, when only the request
    is known; the router settles the engine once it has analysed the turn, and the
    context builder settles a resumed turn's from its state. A live holder, like
    the context's other live dependencies (LangGraph never copies the context), so
    every reader of the run — a derived sub-agent's context included — sees the
    same engine. Read it through :func:`executed_mode_of`.
    """

    __slots__ = ("_executed",)

    def __init__(self) -> None:
        """Start unsettled: no engine plans a turn before the router has run."""
        self._executed: str | None = None

    @property
    def executed(self) -> str | None:
        """The settled engine, or None while nothing settled it."""
        return self._executed

    def settle(self, engine: str) -> str:
        """Record the engine that plans the turn, unless one already does.

        A turn never changes engine: the first settlement wins, and a later one —
        a router meeting a resumed turn, a compacted replay deciding again — is
        answered with the engine in force, the one its tools already ran in.

        Args:
            engine: ``pipeline`` or ``react``.

        Returns:
            The engine in force.

        Raises:
            ValueError: When ``engine`` is not an engine (a request such as a
                choice to decide later is not).
        """
        if engine not in EXECUTION_ENGINES:
            raise ValueError(f"not an execution engine: {engine!r}")
        if self._executed is None:
            self._executed = engine
        return self._executed

    def __repr__(self) -> str:
        """Name the settled engine, the only state the holder has."""
        return f"TurnEngine(executed={self._executed!r})"


@dataclass(frozen=True, slots=True)
class LiaRuntimeContext:
    """Everything a run needs to know about who and what it is running for.

    Declared as the graph's ``context_schema`` and injected at four points: the
    ``graph.astream`` call, the ``ToolRuntime`` built by the parallel executor,
    the synthetic runtime built for skill location resolution, and the ReAct
    sub-agent's ``ainvoke`` (which receives the parent's context derived via
    :func:`derive_sub_agent_context`).

    Attributes:
        user_id: The acting user. Canonical and unique — there is no string
            twin, and no ``langgraph_user_id``.
        thread_id: LangGraph runtime thread. Equals ``runtime_id`` for a root run,
            and is replaced by a synthetic value for a sub-agent run.
        conversation_id: The conversation this run belongs to. Unlike
            ``thread_id`` it is stable across sub-agent derivation, so a
            side-effect can always attribute itself to the real conversation.
        store: Long-term memory store, injected at graph compile time.
        memory_enabled: User preference — long-term memory extraction.
        journals_enabled: User preference — personal journals.
        psyche_enabled: User preference — psyche engine.
        voice_enabled: User preference — spoken replies. The progressive chat
            TTS starts on it; the response node reads it to keep a conversational
            reply free of markup while a voice listens.
        display_mode: Render mode the user chose (cards / html / html_cards / markdown).
        requested_execution_mode: What the turn was ASKED to run in (ADR-070): the
            person's choice, or a routine's or a ticket's row. The router decides
            from it; everything else reads the engine (:func:`executed_mode_of`).
        turn_engine: The engine that plans the turn, settled by the router (a
            new turn) or the builder (a resumed one). Shared, never copied.
        exchange_rhythm: What the ReAct loop shapes its prompt for — the person's
            choice, else the instance default (ADR-311). The router publishes it
            into the turn's state; the loop reads the state, never this field.
        is_automated_source: True for runs the user did not type (scheduled
            actions, heartbeat); post-response extractions are skipped for those.
        deps: Tool dependency container. A live object, passed by reference.
        browser_context: Consented geolocation and client hints, when the client
            supplied them. Read by the location-aware tools.
        user_message: The original user message, kept for location-phrase
            detection that needs the raw wording rather than the planned params.
        turn_request: On a resumed run, the request the interrupted turn began with
            (``user_message`` is then the person's answer to a question); empty on a
            new turn. Read with ``user_message`` by the e-mail authorship door, so
            words the person dictated in their request stay theirs after the question.
        relayed_by_voice: True when the turn's message is a voice session's
            delegation (ADR-299, ADR-301): words a voice model wrote for the person,
            not the person's own as typed. What gives authority on the person's own
            words alone — a waiver of a card (ADR-418, C4) — never reads them.
        side_channel_queue: SSE side channel a tool can push progress onto. A
            live queue, passed by reference.
        timezone: The user's display timezone.
        language: The user's language, backend-canonical (``zh-CN``, not ``zh``).
        display_name: The user's name, used as a sender identity by
            content-generating tools such as email signatures.
        owner_identity: Who the person is (ADR-412), read for each run and carried
            here alone, never in the graph state: the turn's prompts state it, the
            tools that hand a model the person's records mark which side of each the
            person is on.
        application_origin: Live transport session reader, never a model parameter,
            checkpoint, metadata field or remembered approval. Sensitive commands bind
            its opaque identity and recheck authority at execution.
        compaction_forced: True only for the one replay of a turn the model's
            window refused (lot 15): its entry node compacts whatever the
            threshold says. A run-scoped instruction, never checkpointed, so it
            cannot outlive the replay.
        counted_memory_ids: The memories whose use the turn already counted. A
            turn may build its memory profile more than once (router-entry
            prefetch, ReAct setup, the response's completion); the count shown
            beside a memory moves once per turn. Shared, never copied.
        memory_judgement: What the turn keeps of its memory judge (plan 2026-12-22):
            the usage's switch as the turn first read it, the facts the judge
            kept for the message, whether it was already asked. The profile is
            built up to three times a turn and the judge asked once. Shared, never
            copied.
    """

    user_id: uuid.UUID
    thread_id: str
    conversation_id: str
    runtime_id: uuid.UUID | None = None
    conversation_revision: int | None = None

    store: BaseStore | None = None

    memory_enabled: bool = False
    extraction_revision: int | None = None
    journals_enabled: bool = False
    psyche_enabled: bool = False
    voice_enabled: bool = False
    is_automated_source: bool = False

    display_mode: str = RESPONSE_DISPLAY_MODE_DEFAULT
    requested_execution_mode: str = EXECUTION_MODE_PIPELINE
    turn_engine: TurnEngine = field(default_factory=TurnEngine, compare=False)
    exchange_rhythm: ExchangeRhythm = field(default_factory=lambda: effective_exchange_rhythm(None))
    timezone: str = DEFAULT_TIMEZONE
    language: str = field(default_factory=resolve_language)
    display_name: str | None = None
    owner_identity: OwnerIdentity = field(default_factory=OwnerIdentity.empty)

    deps: Any = None
    browser_context: Any = None
    user_message: str = ""
    turn_request: str = ""
    relayed_by_voice: bool = False
    side_channel_queue: asyncio.Queue | None = None
    application_origin: ApplicationOrigin | None = field(default=None, repr=False)
    compaction_forced: bool = False
    counted_memory_ids: set[uuid.UUID] = field(default_factory=set, compare=False, repr=False)
    memory_judgement: TurnMemoryJudgement = field(
        default_factory=TurnMemoryJudgement, compare=False, repr=False
    )

    @property
    def delivery_runtime_id(self) -> str | None:
        """Temporary cards belong to the root runtime, including in a child run."""
        return str(self.runtime_id) if self.runtime_id is not None else None

    def persons_words(self) -> tuple[str, ...]:
        """The person's messages in this turn, the empty and the repeated left out.

        A run that resumes the turn after a question carries the person's answer as its
        message: the request the turn began with is read too, so words said in it stay
        the person's (« send to Paul: “…” », then « which Paul? », then the send).

        Returns:
            ``user_message`` and ``turn_request``, in that order.
        """
        return tuple(dict.fromkeys(text for text in (self.user_message, self.turn_request) if text))

    @property
    def source_conversation_id(self) -> str | None:
        """Business provenance exists only for an explicitly bound conversation."""
        return self.conversation_id if self.runtime_id is not None else None

    @classmethod
    def for_conversation(cls, *, target: ConversationRef, **overrides: Any) -> LiaRuntimeContext:
        """Build the context of a normal conversation run.

        The target was resolved once at admission. The graph thread is its
        resettable runtime, while files and ledgers retain its business id.
        Deriving a synthetic sub-agent preserves both and the source revision.

        Args:
            target: The immutable owned conversation and runtime generation.
            **overrides: Any other field of the context.

        Returns:
            A ready-to-inject runtime context.
        """
        return cls(
            user_id=target.owner_id,
            conversation_id=str(target.id),
            thread_id=str(target.runtime_id),
            runtime_id=target.runtime_id,
            conversation_revision=target.revision,
            **overrides,
        )


def executed_mode_of(context: LiaRuntimeContext) -> str:
    """The engine that plans the turn: the ONE door to it (ADR-070).

    The settled engine when the router (or, for a resumed turn, the builder)
    settled one; otherwise the request, which for a turn asked to run in an engine
    IS that engine, and for a turn no engine plans (a conversation) says what was
    asked. Tools, registers and metric labels read this, never the request.

    Args:
        context: The run's context.

    Returns:
        ``pipeline`` or ``react`` once settled; the request before.
    """
    return context.turn_engine.executed or context.requested_execution_mode


def runtime_tool_context_scope(
    thread_id: object, context: LiaRuntimeContext | None
) -> ToolContextScope | None:
    """Project the graph's declared root ancestry into its isolated tool namespace."""
    return tool_context_scope(thread_id, context.runtime_id if context is not None else None)


def runtime_source_conversation_id(context: LiaRuntimeContext | None) -> str | None:
    """Return business provenance only for a context bound to a conversation."""
    return context.source_conversation_id if context is not None else None


def tool_runtime_context(runtime: object) -> LiaRuntimeContext | None:
    """The context a tool was injected with, or None.

    A tool must read its OWN ``runtime.context`` rather than the ambient
    ContextVar: the runtime is the explicit contract the tool layer hands it, it
    is what a test can construct, and it is what stays correct if a tool is ever
    driven from outside the run that built the context.
    :func:`runtime_context_if_running` is the counterpart for code that has no
    runtime parameter to read — nodes, services, the parallel executor.

    Args:
        runtime: The injected ``ToolRuntime`` (or None).

    Returns:
        The typed context, or None when the tool ran outside the agent layer.
    """
    context = getattr(runtime, "context", None) if runtime is not None else None
    return context if isinstance(context, LiaRuntimeContext) else None


def tool_user_id_str(runtime: object, default: str | None = None) -> str | None:
    """The acting user's id as a string, from the tool's own runtime.

    Args:
        runtime: The injected ``ToolRuntime``.
        default: What to return when the tool has no context.

    Returns:
        The stringified user id, or ``default``.
    """
    context = tool_runtime_context(runtime)
    return str(context.user_id) if context is not None else default


def tool_owner_identity(runtime: object) -> OwnerIdentity:
    """Who the person is, from the tool's own runtime (ADR-412).

    Read by the tools that hand a model the person's records, to say which side of each
    the person is on.

    Args:
        runtime: The injected ``ToolRuntime``.

    Returns:
        The turn's identity, or the empty one when the tool ran outside the agent layer.
    """
    context = tool_runtime_context(runtime)
    return context.owner_identity if context is not None else OwnerIdentity.empty()


def runtime_language(default: str | None = None) -> str:
    """The run's language, backend-canonical.

    Args:
        default: What to answer outside a run. ``None`` means the declared
            language (ADR-323) — the same source the context itself uses, so
            the two can never disagree.

    Returns:
        The language code.
    """
    context = runtime_context_if_running()
    if context is not None:
        return context.language
    return resolve_language(default)


def runtime_owner_identity() -> OwnerIdentity:
    """Who the person is, for the run in progress (ADR-412).

    Read once per run when its context is built (``with_owner_identity``), for every
    node and service of the turn, and never kept in the graph state: a checkpoint is
    written in clear, while the phone number is encrypted at rest in ``users``.

    Returns:
        The run's identity; the empty one outside any run.
    """
    context = runtime_context_if_running()
    return context.owner_identity if context is not None else OwnerIdentity.empty()


def runtime_timezone(default: str = DEFAULT_TIMEZONE) -> str:
    """The run's display timezone.

    Args:
        default: What to answer outside a run. Call sites differ deliberately —
            ``DEFAULT_TIMEZONE`` ("UTC") is the storage default, while
            ``DEFAULT_USER_DISPLAY_TIMEZONE`` is what a human-facing rendering
            falls back to — so the default stays explicit rather than assumed.

    Returns:
        An IANA timezone name.
    """
    context = runtime_context_if_running()
    return context.timezone if context is not None else default


def runtime_psyche_enabled(default: bool = False) -> bool:
    """Whether the psyche engine is enabled for this run."""
    context = runtime_context_if_running()
    return context.psyche_enabled if context is not None else default


def runtime_voice_enabled(default: bool = False) -> bool:
    """Whether the account's spoken replies are on for this run.

    The same preference the voice coordinator starts the progressive chat TTS
    on; the response node reads it beside the display mode so a conversational
    reply never reaches a listening voice as markup.

    Args:
        default: What to answer outside a run.

    Returns:
        The preference.
    """
    context = runtime_context_if_running()
    return context.voice_enabled if context is not None else default


def runtime_browser_context() -> Any:
    """The consented geolocation and client hints, or None outside a run."""
    context = runtime_context_if_running()
    return context.browser_context if context is not None else None


def runtime_display_mode(default: str = RESPONSE_DISPLAY_MODE_DEFAULT) -> str:
    """The render mode the user chose (cards / html / html_cards / markdown).

    Args:
        default: What to answer outside a run.

    Returns:
        The display mode.
    """
    context = runtime_context_if_running()
    return context.display_mode if context is not None else default


def runtime_deps() -> Any:
    """The tool dependency container carried by the run, or None outside one."""
    context = runtime_context_if_running()
    return context.deps if context is not None else None


def runtime_user_id_str(default: str | None = "") -> str | None:
    """The run's user id, as the string most call sites still speak.

    The canonical identity is a ``uuid.UUID`` on the context; Store namespaces,
    log fields and tool payloads are string-keyed, so the projection happens here
    once instead of at every call site — which is how the codebase ended up with
    a ``user_id`` and a ``langgraph_user_id`` spelling of the same value.

    Args:
        default: What to return outside a graph run (a direct call from a unit
            test or a script). Each call site keeps the default its previous bag
            lookup used, so migrating changes no behaviour.

    Returns:
        The stringified user id, or ``default`` outside a run.
    """
    context = runtime_context_if_running()
    return str(context.user_id) if context is not None else default


def derive_sub_agent_context(parent: LiaRuntimeContext, *, thread_id: str) -> LiaRuntimeContext:
    """Derive a sub-agent's context from its parent, changing only the thread.

    Replaces a hand-written projection that carried 6 of the parent's 17 values
    and dropped 11 — the consented geolocation, the raw user message, the sender
    identity, the automated-source flag. Latent when it was written, because the
    default sub-agent whitelist reads none of them, but that whitelist is
    ``.env``-configurable: adding one location-aware tool would have degraded
    geolocation in silence, and the *next* field added to the context would have
    been lost the same way.

    Deriving makes "inherit" the default, so a new field is carried without
    touching this function. ``conversation_id`` is a field of its own precisely
    so that a synthetic thread does not detach a sub-run from the conversation it
    belongs to.

    Args:
        parent: The context of the run spawning the sub-agent.
        thread_id: The sub-run's isolated LangGraph thread.

    Returns:
        The parent's context with ``thread_id`` replaced. Live dependencies keep
        their identity — LangGraph does not copy the context.
    """
    return replace(parent, thread_id=thread_id)


def runtime_context_if_running() -> LiaRuntimeContext | None:
    """Read the run context, tolerating callers that run outside a graph.

    Distinguishes the two situations a naive read conflates:

    - **No graph run at all** — a direct call from a unit test, a script, or a
      service reached outside the agent layer. Returns ``None``; that is not the
      defect this migration guards against.
    - **A run whose context is missing or malformed** — exactly the measured trap:
      with ``context_schema`` declared but no ``context=`` supplied, a run
      (a HITL resume in particular) succeeds silently and every node reads
      ``None``. Raises.

    Returns:
        The context of the run in progress, or ``None`` outside any run.

    Raises:
        RuntimeError: Inside a run that carries no valid context.
    """
    try:
        runtime = get_runtime(LiaRuntimeContext)
    except RuntimeError:
        # No RunnableConfig at all: a plain call from a test or a script.
        return None
    if runtime is None:
        # A RunnableConfig exists but carries no LangGraph runtime. This happens
        # whenever a tool is invoked through ``.ainvoke()`` outside the graph —
        # LangChain installs a child config, LangGraph never filled it — and
        # ``get_runtime`` reads that slot with ``.get()``, so it returns None
        # instead of raising. Treating it as "no run" is what the caller means.
        return None
    return assert_runtime_context(runtime.context)


def assert_runtime_context(value: object) -> LiaRuntimeContext:
    """Return the value as a runtime context, or fail loudly.

    Guards the trap this whole migration exists to remove: with ``context_schema``
    declared but no context supplied, a run — including a resume after a HITL
    interrupt — succeeds **silently** and every node reads ``None``. Measured, not
    assumed. Doctrine ADR-085: refuse to proceed rather than degrade.

    The pre-migration shape (a raw ``dict``) is rejected for the same reason: it
    would read as "present" while carrying none of the guarantees.

    Args:
        value: Whatever ``runtime.context`` yielded.

    Returns:
        The value, narrowed to ``LiaRuntimeContext``.

    Raises:
        RuntimeError: When the runtime context is absent or of the wrong shape.
    """
    if isinstance(value, LiaRuntimeContext):
        return value

    raise RuntimeError(
        "runtime context missing or malformed: expected a LiaRuntimeContext, got "
        f"{type(value).__name__}. Every graph run must pass context=... to "
        "graph.astream — including a resume after a HITL interrupt, where a "
        "missing context otherwise degrades silently (ADR-231)."
    )


def runtime_extraction_revision() -> int | None:
    """The consent revision captured when the source turn started."""
    context = runtime_context_if_running()
    return context.extraction_revision if context is not None else None
