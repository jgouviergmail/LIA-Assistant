"""Own one paid request through disconnect, revocation, usage persistence and shutdown."""

import asyncio
from datetime import UTC, datetime

import structlog
from starlette.requests import Request

from src.core.constants import TRAINING_CANCEL_POLL_SECONDS
from src.core.exceptions import BaseAPIException, UsageLimitExceededError
from src.core.llm_agent_config import LLMAgentConfig
from src.domains.chat.service import TrackingContext
from src.domains.training.decision import file_decision
from src.domains.training.errors import InvocationRefused
from src.domains.training.evidence import ActorReply
from src.domains.training.execution_models import ExecutionOutcome, TrainingExecution, UsageState
from src.domains.training.executions import Producer, TrainingExecutions
from src.domains.training.features import TrainingAnswer
from src.domains.training.feedback import Feedback
from src.domains.training.invoke import InvocationFacts, invoke
from src.domains.training.language_quarter import LANGUAGE_ANSWERS, LanguageAnswer
from src.domains.training.research import search_public
from src.domains.training.research_schemas import ResearchResult, SearchIntent
from src.infrastructure.async_utils import finish_owned_task
from src.infrastructure.database.session import get_db_context

logger = structlog.get_logger(__name__)
_producers: set[asyncio.Task[None]] = set()


async def _disconnect(request: Request) -> None:
    """The body is parsed before entry; now wait for the actual ASGI disconnect."""
    while (await request.receive())["type"] != "http.disconnect":
        continue


async def serve(
    producer: Producer, purpose: str, language: str, snapshot: LLMAgentConfig, request: Request
) -> None:
    """The initiating request owns every coroutine, including cancellation cleanup."""
    entered = asyncio.Event()
    task = asyncio.create_task(
        _run(producer, purpose, language, snapshot, entered), name="training_producer"
    )
    _producers.add(task)
    task.add_done_callback(_completed)
    disconnected = asyncio.create_task(_disconnect(request), name="training_disconnect")
    try:
        done, _ = await asyncio.wait((task, disconnected), return_when=asyncio.FIRST_COMPLETED)
        if disconnected in done:
            disconnected.result()
            raise asyncio.CancelledError
        task.result()
    finally:
        if not task.done():
            task.cancel()
        disconnected.cancel()
        await finish_owned_task(
            asyncio.create_task(_join_request(task, disconnected, producer, entered))
        )


def _completed(task: asyncio.Task[None]) -> None:
    """Release the strong reference only after all owned finalizers finish."""
    _producers.discard(task)
    if not task.cancelled() and (error := task.exception()) is not None:
        logger.error("training_producer_unclosed", error_type=type(error).__name__)


async def _join_request(
    task: asyncio.Task[None],
    disconnected: asyncio.Task[None],
    producer: Producer,
    entered: asyncio.Event,
) -> None:
    """A cancelled task that never entered cannot run its own finally block."""
    await asyncio.gather(task, disconnected, return_exceptions=True)
    if not entered.is_set():
        async with get_db_context() as db:
            await TrainingExecutions(db).close(
                producer, outcome="not_sent", usage_state="not_sent", decision_available=False
            )


async def _watch(producer: Producer, task: asyncio.Task[None]) -> None:
    """Recheck cross-worker authority with no session held during polling delays."""
    while True:
        await asyncio.sleep(TRAINING_CANCEL_POLL_SECONDS)
        try:
            async with get_db_context() as db:
                allowed = await TrainingExecutions(db).may_continue(producer)
        except Exception as error:
            logger.warning("training_watch_unavailable", error_type=type(error).__name__)
            allowed = False
        if not allowed:
            task.cancel()
            return


