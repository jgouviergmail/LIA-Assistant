"""Installing the gate on a tool, and running an effect through it (ADR-263).

``gated`` wraps a tool's coroutine at REGISTRATION. Everything else in this
module exists to keep policy lookup cheap and make execution honest (a
mutation is claimed before it happens and closed from what came back).

The ledger sits behind ``_LEDGER`` — one small object with three methods — so
the wrapper has no database knowledge of its own and a unit test can prove the
ORDER of operations without a PostgreSQL.
"""

from __future__ import annotations

import asyncio
import functools
import inspect
import time
import uuid
from collections.abc import Awaitable, Callable, Coroutine
from contextlib import suppress
from dataclasses import dataclass
from typing import Any, Final

import structlog

from src.core.constants import EXECUTION_MODE_REACT
from src.core.field_names import FIELD_INJECTED_RUNTIME
from src.domains.agents.api.run_origin import (
    current_origin_carries_drafts,
    record_refusal,
)
from src.domains.agents.effects.capability_admission import refusal_safe
from src.domains.agents.effects.decision_recorder import CANCELLATION_GRACE_ATTEMPTS
from src.domains.agents.effects.digest import args_digest
from src.domains.agents.effects.draft_approval import valid_draft_approval
from src.domains.agents.effects.gate import (
    ERROR_CONFIRMATION_IMPOSSIBLE,
    ERROR_CONFIRMATION_MISSING,
    LEDGERED_POLICIES,
    STRICT_LEDGER_POLICIES,
    GateAction,
    GateDecision,
    decide_effect,
    unattended_refusal_message,
)
from src.domains.agents.effects.integrity import IntegrityKind, record_integrity_event
from src.domains.agents.effects.invocation import invoke_authorized
from src.domains.agents.effects.known_failures import LEDGER_KNOWN_FAILURES, raised_failure
from src.domains.agents.effects.labels import build_effect_label
from src.domains.agents.effects.outcome import ToolOutcome, read_outcome, succeeded_only
from src.domains.agents.effects.preapproval import preapproved_scope
from src.domains.agents.effects.schemas import ClaimRequest, EffectSourceName
from src.domains.agents.effects.scope import EffectScope, current_scope, has_execution_identity
from src.domains.agents.effects.source import resolve_source
from src.domains.agents.effects.treatments import record_treatment
from src.domains.agents.effects.unattended_stand_in import stood_in_or_refused
from src.domains.agents.semantic.plan_proof_scope import withdraw_replayed_effect_proof
from src.infrastructure.async_utils import write_through_cancellation
from src.infrastructure.observability.metrics_effects import (
    effect_already_performed_total,
    effect_claims_total,
    effect_ledger_failures_total,
    effect_outcomes_total,
    effect_refusals_total,
    effect_unrecorded_total,
)
from src.infrastructure.observability.series_at_zero import export_at_zero

#: The draft-executor contract, kept intact by the gate: a wrapper that changed
#: the signature would break the 19 executors and the registry's typing.
ExecutorFnT = Callable[[dict[str, Any], uuid.UUID, Any], Coroutine[Any, Any, dict[str, Any]]]

logger = structlog.get_logger(__name__)

#: Why an effect ran with no ledger row: a claim was attempted and failed, or no
#: run context named anybody to claim for.
_UNRECORDED_NO_CLAIM: Final[str] = "no_claim"
_UNRECORDED_NO_CONTEXT: Final[str] = "no_context"
#: The acts that may run unrecorded: a ledgered policy that is not strict, and a
#: confirmed draft (the person's explicit instruction outweighs our bookkeeping).
_UNRECORDED_POLICIES: Final[frozenset[str]] = (LEDGERED_POLICIES - STRICT_LEDGER_POLICIES) | {
    "draft"
}
# EffectLedgerUnavailable adds this sum to the ledger failures one: a side with no
# series is an empty vector, and so is the sum (ADR-119).
export_at_zero(
    effect_unrecorded_total,
    policy=sorted(_UNRECORDED_POLICIES),
    reason=(_UNRECORDED_NO_CLAIM, _UNRECORDED_NO_CONTEXT),
)

#: Marker the boot-time completeness assert looks for. A tool whose coroutine
#: does not carry it was registered through a path that forgot the gate.
EFFECT_GATED_ATTR: Final[str] = "__effect_gated__"

#: The name the installed gate acts under. A renamed COPY of a gated tool
#: (``registration.py`` makes one per MCP server) would otherwise keep the
#: original's identity and be recorded — and policed — as another tool.
EFFECT_GATED_NAME_ATTR: Final[str] = "__effect_gated_name__"
_DURABLE_DRAFT_CLAIM_ATTR: Final[str] = "_requires_durable_draft_claim"

_policy_cache: dict[str, str | None] = {}


def reset_policy_cache() -> None:
    """Forget the memoised policies (tests, and a catalogue reload)."""
    _policy_cache.clear()


