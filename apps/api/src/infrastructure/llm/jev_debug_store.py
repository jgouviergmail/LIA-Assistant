"""Encrypted Redis diagnostics of one discussion's JEV calls, bounded by count AND call age."""

import asyncio
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from itertools import islice
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

import structlog
from pydantic import JsonValue

from src.core.constants import (
    DEBUG_OBSERVATION_BUFFER_BYTES,
    DEBUG_OBSERVATION_BUFFER_EVENTS,
    DEBUG_OBSERVATION_PROJECTION_NODES,
)
from src.core.debug_observation import capture_optional, observer_present, visible_jev_scope
from src.core.debug_projection import project_observation
from src.core.security.utils import decrypt_data, encrypt_data
from src.domains.llm_config.jev_registry import JEV_USAGES, JevUsage
from src.infrastructure.async_utils import finish_owned_task
from src.infrastructure.debug_observation._scripts import APPEND_FEED
from src.infrastructure.debug_observation.transport import new_store
from src.infrastructure.llm.jev_debug_models import (
    TRACE_BATCH_LIMIT,
    TRACE_LABEL_CHARACTERS,
    TRACE_LIMIT,
    TRACE_TTL_SECONDS,
    ContextPreview,
    JevAction,
    JevCallTrace,
    JevResultOrigin,
    JevTracePage,
    context_preview,
    decision_preview,
)
from src.infrastructure.llm.typesafe_client import (
    ChoiceAnswer,
    ChoiceQuestion,
    DecisionQuestion,
    DecisionUsage,
    InvalidResponseReason,
    NoulAnswer,
    NoulQuestion,
    ScoreAnswer,
    ScoreQuestion,
)

DecisionAnswer = ChoiceAnswer | NoulAnswer | ScoreAnswer

if TYPE_CHECKING:
    from src.infrastructure.debug_observation.presence import Lease, PresenceStore

logger = structlog.get_logger(__name__)

# Pruning and writes are atomic across workers on LIA's Redis instance,
# including updates to the same native attempt.
_PRUNE = """
local expired = redis.call('ZRANGEBYSCORE', KEYS[2], '-inf', ARGV[1])
for _, id in ipairs(expired) do
    redis.call('HDEL', KEYS[1], id)
    redis.call('ZREM', KEYS[2], id)
end
local excess = redis.call('ZRANGE', KEYS[2], 0, -(tonumber(ARGV[2]) + 1))
for _, id in ipairs(excess) do
    redis.call('HDEL', KEYS[1], id)
    redis.call('ZREM', KEYS[2], id)
end
"""
_WRITE = (
    APPEND_FEED
    + """
if redis.call('HGET', KEYS[3], 'phase') ~= 'active' or redis.call('PTTL', KEYS[3]) <= 0 or
   redis.call('HGET', KEYS[3], 'owner') ~= ARGV[8] or
   redis.call('HGET', KEYS[3], 'scope') ~= ARGV[12] then return 0 end
local previous = redis.call('HGET', KEYS[1], ARGV[4])
if tonumber(ARGV[6]) <= tonumber(ARGV[1]) then return 0 end
-- The clear prefix contains only a finality bit, never diagnostic content.
-- A delayed initial write must not undo the consumer's confirmed action.
if previous and string.sub(previous, 1, 1) == '1' and ARGV[7] == '0' then
    return 0
end
redis.call('HSET', KEYS[1], ARGV[4], ARGV[5])
redis.call('EXPIRE', KEYS[1], ARGV[3])
-- Redis 7.4 (the deployed version): expire each encrypted body even when
-- later calls keep the account's hash alive. HSET clears the previous field TTL.
local deadline = math.floor((tonumber(ARGV[6]) + tonumber(ARGV[3])) * 1000)
redis.call('HPEXPIREAT', KEYS[1], deadline, 'FIELDS', 1, ARGV[4])
redis.call('ZADD', KEYS[2], ARGV[6], ARGV[4])
"""
    + _PRUNE
    + """
redis.call('EXPIRE', KEYS[2], ARGV[3])
-- Only viewers attached to this discussion's JEV view receive its encrypted copy.
-- The primary lease and every destination are fenced in this same transition.
for _, member in ipairs(redis.call('ZRANGE', KEYS[4], 0, -1)) do
    if string.sub(member, 1, string.len(ARGV[8]) + 1) == ARGV[8] .. ':' then
        local key = ARGV[9] .. ':lease:' .. member
        local active = redis.call('HMGET', key, 'phase', 'owner', 'scope')
        local ttl = redis.call('PTTL', key)
        if ttl > 0 and active[1] == 'active' and active[2] == ARGV[8] and active[3] == ARGV[12] then
            append_feed(ARGV[9] .. ':feed:' .. member, ARGV[9] .. ':size:' .. member,
                string.sub(ARGV[5], 3), ARGV[4], ARGV[7], tonumber(ARGV[10]), tonumber(ARGV[11]), ttl)
        end
    end
end
return 1
"""
)
_READ = _PRUNE + """
local result = {}
for _, id in ipairs(redis.call('ZREVRANGE', KEYS[2], 0, tonumber(ARGV[2]) - 1)) do
    local value = redis.call('HGET', KEYS[1], id)
    if value then table.insert(result, string.sub(value, 3)) end
end
return result
"""