async def _finish(
    producer: Producer,
    tracker: TrackingContext,
    facts: InvocationFacts,
    started: datetime,
    purpose: str,
    outcome: ExecutionOutcome,
    watcher: asyncio.Task[None],
) -> None:
    """Join the observer and native accounting before releasing durable capacity."""
    watcher.cancel()
    await asyncio.gather(watcher, return_exceptions=True)
    # The committed send mark, not a local variable across an await, decides whether a call may have left.
    async with get_db_context() as db:
        execution = await db.get(TrainingExecution, producer.id)
        if execution is None:
            raise RuntimeError("training_execution_missing")
        dispatched = execution.dispatched_at is not None
    if not dispatched:
        outcome = "not_sent"
    usage: UsageState = "unavailable" if dispatched else "not_sent"
    try:
        await tracker.commit(strict=True)
        if facts.usage_known:
            usage = "available"
    except Exception as error:
        usage = "pending" if facts.usage_known else usage
        logger.error(
            "training_usage_unsettled", run_id=producer.run_id, error_type=type(error).__name__
        )
    available = False
    if dispatched:
        try:
            available = await file_decision(
                user_id=producer.owner,
                run_id=producer.run_id,
                started_at=started,
                purpose=purpose,
                feature=producer.feature,
                outcome=outcome,
            )
        except Exception as error:
            logger.error(
                "training_decision_unavailable",
                run_id=producer.run_id,
                error_type=type(error).__name__,
            )
    async with get_db_context() as db:
        await TrainingExecutions(db).close(
            producer,
            outcome=outcome,
            usage_state=usage,
            decision_available=available,
            failure_code=facts.failure_code,
        )
    TrackingContext.cleanup_run_records(producer.run_id)


async def _run(
    producer: Producer,
    purpose: str,
    language: str,
    snapshot: LLMAgentConfig,
    entered: asyncio.Event,
) -> None:
    """A stopped or cancelled invocation is joined before its native bills are finalized."""
    entered.set()
    started = datetime.now(UTC)
    facts = InvocationFacts()
    outcome: ExecutionOutcome = "not_sent"
    task = asyncio.current_task()
    if task is None:
        raise RuntimeError("training_producer_missing")
    async with TrackingContext(
        producer.run_id, producer.owner, producer.run_id, None, auto_commit=False
    ) as tracker:
        watcher = asyncio.create_task(_watch(producer, task), name="training_watch")
        try:
            answer = await invoke(
                producer, tracker, facts, language, purpose, snapshot, user_id=producer.owner
            )
            outcome = await _complete_answer(producer, answer, language, facts)
        except asyncio.CancelledError:
            outcome = "cancelled"
        except UsageLimitExceededError:
            outcome, facts.failure_code = "not_sent", "training_quota_refused"
        except InvocationRefused as error:
            outcome, facts.failure_code = "failed", error.code
        except BaseAPIException:
            outcome, facts.failure_code = "revoked", "training_authority_refused"
        except Exception as error:
            outcome = "failed"
            facts.failure_code = "training_provider_failure"
            logger.warning(
                "training_model_refused", run_id=producer.run_id, error_type=type(error).__name__
            )
        finally:
            await finish_owned_task(
                asyncio.create_task(
                    _finish(producer, tracker, facts, started, purpose, outcome, watcher),
                    name="training_finalize",
                )
            )


async def _complete_answer(
    producer: Producer,
    answer: TrainingAnswer,
    language: str,
    facts: InvocationFacts,
) -> ExecutionOutcome:
    """Recheck authority before public lookup, then acknowledge only the explicit result."""
    result: ActorReply | Feedback | LanguageAnswer | ResearchResult
    if isinstance(answer, SearchIntent):
        async with get_db_context() as db:
            allowed = await TrainingExecutions(db).may_continue(producer)
        if not allowed:
            return "revoked"
        result = await search_public(
            answer, owner=producer.owner, language=language, run_id=producer.run_id
        )
    else:
        result = answer
    async with get_db_context() as db:
        service = TrainingExecutions(db)
        # A partner's reply is an actor reply too: the language door comes first.
        if isinstance(result, LANGUAGE_ANSWERS):
            published = await service.publish_language(
                producer, result, omitted=facts.omitted_turns
            )
        elif isinstance(result, ActorReply):
            published = await service.publish_actor(producer, result, omitted=facts.omitted_turns)
        elif isinstance(result, ResearchResult):
            published = await service.publish_research(producer, result)
        else:
            published = await service.publish_feedback(
                producer, result, omitted=facts.omitted_turns
            )
    if not published:
        return "revoked"
    if isinstance(result, ResearchResult) and result.status == "unavailable":
        facts.failure_code = "training_research_unavailable"
        return "failed"
    return "answered"


async def drain_training_producers() -> None:
    """Join model cancellation and accounting before the owning loop's clients close."""
    tasks = tuple(_producers)
    for task in tasks:
        task.cancel()
    if tasks:
        await asyncio.gather(*tasks, return_exceptions=True)