def resolve_policy(tool_name: str) -> str | None:
    """The tool's declared policy.

    A tool the global registry declares — a native, an administrator's standard
    MCP tool — keeps its policy once the catalogue is loaded, and the registry
    takes a lock on every read while a read-only tool can be called dozens of
    times in one ReAct turn: its policy is read once and memoised.

    Any other name is read from the manifest the turn OFFERED — a personal MCP
    tool, or an iterative server's individual admitted through its task — and is
    NEVER memoised: a personal server's setting changes between turns, and an
    8-hex name prefix is not an account boundary (spec D2, 2026-10-29: the gate
    read nothing for a personal tool its manifest declared ``confirm``).

    A miss is NOT cached: tools register before the catalogue is loaded, so an
    early call must not freeze "unknown" for the life of the process.

    Args:
        tool_name: The registered tool name.

    Returns:
        The declared policy, or None for a tool with no manifest — 22 of them
        exist (the browser sub-tools the browser loop drives, and the legacy
        readers no planner can reach), and they pass through by design.
    """
    if tool_name in _policy_cache:
        return _policy_cache[tool_name]

    from src.domains.agents.registry import get_global_registry
    from src.domains.agents.registry.catalogue import ToolManifestNotFound

    try:
        policy = get_global_registry().get_tool_manifest(tool_name).mutation_policy
    except ToolManifestNotFound:
        return _offered_policy(tool_name)
    except RuntimeError, AttributeError:
        return None

    if not _readable_policy(tool_name, policy):
        return None
    _policy_cache[tool_name] = policy
    return policy


def _offered_policy(tool_name: str) -> str | None:
    """The policy the turn's offered manifest declares for exactly this tool.

    Only the tool's OWN declaration polices it: a name that resolves solely by
    a stripped suffix belongs to another tool, so it reads as no manifest.
    """
    from src.domains.agents.registry.manifest_resolution import resolve_tool_manifest_named

    manifest, canonical = resolve_tool_manifest_named(tool_name)
    if manifest is None or canonical != tool_name:
        return None
    policy = manifest.mutation_policy
    return policy if _readable_policy(tool_name, policy) else None


def _readable_policy(tool_name: str, policy: object) -> bool:
    """Whether a declared policy is one the gate knows.

    An unreadable declaration — a corrupt manifest, or a test that installed a
    mock registry — reads as UNKNOWN and the tool keeps working: a gate that can
    take the whole assistant down when a declaration is odd is worse than the
    hole it closes. Loud, never silent: the boot assert refuses such a value, so
    reaching this at runtime is itself the defect.
    """
    from src.domains.agents.registry.catalogue import MUTATION_POLICIES

    if policy is None or policy in MUTATION_POLICIES:
        return True
    logger.error("effect_policy_unreadable", tool_name=tool_name, policy_type=type(policy).__name__)
    return False


def resolve_unattended_stand_in(tool_name: str) -> tuple[str, str] | None:
    """The tool that declared itself a stand-in for ``tool_name``, and its case.

    Read on a refusal only — a rare path — so the catalogue is scanned rather
    than indexed. The boot check guarantees at most one declaration per tool,
    and a stand-in that needs no confirmation itself (ADR-085).

    Args:
        tool_name: The tool the gate refused.

    Returns:
        ``(stand_in_name, case)``, or None when nothing stands in for it or the
        catalogue cannot be read: a refusal never fails on its hint.
    """
    from src.domains.agents.registry import get_global_registry

    try:
        manifests = get_global_registry().list_tool_manifests()
    except RuntimeError, AttributeError:
        return None
    for manifest in manifests:
        stand_in = getattr(manifest, "stands_in_unattended_for", None)
        if stand_in is not None and stand_in.tool == tool_name:
            return str(manifest.name), stand_in.when
    return None


def _nameable_stand_in(
    tool_name: str, decision: GateDecision, request: ClaimRequest | None
) -> tuple[str, str] | None:
    """The stand-in a refusal may name: unattended, and inside a ReAct loop only.

    The pipeline has no loop to act on it — its response node calls no tool, so
    a name there invites an answer announcing work the turn will never do
    (ADR-248, invariant 1).
    """
    if decision.error_code != ERROR_CONFIRMATION_IMPOSSIBLE:
        return None
    if request is None or request.execution_mode != EXECUTION_MODE_REACT:
        return None
    return resolve_unattended_stand_in(tool_name)


class EffectAlreadyClaimed(RuntimeError):
    """A confirmed draft could not run, and nothing is known of what did.

    Raised only by :func:`gated_executor`, and only when the claim was lost to
    a row that kept no result — a first attempt that FAILED, or a winner still
    in flight. The tool wrapper answers the same situation with a payload
    because a tool result is read by a model; a draft executor's return value
    is read as the action's outcome. No completed outcome exists to return.

    Carries no message: the caller localises the sentence (``str(exc)`` empty →
    the locale's own wording), because a user-visible string never lives in a
    Python literal.

    Attributes:
        status: The existing row's status, for the log line only.
    """

    def __init__(self, *, status: str | None) -> None:
        super().__init__()
        self.status = status


@dataclass(frozen=True)
class ClaimTicket:
    """The right to perform one effect, or the record of one already performed.

    Attributes:
        effect_id: The ledger row.
        claim_token: Owner token; None when the claim was LOST, which means the
            effect already happened and must not happen again.
        served_result: What the winning call recorded, when it is available —
            the resume serves this instead of re-executing.
        served_status: The existing row's status when the claim was LOST.
            « Already performed » and « a previous attempt failed » are two
            different facts, and answering the second with the first sends the
            user away waiting for a result that will never come.
    """

    effect_id: uuid.UUID
    claim_token: uuid.UUID | None
    served_result: Any = None
    served_status: str | None = None