def trace_keys(user_id: UUID, scope: str) -> tuple[str, str]:
    """One discussion generation's retained calls: their records, and their index by start.

    Under the account's own namespace, so a discussion coordinate never reaches another
    account's calls.
    """
    prefix = f"debug:jev:{user_id}:{scope.removeprefix('jev:')}"
    return f"{prefix}:data", f"{prefix}:index"


async def write_trace(
    user_id: UUID, trace: JevCallTrace, *, store: PresenceStore, lease_key: str, scope: str
) -> bool:
    """The observation owner writes on its own pool; Redis rechecks presence atomically.

    ``scope`` is the viewer's: the discussion's JEV view the trace is filed under and sent
    to, never another view of the account.
    """
    finality = int(trace.action != "pending")
    return bool(
        await store.client.eval(
            _WRITE,
            4,
            *trace_keys(user_id, scope),
            lease_key,
            f"{store.prefix}:index",
            datetime.now(UTC).timestamp() - TRACE_TTL_SECONDS,
            TRACE_LIMIT,
            TRACE_TTL_SECONDS,
            str(trace.id),
            f"{finality}:{encrypt_data(trace.model_dump_json())}",
            trace.started_at.timestamp(),
            finality,
            str(user_id),
            store.prefix,
            DEBUG_OBSERVATION_BUFFER_EVENTS,
            DEBUG_OBSERVATION_BUFFER_BYTES,
            scope,
        )
    )


async def write_observed_trace(store: PresenceStore, lease: Lease, body: str) -> bool:
    """Lifespan-injected native writer; the controller imports no model subsystem."""
    return await write_trace(
        UUID(lease.owner),
        JevCallTrace.model_validate_json(body),
        store=store,
        lease_key=store.key(lease.member),
        scope=lease.scope,
    )


async def read_traces(user_id: UUID, scope: str) -> JevTracePage:
    """An explicit visible-page read owns and closes its isolated diagnostic pool.

    Args:
        user_id: The authenticated account; its namespace is the only one read.
        scope: The discussion's JEV view (``jev_observation_scope``).

    Returns:
        That discussion's retained calls, newest first.
    """
    store = new_store()
    try:
        values = await store.client.eval(
            _READ,
            2,
            *trace_keys(user_id, scope),
            datetime.now(UTC).timestamp() - TRACE_TTL_SECONDS,
            TRACE_LIMIT,
        )
    finally:
        await finish_owned_task(asyncio.create_task(store.client.aclose()))
    return JevTracePage(calls=[call for value in values if (call := _readable(value)) is not None])


def _capture_trace(
    user_id: UUID, scope: str, factory: Callable[[], JevCallTrace]
) -> JevCallTrace | None:
    created: JevCallTrace | None = None

    def freeze() -> tuple[str, str, int]:
        nonlocal created
        created = factory()
        return created.model_dump_json(), str(created.id), 1 if created.action == "pending" else 2

    return created if capture_optional(user_id, scope, freeze) else None


def _view(user_id: UUID, trace: JevCallTrace) -> str | None:
    """The JEV view a captured trace belongs to, while that view is still visible."""
    scope = trace.scope
    return scope if scope is not None and observer_present(user_id, scope) else None


def _readable(value: str) -> JevCallTrace | None:
    """One stored trace, or ``None`` when another version wrote it (or its key changed).

    A trace lives an hour across deployments: a field a release retires, or a
    rotated key, must cost that one trace, never the whole page.
    """
    try:
        return JevCallTrace.model_validate_json(decrypt_data(value))
    except ValueError as exc:  # pydantic's ValidationError is a ValueError, as is decryption's
        logger.debug("jev_debug_trace_unreadable", error_type=type(exc).__name__)
        return None


def _question_facts(question: DecisionQuestion) -> dict[str, object]:
    """Use native fields directly; the bounded projector walks them before any serialization.

    A Choice's criteria are its options, a Score's its levels lowest first; a Noul's two
    sides are spelled out.
    """
    criteria: object = (
        {"true": question.criteria.true, "false": question.criteria.false}
        if isinstance(question, NoulQuestion)
        else question.criteria
    )
    return {"type": question.type, "instructions": question.instructions, "criteria": criteria}


