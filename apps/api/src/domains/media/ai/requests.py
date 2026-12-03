"""The durable admission door around every Media AI POST, including free cache hits."""

import asyncio
import hashlib
import hmac
import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import structlog
from pydantic import TypeAdapter

from src.core.constants import (
    CAPABILITY_DISABLED_ERROR_CODE,
    TRACKER_COMMIT_CANCELLATION_GRACE_ATTEMPTS,
)
from src.core.exceptions import BaseAPIException, raise_not_found_or_unauthorized
from src.core.llm_usage import LLMUsage
from src.core.security import decrypt_data, encrypt_data
from src.domains.media.ai.errors import (
    MEDIA_AI_CODES,
    MEDIA_AI_FAILED,
    MEDIA_AI_PAUSED,
    MEDIA_AI_QUOTA,
    MEDIA_AI_REQUEST_CONFLICT,
    refuse,
)
from src.domains.media.ai.request_context import (
    Execution,
    RequestOwner,
    request_config,
    request_scope,
)
from src.domains.media.ai.request_identity import request_digest
from src.domains.media.ai.request_models import MediaAIRequest
from src.domains.media.ai.request_repository import MediaRequestRepository
from src.domains.media.ai.request_results import keep_result, read_result
from src.domains.media.ai.request_schemas import (
    MediaOperation,
    MediaResult,
    RequestStatus,
    ResponseOrigin,
    SettledState,
)
from src.domains.media.ai.schemas import AIRequest
from src.infrastructure.async_utils import write_through_cancellation
from src.infrastructure.database.session import get_db_context

logger = structlog.get_logger(__name__)
_OPERATION = TypeAdapter(MediaOperation)


@dataclass(frozen=True, slots=True)
class RequestAdmission:
    """A joiner holds a readable outcome, never the owner's token or configuration."""

    owner: RequestOwner | None
    status: RequestStatus


async def _status(row: MediaAIRequest, *, replayed: bool = True) -> RequestStatus:
    """Project a detached receipt; result storage cannot confer execution authority."""
    result = (
        await read_result(row.user_id, row.request_id, _OPERATION.validate_python(row.feature))
        if row.state == "succeeded"
        else None
    )
    return RequestStatus.model_validate(
        {
            "request_id": row.request_id,
            "operation": row.feature,
            "state": row.state,
            "deadline": row.deadline,
            "result_available": result is not None,
            "result": result,
            "original_usage": row.usage,
            "cost_known": row.cost_known,
            "response_origin": row.response_origin,
            "replayed": replayed,
            "error_code": row.error_code,
        }
    )


def _candidate(
    user_id: UUID,
    request_id: UUID,
    digest: str,
    operation: MediaOperation,
) -> tuple[MediaAIRequest, RequestOwner]:
    """Freeze a prospective owner's effective model configuration, never a replay's."""
    config = request_config(operation)
    token = uuid4()
    run_id = f"media_ai_{uuid4()}"
    deadline = datetime.now(UTC) + timedelta(seconds=config.timeout_seconds)
    row = MediaAIRequest(
        user_id=user_id,
        request_id=request_id,
        owner_token=token,
        run_id=run_id,
        feature=operation,
        request_digest=encrypt_data(digest),
        config_digest=encrypt_data(
            hashlib.sha256(
                json.dumps(
                    {
                        "llm": config.llm.model_dump(mode="json"),
                        "window": config.window,
                        "slot": config.slot,
                        "timeout_seconds": config.timeout_seconds,
                    },
                    sort_keys=True,
                ).encode()
            ).hexdigest()
        ),
        state="admitted",
        deadline=deadline,
    )
    return row, RequestOwner(user_id, request_id, token, run_id, config, deadline)


async def admit_media_request(
    user_id: UUID,
    request_id: UUID,
    digest: str,
    operation: MediaOperation,
) -> RequestAdmission:
    """Commit a claim before external work; a duplicate reads only its original receipt."""
    owner = None
    async with get_db_context() as db:
        repository = MediaRequestRepository(db)
        await repository.expire(user_id, request_id, datetime.now(UTC))
        stored = await repository.read_owned(user_id, request_id)
        if stored is None:
            row, candidate = _candidate(user_id, request_id, digest, operation)
            if await repository.claim(row):
                owner = candidate
            stored = await repository.read_owned(user_id, request_id)
        if stored is None:
            raise_not_found_or_unauthorized("media_ai_request")
        if stored.feature != operation or not hmac.compare_digest(
            decrypt_data(stored.request_digest), digest
        ):
            refuse(MEDIA_AI_REQUEST_CONFLICT)
    # get_db_context commits on exit. Redis is read only after that commit succeeds.
    return RequestAdmission(owner, await _status(stored, replayed=owner is None))