class _Ledger:
    """The gate's only door to the database.

    Kept as a tiny object rather than free functions so a unit test can replace
    it whole and prove the ORDER of operations, and so the wrapper carries no
    session knowledge.
    """

    async def claim(self, request: ClaimRequest) -> ClaimTicket | None:
        """Claim the right to act, in its OWN committed transaction.

        The commit is the point: an email is not transactional, so a claim that
        stayed inside the caller's open transaction could be rolled back after
        the mail had left — the dual-write hole this ledger exists to close.

        Args:
            request: What is about to happen and under which authority.

        Returns:
            A ticket, or None when the ledger itself is unavailable — the
            caller decides what that means per policy.
        """
        from src.domains.agents.effects.repository import EffectLedgerRepository
        from src.infrastructure.database.session import get_db_context

        try:
            async with get_db_context() as db:
                outcome = await EffectLedgerRepository(db).claim(request)
                await db.commit()
                if outcome.claimed:
                    return ClaimTicket(effect_id=outcome.effect.id, claim_token=outcome.claim_token)
                served = (
                    None
                    if outcome.effect.result_truncated
                    else EffectLedgerRepository.decrypted_result(outcome.effect)
                )
                return ClaimTicket(
                    effect_id=outcome.effect.id,
                    claim_token=None,
                    served_result=served,
                    served_status=outcome.effect.status.value,
                )
        except Exception as exc:  # noqa: BLE001 - see the caller's policy split
            effect_ledger_failures_total.labels(operation="claim").inc()
            logger.error(
                "effect_ledger_claim_failed",
                tool_name=request.tool_name,
                error_type=type(exc).__name__,
                exc_info=True,
            )
            return None

    async def close(
        self, effect_id: uuid.UUID, claim_token: uuid.UUID, *, outcome: ToolOutcome
    ) -> None:
        """Close the row from an EXPLICIT result.

        Best-effort by design: the effect has already happened, so failing to
        write its ending must not turn a successful action into an exception
        for the user. The failure is logged and, from lot 3, counted.

        Args:
            effect_id: The claimed row.
            claim_token: Its owner token.
            outcome: What the tool returned.
        """
        from src.domains.agents.effects.repository import EffectLedgerRepository
        from src.infrastructure.database.session import get_db_context

        try:
            async with get_db_context() as db:
                repository = EffectLedgerRepository(db)
                if outcome.waiting:
                    await repository.close_waiting(
                        effect_id,
                        claim_token,
                        result_payload=outcome.payload,
                    )
                elif outcome.succeeded:
                    await repository.close_success(
                        effect_id,
                        claim_token,
                        provider_ref=outcome.provider_ref,
                        result_payload=outcome.payload,
                    )
                else:
                    await repository.close_failure(
                        effect_id,
                        claim_token,
                        error_code="tool_reported_failure",
                        result_payload=outcome.payload,
                    )
                await db.commit()
        except Exception as exc:  # noqa: BLE001 - the effect already happened
            effect_ledger_failures_total.labels(operation="close").inc()
            logger.error(
                "effect_ledger_close_failed",
                effect_id=str(effect_id),
                error_type=type(exc).__name__,
                exc_info=True,
            )

    async def abandon(
        self, effect_id: uuid.UUID, claim_token: uuid.UUID, *, error_code: str
    ) -> None:
        """Close the row ABANDONED: the run stopped before the result came back.

        Best-effort like :meth:`close`: the effect may already have happened,
        and a register write must never be what fails the stop.

        Args:
            effect_id: The claimed row.
            claim_token: Its owner token.
            error_code: Why the outcome is unknown (``cancelled``).
        """
        from src.domains.agents.effects.repository import EffectLedgerRepository
        from src.infrastructure.database.session import get_db_context

        try:
            async with get_db_context() as db:
                await EffectLedgerRepository(db).close_abandoned(
                    effect_id, claim_token, error_code=error_code
                )
                await db.commit()
        except Exception as exc:  # noqa: BLE001 - the effect may already have happened
            effect_ledger_failures_total.labels(operation="abandon").inc()
            logger.error(
                "effect_ledger_abandon_failed",
                effect_id=str(effect_id),
                error_type=type(exc).__name__,
                exc_info=True,
            )

    async def refuse(self, request: ClaimRequest, *, error_code: str) -> None:
        """Record an effect that was NOT performed for want of authority."""
        from src.domains.agents.effects.repository import EffectLedgerRepository
        from src.infrastructure.database.session import get_db_context

        try:
            async with get_db_context() as db:
                await EffectLedgerRepository(db).refuse(request, error_code=error_code)
                await db.commit()
        except Exception as exc:  # noqa: BLE001 - a refusal must never raise
            effect_ledger_failures_total.labels(operation="refuse").inc()
            logger.error(
                "effect_ledger_refuse_failed",
                tool_name=request.tool_name,
                error_type=type(exc).__name__,
                exc_info=True,
            )


_LEDGER = _Ledger()

#: Statuses a lost claim may carry that mean the effect did NOT succeed. A
#: ``claimed`` row is a winner still in flight, and an ``abandoned`` one an
#: attempt whose outcome nobody knows — two different answers.
_NO_RETRY_STATUSES: Final[frozenset[str]] = frozenset({"failed", "refused"})