async def begin_trace(
    *,
    user_id: UUID,
    usage: JevUsage,
    run_id: str,
    model: str,
    state: JsonValue,
    question: DecisionQuestion | Mapping[str, DecisionQuestion],
) -> JevCallTrace | None:
    """Offer native input lazily; visibility was authorized by the presence endpoint.

    Only a call whose work runs for the discussion a panel shows is captured, in that
    discussion's JEV view (``visible_jev_scope``): work bound to no discussion is not.
    """
    scope = visible_jev_scope(user_id)
    if scope is None:
        return None

    def build() -> JevCallTrace:
        data, partial = project_observation(
            {
                "state": state,
                "question": (
                    _question_facts(question)
                    if not isinstance(question, Mapping)
                    else {
                        key: _question_facts(value)
                        for key, value in islice(
                            question.items(), DEBUG_OBSERVATION_PROJECTION_NODES
                        )
                    }
                ),
            }
        )
        preview = context_preview(data)
        preview.source_limited |= partial
        return JevCallTrace(
            id=uuid4(),
            run_id=run_id,
            caller=JEV_USAGES[usage].llm_type,
            usage=usage.value,
            started_at=datetime.now(UTC),
            requested_model=model,
            question_count=1 if not isinstance(question, Mapping) else len(question),
            context=preview,
            scope=scope,
        )

    return _capture_trace(user_id, scope, build)


async def save_trace(user_id: UUID, trace: JevCallTrace | None) -> None:
    """Queue a detached fact; no diagnostic await runs on the paid result path."""
    if trace is not None and (scope := _view(user_id, trace)) is not None:
        _capture_trace(user_id, scope, lambda: trace)


async def record_action(
    user_id: UUID,
    trace: JevCallTrace | None,
    *,
    action: JevAction,
    outcome: str,
    target: str | None = None,
    decision_labels: dict[str, str] | Callable[[], dict[str, str]] | None = None,
    observed_result: (
        tuple[JevResultOrigin, ContextPreview | Callable[[], ContextPreview] | None] | None
    ) = None,
) -> None:
    if trace is not None and (scope := _view(user_id, trace)) is not None:
        origin, preview = observed_result or (None, None)
        _capture_trace(
            user_id,
            scope,
            lambda: trace.model_copy(
                update={
                    "action": action,
                    "outcome": outcome,
                    "action_target": target[:240] if target else None,
                    "observed_result": preview() if callable(preview) else preview,
                    "observed_result_origin": origin if preview is not None else None,
                    "decision_labels": {
                        key[:100]: value[:TRACE_LABEL_CHARACTERS]
                        for key, value in islice(
                            (
                                (
                                    decision_labels()
                                    if callable(decision_labels)
                                    else decision_labels
                                )
                                or {}
                            ).items(),
                            TRACE_BATCH_LIMIT,
                        )
                    },
                }
            ),
        )


def _answer_fields(
    answer: DecisionAnswer | Mapping[str, DecisionAnswer] | None,
    question: DecisionQuestion | Mapping[str, DecisionQuestion],
) -> dict[str, object]:
    """One bounded native preview, with the exact number of batch answers left out."""
    if isinstance(answer, ChoiceAnswer | NoulAnswer | ScoreAnswer) and isinstance(
        question, ChoiceQuestion | NoulQuestion | ScoreQuestion
    ):
        return {"response": decision_preview(answer, question)}
    if not isinstance(answer, Mapping) or not isinstance(question, Mapping):
        return {"responses": {}, "omitted_responses": 0}
    responses = {
        key: preview
        for key, value in islice(answer.items(), TRACE_BATCH_LIMIT)
        if key in question
        and (preview := decision_preview(value, question[key], limit=3)) is not None
    }
    return {"responses": responses, "omitted_responses": len(answer) - len(responses)}


async def finish_trace(
    user_id: UUID,
    trace: JevCallTrace | None,
    *,
    answer: DecisionAnswer | Mapping[str, DecisionAnswer] | None,
    question: DecisionQuestion | Mapping[str, DecisionQuestion],
    reported_model: str | None,
    duration_ms: float,
    outcome: str,
    action: JevAction,
    status_code: int | None,
    counters: DecisionUsage | None,
    cost_eur: float | None,
    invalid_response_reason: InvalidResponseReason | None = None,
) -> JevCallTrace | None:
    """Record the call even if accounting or its consumer subsequently fails."""
    if trace is None or (scope := _view(user_id, trace)) is None:
        return None
    try:
        completed = _capture_trace(
            user_id,
            scope,
            lambda: trace.model_copy(
                update={
                    "reported_model": reported_model,
                    "duration_ms": duration_ms,
                    **_answer_fields(answer, question),
                    "outcome": outcome,
                    "invalid_response_reason": invalid_response_reason,
                    "action": action,
                    "status_code": status_code,
                    "input_tokens": counters.input_tokens if counters else None,
                    "output_tokens": counters.output_tokens if counters else None,
                    "cost_eur": cost_eur,
                }
            ),
        )
        return completed
    except Exception as exc:
        logger.debug("jev_debug_format_unavailable", error_type=type(exc).__name__)
        return None