async def read_media_request(user_id: UUID, request_id: UUID) -> RequestStatus:
    """Read only this account's receipt; neither a read nor expiry can appoint an owner."""
    async with get_db_context() as db:
        repository = MediaRequestRepository(db)
        await repository.expire(user_id, request_id, datetime.now(UTC))
        row = await repository.read_owned(user_id, request_id)
        if row is None:
            raise_not_found_or_unauthorized("media_ai_request")
    return await _status(row)


async def settle_media_request(
    owner: RequestOwner,
    outcome: SettledState,
    *,
    cost_known: bool = False,
    usage: LLMUsage | None = None,
    origin: ResponseOrigin | None = None,
    error_code: str | None = None,
) -> bool:
    """Commit a token-conditioned result; a late owner may resolve unknown, never terminal."""
    async with get_db_context() as db:
        settled = await MediaRequestRepository(db).settle(
            owner.user_id,
            owner.request_id,
            owner.token,
            outcome,
            cost_known=cost_known,
            usage=usage,
            origin=origin,
            error_code=error_code,
        )
    return settled


async def stamp_request_facts(owner: RequestOwner, prompt: str, schema: str) -> None:
    """Claim the single dispatch before the paid effect; retain only an encrypted digest."""
    digest = hashlib.sha256((prompt + "\x1f" + schema).encode()).hexdigest()
    async with get_db_context() as db:
        stamped = await MediaRequestRepository(db).stamp_facts(
            owner.user_id,
            owner.request_id,
            owner.token,
            encrypt_data(digest),
        )
    if not stamped:
        refuse(MEDIA_AI_REQUEST_CONFLICT)


def _failure_code(error: BaseException) -> str:
    if isinstance(error, BaseAPIException) and isinstance(error.detail, dict):
        if error.detail.get("error_code") == CAPABILITY_DISABLED_ERROR_CODE:
            return CAPABILITY_DISABLED_ERROR_CODE
        code = error.detail.get("code")
        if isinstance(code, str) and code in MEDIA_AI_CODES:
            return code
    return MEDIA_AI_FAILED


async def _close_failure(execution: Execution, error: BaseException) -> None:
    """Settle a declared refusal or an uncertain effect, preserving cancellation."""
    code = _failure_code(error)
    # The native inner ceiling can refuse a claimed dispatch BEFORE provider contact.
    possible_spend = execution.sent and code not in (MEDIA_AI_QUOTA, MEDIA_AI_PAUSED)
    state: SettledState = (
        "unknown" if possible_spend or not isinstance(error, Exception) else "failed"
    )

    async def close() -> None:
        await settle_media_request(
            execution.owner,
            state,
            usage=execution.usage,
            cost_known=not possible_spend,
            error_code=code,
        )

    cancelled = await write_through_cancellation(
        close, attempts=TRACKER_COMMIT_CANCELLATION_GRACE_ATTEMPTS, label="media_ai_receipt_close"
    )
    if cancelled:
        raise asyncio.CancelledError


async def run_media_request(
    user_id: UUID,
    request: AIRequest,
    operation: MediaOperation,
    work: Callable[[], Awaitable[MediaResult]],
) -> RequestStatus:
    """Execute only after acknowledged admission; never retry the operation on any failure."""
    admission = await admit_media_request(
        user_id, request.request_id, request_digest(operation, request), operation
    )
    owner = admission.owner
    if owner is None:
        return admission.status
    with request_scope(owner) as execution:
        try:
            result = await work()
        except BaseException as error:
            await _close_failure(execution, error)
            raise
        origin: ResponseOrigin = (
            "held" if result.held else ("generated" if execution.sent else "no_model")
        )
        settled = False

        async def finish() -> None:
            nonlocal settled
            settled = await settle_media_request(
                owner,
                "succeeded",
                cost_known=result.usage is not None or not execution.sent,
                usage=result.usage,
                origin=origin,
            )
            if settled:
                await keep_result(user_id, request.request_id, result)

        cancelled = await write_through_cancellation(
            finish,
            attempts=TRACKER_COMMIT_CANCELLATION_GRACE_ATTEMPTS,
            label="media_ai_receipt_finish",
        )
        if cancelled:
            raise asyncio.CancelledError
        status = await read_media_request(user_id, request.request_id)
        # A Redis failure can lose only replay availability: the owner still receives its answer.
        return status.model_copy(
            update={
                "replayed": False,
                "result": result if settled else status.result,
                "result_available": settled or status.result_available,
            }
        )