def _build_request(
    tool_name: str, policy: str, kwargs: dict[str, Any], scope: EffectScope | None
) -> ClaimRequest | None:
    """Build the claim, or None when there is no identity to attribute it to.

    Args:
        tool_name: The tool about to act.
        policy: Its declared policy.
        kwargs: The call arguments (digested, never stored in clear).
        scope: The authority the executor published, if any.

    Returns:
        The request, or None when no run context names a user — nothing can be
        written to a ledger whose every row belongs to someone.
    """
    from src.domains.agents.context.runtime_context import (
        executed_mode_of,
        runtime_context_if_running,
    )

    context = runtime_context_if_running()
    if context is None:
        return None
    if policy == "direct" and not has_execution_identity(scope):
        return None

    source: EffectSourceName = resolve_source(context, scope=scope)
    return ClaimRequest(
        user_id=context.user_id,
        thread_id=context.thread_id,
        run_id=scope.run_id if scope else context.thread_id,
        source=source,
        execution_mode=executed_mode_of(context),
        tool_name=tool_name,
        mutation_policy=policy,
        idempotency_key=(scope.idempotency_key if scope else f"unscoped:{uuid.uuid4().hex}"),
        args_digest=args_digest(tool_name, kwargs),
        # Built HERE because this is the only moment the arguments exist: the
        # row keeps a digest, never the call (ADR-263).
        label=build_effect_label(tool_name, kwargs),
        approval_kind=scope.approval_kind if scope else None,
        approval_ref=scope.approval_ref if scope else None,
        draft_digest=scope.draft_digest if scope else None,
    )


def claim_request_for(
    tool_name: str, policy: str, arguments: dict[str, Any]
) -> ClaimRequest | None:
    """The claim a tool files for an act its own gate does not see (ADR-298).

    Same construction as the gate's, under the scope the executor published
    for the current call, so the row joins the turn's other records.

    Args:
        tool_name: The capability recorded.
        policy: The mutation policy the row carries.
        arguments: What the act was asked.

    Returns:
        The request, or None outside any run context.
    """
    return _build_request(tool_name, policy, arguments, current_scope())


def _signature_of(coroutine: Callable[..., Awaitable[Any]]) -> inspect.Signature | None:
    """Read the tool's signature ONCE, at registration.

    Args:
        coroutine: The tool's own coroutine.

    Returns:
        Its signature, or None for a callable that has none — the gate stays
        total, it never refuses a tool because it could not introspect it.
    """
    try:
        return inspect.signature(coroutine)
    except TypeError, ValueError:
        return None


def _named_arguments(
    signature: inspect.Signature | None, args: tuple[Any, ...], kwargs: dict[str, Any]
) -> dict[str, Any]:
    """Give every argument its parameter name.

    A caller may spell a call positionally (``resolve_reference(ref, runtime,
    domain)``); the digest, the register and the replay must not depend on
    that choice — the same call made two ways is one effect.

    Args:
        signature: The tool's signature, when it has one.
        args: Positional arguments as passed.
        kwargs: Keyword arguments as passed.

    Returns:
        One dict keyed by parameter name. Unbindable positionals (a ``*args``
        tool, a mismatched call) are kept under ``_positional`` rather than
        dropped: evidence may be imperfect, never silently incomplete.
    """
    if not args:
        return _without_plumbing(kwargs)
    if signature is not None:
        # A ``*args`` tool, or a caller whose spelling does not match the
        # signature: fall through to the fallback below rather than lose the
        # arguments — evidence may be imperfect, never silently incomplete.
        with suppress(TypeError):
            return _without_plumbing(dict(signature.bind_partial(*args, **kwargs).arguments))
    return _without_plumbing({**kwargs, "_positional": list(args)})


def _without_plumbing(arguments: dict[str, Any]) -> dict[str, Any]:
    """Drop the arguments the EXECUTOR supplies, keeping the model's intent.

    ``ToolRuntime`` is injected per call and has no value identity, so ``str()``
    of it carries an address: two identical calls would produce two different
    digests, and the register could never say "this is the same call".

    Args:
        arguments: The call arguments, by name.

    Returns:
        The same mapping without the injected plumbing.
    """
    if FIELD_INJECTED_RUNTIME not in arguments:
        return arguments
    return {name: value for name, value in arguments.items() if name != FIELD_INJECTED_RUNTIME}


async def _pass_through(
    tool_name: str,
    policy: str | None,
    coroutine: Callable[..., Awaitable[Any]],
    args: tuple[Any, ...],
    kwargs: dict[str, Any],
) -> Any:
    """Run a capability that changes nothing, and record that it was consulted.

    Consultation recording adds no per-read database write, payload rendering
    or digest. The invocation door separately admits any native capability
    owners through a short, fresh authority transaction.

    A raised call is recorded and re-raised: the turn must see the exception,
    the register must see the consultation. ``CancelledError`` is deliberately
    NOT recorded — it is not an answer, and the turn it belongs to is being
    torn down.

    Args:
        tool_name: The capability being consulted.
        policy: Its declared policy, or None when it declares none.
        coroutine: The tool's own coroutine.
        args: Positional arguments, forwarded unchanged.
        kwargs: Keyword arguments, forwarded unchanged.

    Returns:
        Whatever the capability returned.

    Raises:
        Exception: Re-raised unchanged after the consultation is recorded.
    """
    started = time.perf_counter()
    try:
        result = await invoke_authorized(tool_name, policy, lambda: coroutine(*args, **kwargs))
    except Exception:
        record_treatment(tool_name, policy, succeeded=False, duration_ms=_elapsed_ms(started))
        raise
    record_treatment(
        tool_name,
        policy,
        succeeded=succeeded_only(result),
        duration_ms=_elapsed_ms(started),
    )
    from src.core.application_tools import APPLICATION_TOOL_NAMES

    if policy == "read" and tool_name in APPLICATION_TOOL_NAMES:
        from src.domains.agents.application.setting_choices import (
            with_read_setting_labels,
        )

        return with_read_setting_labels(result, tool_name=tool_name)
    return result


def _elapsed_ms(started: float) -> int:
    """Milliseconds since a ``perf_counter`` reading, never negative."""
    return max(0, int((time.perf_counter() - started) * 1000))


def _refusal_output(tool_name: str, error_code: str, message: str) -> dict[str, Any]:
    """The refusal the model reads, in the shape every tool error uses."""
    from src.domains.agents.tools.common import ToolErrorCode, ToolErrorModel

    return ToolErrorModel(
        code=ToolErrorCode.FORBIDDEN,
        message=f"{message} [{error_code}]",
        context={"tool": tool_name, "reason": error_code},
    ).to_response()


def note_refusal(
    tool_name: str, error_code: str, *, source: str | None, stand_in: str | None = None
) -> None:
    """Count, record and log one refusal — wherever the call was stopped.

    The gate stops most calls; the ReAct loop stops one more kind before the
    gate is reached (a confirmation nobody can give). Both must read alike to
    the operator and to an out-of-turn settle, so this is their one door.

    Args:
        tool_name: The capability that was refused.
        error_code: The stable code of the refusal.
        source: Who asked for the turn, for the log line.
        stand_in: The confirmation-free tool the refusal names, if any.
    """
    effect_refusals_total.labels(reason=error_code).inc()
    # ADR-276: an out-of-turn run settles from a CODE, never from the model's
    # prose. Recording here rather than at the decision keeps the decision a
    # pure function; outside such a run this is a no-op.
    record_refusal(tool_name, error_code)
    logger.info(
        "effect_refused", tool_name=tool_name, reason=error_code, source=source, stand_in=stand_in
    )


async def record_loop_refusal(
    tool_name: str, arguments: dict[str, Any], *, source: str | None
) -> None:
    """File a call the ReAct loop stopped before the gate, as the gate files its own.

    The loop refuses a confirmation nobody can give BEFORE the gate (N10). Since
    every MCP tool is asked on the gate's own predicate (spec 2026-10-29 D8), an
    unattended run's refusal happens THERE — and it must leave the register row the
    gate leaves: measured on Docker dev, a Pipeline routine's refusal had its row
    and a ReAct routine's none. Called under the call's own scope
    (``react_call_scope``), so the row joins the turn's other records.

    Args:
        tool_name: The capability the loop refused.
        arguments: What it was asked (digested, never stored in clear).
        source: Who asked for the turn, for the log line.
    """
    # The loop asked for it: an act it holds no policy for was treated as one to confirm.
    policy = resolve_policy(tool_name) or "confirm"
    request = claim_request_for(tool_name, str(policy), arguments)
    if request is not None:
        await _LEDGER.refuse(request, error_code=ERROR_CONFIRMATION_IMPOSSIBLE)
    note_refusal(tool_name, ERROR_CONFIRMATION_IMPOSSIBLE, source=source)


async def _refuse_or_ask(
    tool_name: str,
    decision: GateDecision,
    request: ClaimRequest | None,
    scope: EffectScope | None,
    named: dict[str, Any],
) -> Any:
    """Record a refusal, and answer it — with a question when one can be asked.

    Args:
        tool_name: The tool that was stopped.
        decision: The gate's verdict, carrying the error code and message.
        request: The claim that would have been made, when an identity exists.
        scope: The authority in force, for the log line.
        named: The call arguments, by name — what a confirmation would replay.

    Returns:
        A confirmation draft when someone is there to answer, else the refusal
        the model reads.
    """
    if request is not None:
        await _LEDGER.refuse(request, error_code=str(decision.error_code))
    stand_in = _nameable_stand_in(tool_name, decision, request)
    note_refusal(
        tool_name,
        str(decision.error_code),
        source=scope.source if scope else None,
        stand_in=stand_in[0] if stand_in else None,
    )
    if decision.error_code == ERROR_CONFIRMATION_MISSING:
        # Someone IS there to answer: ask, do not fail. The draft is the shape
        # both execution modes already confirm, so the card, the queueing and
        # the resume all come for free (ADR-263).
        from src.domains.agents.effects.confirmation import confirmation_draft

        return confirmation_draft(tool_name, named)
    # Nobody can confirm: name the tool that acts without a confirmation, so a
    # loop holding it corrects its own call in this turn (ADR-310's first rung).
    message = unattended_refusal_message(*stand_in) if stand_in else str(decision.llm_message)
    return _refusal_output(tool_name, str(decision.error_code), message)


def _serve_lost_claim(tool_name: str, ticket: ClaimTicket) -> Any:
    """Answer a call whose effect another already performed.

    Serving the record is what makes one approval one execution — the measured
    defect this whole programme starts from.

    Args:
        tool_name: The tool that lost the claim.
        ticket: The lost claim, carrying whatever the winner recorded.

    Returns:
        The winner's result, or an honest statement when it has none yet.
    """
    if isinstance(ticket.served_result, dict) and ticket.served_result.get("truncated") is True:
        ticket = ClaimTicket(ticket.effect_id, ticket.claim_token, None, ticket.served_status)
    served = "record" if ticket.served_result is not None else "none"
    effect_already_performed_total.labels(served=served).inc()
    logger.info("effect_already_performed", tool_name=tool_name, served=served)
    if ticket.served_result is None:
        # Lost to a call that kept no result. Repeating the effect is the one
        # thing we must not do, and ``None`` is not a tool result — but WHICH
        # fact this is matters: a failed first attempt sent the model waiting
        # for a result that will never arrive.
        if ticket.served_status == "abandoned":
            # Cut before its result came back: « it failed » would invite a
            # retry of an e-mail that may have left.
            return _refusal_output(
                tool_name,
                "effect_abandoned",
                "A previous attempt of this action under the same approval was "
                "interrupted before its result came back: whether it happened is "
                "not known, and it was not retried automatically. Tell the user, "
                "and ask them to check before attempting it again.",
            )
        if ticket.served_status in _NO_RETRY_STATUSES:
            return _refusal_output(
                tool_name,
                f"effect_{ticket.served_status}",
                "A previous attempt of this action under the same approval did "
                "not succeed, and it was not retried automatically. Tell the "
                "user, and ask before attempting it again.",
            )
        return _refusal_output(
            tool_name,
            "effect_already_performed",
            "This action was already performed under the same approval and was "
            "not repeated; its result is not available yet.",
        )
    return ticket.served_result


async def _perform_and_close(
    ticket: ClaimTicket, act: Callable[[], Awaitable[Any]], *, policy: str
) -> Any:
    """Run the claimed effect and close its row from what came back.

    One implementation for both gates: a tool call and a draft executor close
    their books the same way, and a second copy is how one of them stops
    closing them on the failure path.

    Args:
        ticket: The won claim — its token is the right to close the row.
        act: The effect itself.
        policy: The declared policy, for the outcome counter.

    Returns:
        Whatever the effect returned.

    Raises:
        Exception: Re-raised unchanged after the row is closed as failed.
        asyncio.CancelledError: Re-raised once the row is closed — a stopped
            turn stays stopped.
    """
    claim_token = ticket.claim_token
    if claim_token is None:  # pragma: no cover - the caller checks first
        raise ValueError("a claim that was not won cannot be closed")
    try:
        result = await act()
    except asyncio.CancelledError:
        # Cut before the result came back — an attempt's time bound, a stop, a
        # shutdown. Whether the effect happened is unknown, which is ABANDONED,
        # and only the claim's owner can write it: left CLAIMED, the row is an
        # orphan nothing ever closes (production 2026-09-25, a routine attempt
        # cut at its 300 s bound during a browser task).
        effect_outcomes_total.labels(policy=policy, status="abandoned").inc()
        await _settle(
            lambda: _LEDGER.abandon(ticket.effect_id, claim_token, error_code="cancelled")
        )
        raise
    except LEDGER_KNOWN_FAILURES as known:
        # Keep known dispositions for a replay: partial delivery, a refused admission
        # and a source refused before any provider write must not become an unknown
        # outcome. One projection reads them (``raised_failure``), as the card does.
        # Other exceptions stay unknown. The caller still receives the typed exception.
        outcome = read_outcome(raised_failure(known))
        effect_outcomes_total.labels(policy=policy, status=outcome.status).inc()
        await _settle(lambda: _LEDGER.close(ticket.effect_id, claim_token, outcome=outcome))
        raise
    except Exception:
        effect_outcomes_total.labels(policy=policy, status="failed").inc()
        failed = ToolOutcome(succeeded=False, provider_ref=None, payload=None)
        await _settle(lambda: _LEDGER.close(ticket.effect_id, claim_token, outcome=failed))
        raise

    outcome = read_outcome(result)
    effect_outcomes_total.labels(policy=policy, status=outcome.status).inc()
    await _settle(lambda: _LEDGER.close(ticket.effect_id, claim_token, outcome=outcome))
    return result


async def _settle(write: Callable[[], Awaitable[None]]) -> None:
    """Write a row's ending even while the turn is being stopped.

    A stop landing on the write itself — the tool had answered, the row was
    being closed — would otherwise cut it and leave the row CLAIMED; the
    registers' one mechanism carries it through.

    Args:
        write: Builds the ledger write; called exactly once.

    Raises:
        asyncio.CancelledError: When a stop was delivered meanwhile, once the
            write is done.
    """
    if await write_through_cancellation(
        write, attempts=CANCELLATION_GRACE_ATTEMPTS, label="effect_settle"
    ):
        raise asyncio.CancelledError


def _count_claim(policy: str, request: ClaimRequest | None, ticket: ClaimTicket | None) -> None:
    """Count an effect that was actually claimed by THIS call.

    A lost claim is not a new effect: it is counted by ``_serve_lost_claim``
    under its own question ("how many duplicates did we stop?").

    Args:
        policy: The declared policy of the capability.
        request: The claim that was made, when there was an identity to make it.
        ticket: What the ledger answered.
    """
    if ticket is None or ticket.claim_token is None or request is None:
        return
    effect_claims_total.labels(
        policy=policy, source=request.source, execution_mode=request.execution_mode
    ).inc()


async def _unrecorded_or_refused(
    tool_name: str, policy: str, request: ClaimRequest | None, unscoped: bool
) -> dict[str, Any] | None:
    """Decide what an effect that could NOT be recorded is allowed to do.

    Confirmed effects and explicitly direct communications require a durable
    claim. Historical reversible/artefact effects retain their fail-open
    bookkeeping rule; the gap remains counted and logged.

    Args:
        tool_name: The capability about to act.
        policy: Its declared policy.
        request: The claim that would have been made, when an identity existed.
        unscoped: Whether the call ran outside any published authority.

    Returns:
        A refusal payload when the effect must not happen, else None.
    """
    if policy in STRICT_LEDGER_POLICIES:
        effect_refusals_total.labels(reason="ledger_unavailable").inc()
        logger.error("effect_refused_ledger_unavailable", tool_name=tool_name)
        return _refusal_output(
            tool_name,
            "ledger_unavailable",
            "This action could not be recorded and was therefore not performed. "
            "Tell the user it must be retried.",
        )

    reason = _UNRECORDED_NO_CLAIM if request is not None else _UNRECORDED_NO_CONTEXT
    effect_unrecorded_total.labels(policy=policy, reason=reason).inc()
    logger.warning("effect_unrecorded", tool_name=tool_name, policy=policy, unscoped=unscoped)
    # The metric counts; the row says WHICH account and WHICH turn (ADR-263
    # lot 8). One detection, two destinations — never a second detector.
    await record_integrity_event(
        IntegrityKind.EFFECT_UNRECORDED,
        user_id=request.user_id if request is not None else None,
        run_id=request.run_id if request is not None else None,
        detail=f"{reason}:{policy}",
    )
    return None


def gated(
    tool_name: str, coroutine: Callable[..., Awaitable[Any]]
) -> Callable[..., Awaitable[Any]]:
    """Install the effect gate on one tool coroutine (ADR-263).

    Idempotent: wrapping an already-gated coroutine returns it unchanged, so a
    module reload or a second registration cannot nest two gates.

    Args:
        tool_name: The registered name, which is how the policy is resolved.
        coroutine: The tool's own coroutine.

    Returns:
        The gated coroutine, carrying :data:`EFFECT_GATED_ATTR`.
    """
    if getattr(coroutine, EFFECT_GATED_ATTR, False):
        if getattr(coroutine, EFFECT_GATED_NAME_ATTR, tool_name) == tool_name:
            return coroutine
        # A renamed copy of an already-gated tool: re-gate the ORIGINAL under
        # the new name rather than nesting a second gate that would claim the
        # same effect twice.
        coroutine = getattr(coroutine, "__wrapped__", coroutine)

    signature = _signature_of(coroutine)

    @functools.wraps(coroutine)
    async def _run_gated(*args: Any, **kwargs: Any) -> Any:
        policy, refusal = await _call_effect_policy(tool_name, signature, args, kwargs)
        if refusal is not None:
            return refusal
        # Spec D9: a routine may have pre-approved this MCP server — read HERE alone.
        scope = preapproved_scope(tool_name, policy, current_scope())
        decision = decide_effect(policy, scope, carrier=current_origin_carries_drafts())

        if decision.action is GateAction.PASS_THROUGH:
            return await _pass_through(tool_name, policy, coroutine, args, kwargs)

        # The evidence, the digest and the replay all speak NAMES: a caller
        # that passed its arguments positionally (``resolve_reference`` has
        # one) must not produce a different record, nor an unreplayable draft.
        named = _named_arguments(signature, args, kwargs)
        request = _build_request(tool_name, str(policy), named, scope)

        if decision.action is GateAction.REFUSE:
            # ADR-418: in a routine, the person's grants may answer the draft it builds.
            build = functools.partial(_pass_through, tool_name, policy, coroutine, args, kwargs)
            refuse = functools.partial(_refuse_or_ask, tool_name, decision, request, scope, named)
            return await stood_in_or_refused(tool_name, policy, decision, build, refuse)

        # LEDGER: claim, act, close.
        ticket = await _LEDGER.claim(request) if request is not None else None
        _count_claim(str(policy), request, ticket)
        if ticket is None:
            refusal = await _unrecorded_or_refused(
                tool_name, str(policy), request, bool(decision.unscoped)
            )
            return (
                refusal
                if refusal is not None
                else await invoke_authorized(tool_name, policy, lambda: coroutine(*args, **kwargs))
            )

        if ticket.claim_token is None:
            # The ledger can be newer than the restored graph checkpoint.
            withdraw_replayed_effect_proof()
            return _serve_lost_claim(tool_name, ticket)

        return await _perform_and_close(
            ticket,
            lambda: invoke_authorized(tool_name, policy, lambda: coroutine(*args, **kwargs)),
            policy=str(policy),
        )

    # ``functools.wraps`` sets ``__wrapped__``, which ``inspect`` follows: the
    # tool keeps its name, its docstring AND its readable source, so anything
    # that introspects a tool — including tests that assert on what a tool
    # calls — sees the tool rather than the gate.
    adapted = refusal_safe(tool_name, _run_gated)
    functools.update_wrapper(adapted, coroutine)
    setattr(adapted, EFFECT_GATED_ATTR, True)
    setattr(adapted, EFFECT_GATED_NAME_ATTR, tool_name)
    return adapted


async def _call_effect_policy(
    tool_name: str,
    signature: inspect.Signature | None,
    args: tuple[Any, ...],
    kwargs: dict[str, Any],
) -> tuple[str | None, object | None]:
    from src.core.application_tools import APPLICATION_TOOL_NAMES
    from src.domains.agents.application.confirmation_policy import (
        policy_for_call,
        reversible_access_refusal,
    )

    policy = resolve_policy(tool_name)
    if tool_name not in APPLICATION_TOOL_NAMES or policy != "draft":
        return policy, None
    policy = policy_for_call(tool_name, _named_arguments(signature, args, kwargs), policy)
    return policy, (await reversible_access_refusal(tool_name) if policy == "reversible" else None)


def assert_effect_gate_completeness() -> None:
    """Assert every registered capability actually goes through the gate (ADR-263).

    The gate is installed at registration, so this checks the property that
    installation is supposed to guarantee rather than trusting that it ran.
    It found the second registration path the day it was written: 114 of 122
    tools entered the registry through ``_collect_tools_from_module``, which
    wrote straight into the dictionary and never called the installer.

    Called from ``init_agent_registry`` after the tools are loaded, and from a
    unit test so CI catches it before a boot does (ADR-085 placement).

    Raises:
        AssertionError: Listing every capability that bypasses the gate.
    """
    from src.domains.agents.services.draft_executor_types import (
        EXECUTOR_REGISTRY,
        UNGATED_EXECUTORS,
    )
    from src.domains.agents.tools.tool_registry import get_all_tools

    ungated = sorted(
        name
        for name, tool in get_all_tools().items()
        if not getattr(getattr(tool, "coroutine", None), EFFECT_GATED_ATTR, False)
    )
    ungated_executors = sorted(
        draft_type
        for draft_type, executor in EXECUTOR_REGISTRY.items()
        # The declared exemptions. An executor whose effect is recorded by the
        # TOOL it replays: gating it too would claim a second row for one
        # effect — and both claims would share the scope key, so the inner call
        # would be mistaken for a replay and never run at all. And an executor
        # that performs no act of LIA's: the person acted themself (ADR-403).
        if draft_type not in UNGATED_EXECUTORS and not getattr(executor, EFFECT_GATED_ATTR, False)
    )
    if ungated or ungated_executors:
        raise AssertionError(
            f"{len(ungated)} tool(s) and {len(ungated_executors)} draft executor(s) "
            f"bypass the effect gate — tools: {ungated}; executors: "
            f"{ungated_executors}. They were registered through a path that does "
            "not install it; route that path through "
            "``tool_registry._install_effect_gate`` or ``register_executor``."
        )


def gated_executor(draft_type: str, executor: ExecutorFnT, *, strict: bool = False) -> ExecutorFnT:
    """Install the effect gate on a draft executor (ADR-263).

    A draft executor is where a confirmed draft becomes a real effect — the
    email actually leaves. The tool that BUILT the draft passed through the
    gate untouched (it changed nothing); this is the call that must be claimed
    before it happens and closed from its result.

    The policy recorded is ``draft``, because that is the policy that applied:
    the user confirmed the draft they were shown.

    Args:
        draft_type: The draft family, used as the tool name in the ledger.
        executor: ``(draft_content, user_id, deps) -> result``.
        strict: Require exact approval and durable claim for strict draft families.

    Returns:
        The gated executor, carrying :data:`EFFECT_GATED_ATTR`.
    """
    # The family declaration is mandatory even if a caller omits the option.
    strict = strict or draft_type in {"application_action", "peer_message"}
    if getattr(executor, EFFECT_GATED_ATTR, False):
        if strict and not getattr(executor, _DURABLE_DRAFT_CLAIM_ATTR, False):
            raise ValueError("A legacy executor gate cannot serve a strict draft family")
        return executor

    @functools.wraps(executor)
    async def _run_gated_executor(
        draft_content: dict[str, Any], user_id: uuid.UUID, deps: Any
    ) -> dict[str, Any]:
        scope = current_scope()
        if strict and not valid_draft_approval(scope, draft_content):
            return {"success": False, "error_code": "CONFIRMATION_MISSING"}
        request = _build_request(f"draft:{draft_type}", "draft", {"draft": draft_content}, scope)
        ticket = await _LEDGER.claim(request) if request is not None else None
        _count_claim("draft", request, ticket)
        if ticket is None:
            if strict:
                return {"success": False, "error_code": "DEPENDENCY_ERROR"}
            # No run context, or the ledger is down. A confirmed draft is the
            # user's explicit instruction: refusing it here would lose what
            # they asked for over OUR bookkeeping. It runs, and the gap is
            # loud rather than silent.
            draft_reason = _UNRECORDED_NO_CLAIM if request is not None else _UNRECORDED_NO_CONTEXT
            effect_unrecorded_total.labels(policy="draft", reason=draft_reason).inc()
            logger.warning("effect_unrecorded_draft", draft_type=draft_type)
            await record_integrity_event(
                IntegrityKind.EFFECT_UNRECORDED,
                user_id=user_id,
                run_id=request.run_id if request is not None else None,
                detail=f"{draft_reason}:draft",
            )
            served: dict[str, Any] = await invoke_authorized(
                f"draft:{draft_type}",
                "confirm",
                lambda: executor(draft_content, user_id, deps),
            )
            return served

        if ticket.claim_token is None:
            withdraw_replayed_effect_proof()
            effect_already_performed_total.labels(
                served="record" if ticket.served_result is not None else "none"
            ).inc()
            logger.info(
                "effect_already_performed_draft",
                draft_type=draft_type,
                served_status=ticket.served_status,
            )
            if ticket.served_result is None or (
                isinstance(ticket.served_result, dict)
                and ticket.served_result.get("truncated") is True
            ):
                # Nothing was recorded, so nothing is known. Raise, and let
                # the caller report the missing completed outcome in the
                # reader's language.
                raise EffectAlreadyClaimed(status=ticket.served_status)
            recorded: dict[str, Any] = ticket.served_result
            return recorded

        performed: dict[str, Any] = await _perform_and_close(
            ticket,
            lambda: invoke_authorized(
                f"draft:{draft_type}",
                "confirm",
                lambda: executor(draft_content, user_id, deps),
            ),
            policy="draft",
        )
        return performed

    setattr(_run_gated_executor, EFFECT_GATED_ATTR, True)
    setattr(_run_gated_executor, EFFECT_GATED_NAME_ATTR, draft_type)
    setattr(_run_gated_executor, _DURABLE_DRAFT_CLAIM_ATTR, strict)
    return _run_gated_executor
