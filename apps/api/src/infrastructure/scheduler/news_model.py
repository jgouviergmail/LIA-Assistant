"""One native model invocation per durable News call, with its own immutable accounting receipt."""

import asyncio
from time import monotonic
from typing import NoReturn

import httpx
import structlog
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig

from src.core.exceptions import UsageLimitExceededError
from src.core.llm_agent_config import LLMAgentConfig
from src.core.llm_config_helper import llm_call_timeout_seconds
from src.domains.chat.service import TrackingContext
from src.domains.chat.tracking_persistence import freeze_usage
from src.domains.news.ai.schemas import (
    FACT_ASSISTS,
    NewsAIAnswer,
    NewsAssistKind,
    NewsAssistSnapshot,
)
from src.domains.news.ai.validation import NewsAnswerRefused, validate_news_answer
from src.domains.news.call_clock import unit_slot
from src.domains.news.consultations import NEWS_ARTICLE_SECTION, news_read_surface, news_run_id
from src.domains.news.factcheck.schemas import NewsClaimsAnswer, NewsFactCheckAnswer
from src.domains.news.factcheck.settlement import admit_claims, settle_fact_check
from src.domains.news.job_state import NewsCallPermit, NewsUnit
from src.domains.news.retries import (
    NewsCallCancelledBeforeStart,
    NewsCallNotSent,
    NewsProviderBackpressure,
)
from src.domains.news.runner import NewsCallResult
from src.domains.news.translation.schemas import TranslatedUnit
from src.domains.news.translation.validation import NewsTranslationRefused, validate_unit
from src.domains.shared.consultation_sink import consultation_collector
from src.domains.shared.consultation_surfaces import record_surface_consultations
from src.infrastructure.llm.factory import get_llm
from src.infrastructure.llm.receipt_tracking import ReceiptTrackingCallback
from src.infrastructure.llm.single_attempt import single_async_attempt
from src.infrastructure.llm.structured_output import get_structured_output
from src.infrastructure.llm.structured_output_errors import provider_refused, provider_status
from src.infrastructure.utils.request_outcome import error_chain

logger = structlog.get_logger(__name__)


async def _fact_answer(
    llm: BaseChatModel,
    messages: list[BaseMessage],
    snapshot: NewsAssistSnapshot,
    config: LLMAgentConfig,
    invocation: RunnableConfig,
    permit: NewsCallPermit,
    slot: str,
) -> str:
    """One act of a fact-check: its own answer, held by the code to its own evidence.

    Args:
        llm: The slot's model, bounded to one attempt.
        messages: The act's instruction and its untrusted words.
        snapshot: The act's frozen inputs.
        config: The frozen slot configuration.
        invocation: Callbacks and metadata of the call.
        permit: Whose call this is.
        slot: The slot the act runs on.

    Returns:
        What the code admitted, serialized: the claims kept, or the settled verdicts.

    Raises:
        NewsCallNotSent: A verdict act carries no claims: nothing is sent.
    """
    language = snapshot.evidence.language
    if snapshot.action == NewsAssistKind.CLAIMS:
        listed = await get_structured_output(
            llm,
            messages,
            NewsClaimsAnswer,
            provider=config.provider,
            node_name=slot,
            config=invocation,
            user_id=permit.user_id,
        )
        blocks = snapshot.evidence.documents[0].blocks
        return admit_claims(listed, blocks, language=language).model_dump_json()
    if snapshot.fact is None:
        raise NewsCallNotSent("news_operation_unavailable")
    verdicts = await get_structured_output(
        llm,
        messages,
        NewsFactCheckAnswer,
        provider=config.provider,
        node_name=slot,
        config=invocation,
        user_id=permit.user_id,
    )
    return settle_fact_check(verdicts, snapshot.fact, language=language).model_dump_json()


async def _answer(
    llm: BaseChatModel,
    unit: NewsUnit,
    config: LLMAgentConfig,
    invocation: RunnableConfig,
    permit: NewsCallPermit,
    slot: str,
) -> str:
    """Use exactly one native structured door and its operation-specific evidence validator."""
    messages = [SystemMessage(unit.system), HumanMessage(unit.user)]
    if unit.assist is not None and unit.assist.action in FACT_ASSISTS:
        return await _fact_answer(llm, messages, unit.assist, config, invocation, permit, slot)
    if unit.assist is not None:
        answer = await get_structured_output(
            llm,
            messages,
            NewsAIAnswer,
            provider=config.provider,
            node_name=slot,
            config=invocation,
            user_id=permit.user_id,
        )
        admitted = await validate_news_answer(answer, unit.assist)
        return admitted.answer.model_dump_json()
    if unit.translation is None:
        raise NewsCallNotSent("news_operation_unavailable")
    translated = await get_structured_output(
        llm,
        messages,
        TranslatedUnit,
        provider=config.provider,
        node_name=slot,
        config=invocation,
        user_id=permit.user_id,
    )
    return await validate_unit(unit.translation, translated)


def _retry_after(error: BaseException) -> str | None:
    """Read the header from a native SDK response without copying provider-specific policy."""
    for link in error_chain(error):
        response = getattr(link, "response", None)
        if isinstance(response, httpx.Response):
            value: str | None = response.headers.get("Retry-After")
            return value
    return None


def _without_invoice(failure: BaseException | None, *, started: bool) -> NoReturn:
    """Only a proved refusal releases the reservation; a retry hint is not such proof.

    A cancellation that lands before the call started proves as much (nothing left), but it
    is no refusal: it is named, so the runner gives the work back and stays cancelled.
    """
    if not started and isinstance(failure, asyncio.CancelledError):
        raise NewsCallCancelledBeforeStart from failure
    if not started and failure is not None:
        raise NewsCallNotSent("news_local_preflight_refused") from failure
    status = provider_status(failure) if failure is not None else None
    if status == 429 and failure is not None:
        raise NewsProviderBackpressure(_retry_after(failure)) from failure
    if isinstance(failure, UsageLimitExceededError):
        raise NewsCallNotSent("news_generation_refused") from failure
    if failure is not None:
        if status is not None and 400 <= status < 500 and provider_refused(failure):
            raise NewsCallNotSent("news_generation_refused") from failure
        raise failure
    raise RuntimeError("news_provider_usage_missing")


async def invoke_news_model(
    permit: NewsCallPermit, unit: NewsUnit, config: LLMAgentConfig
) -> NewsCallResult:
    """Call the slot frozen by admission; preserve paid validation failures and partial invoices.

    No database session lives here. The runner persists the returned immutable usage
    with the result, then applies the native ledger independently. A missing invoice
    leaves an unknown hold; it never invents usage or publishes an unaccounted success.
    """
    if unit.translation is None and unit.assist is None:
        raise NewsCallNotSent("news_operation_unavailable")
    slot = unit_slot(unit)
    run_id = news_run_id(permit.job_id)
    tracker = TrackingContext(
        run_id, permit.user_id, "news", None, auto_commit=False, publish_run_records=False
    )
    callback = ReceiptTrackingCallback(tracker, run_id)
    invocation: RunnableConfig = {
        "callbacks": [callback],
        "metadata": {"user_id": str(permit.user_id), "llm_type": slot},
    }
    try:
        llm = get_llm(slot, config_override=config)
    except Exception as error:
        raise NewsCallNotSent("news_slot_unavailable") from error
    output: str | None = None
    failure: BaseException | None = None
    started = monotonic()
    async with consultation_collector(run_id):
        try:
            async with single_async_attempt(llm) as bounded:
                async with asyncio.timeout(llm_call_timeout_seconds(slot, snapshot=config)):
                    output = await _answer(bounded, unit, config, invocation, permit, slot)
        except (Exception, asyncio.CancelledError) as error:
            failure = error
        finally:
            if callback.started:
                record_surface_consultations(
                    surface=news_read_surface(permit.work_class),
                    user_id=permit.user_id,
                    opened=(NEWS_ARTICLE_SECTION,),
                    run_id=run_id,
                    duration_ms=int((monotonic() - started) * 1000),
                )
    batch = freeze_usage(tracker)
    if batch.nodes:
        if output is None:
            # Billed, and nothing to show: say which rule refused it, by its code alone.
            logger.info(
                "news_paid_answer_unusable",
                slot=slot,
                job_id=str(permit.job_id),
                error_type=type(failure).__name__,
                refusal=(
                    failure.code
                    if isinstance(failure, NewsAnswerRefused | NewsTranslationRefused)
                    else None
                ),
            )
        return NewsCallResult(
            batch,
            output,
            usage_complete=callback.completed,
            cancelled=isinstance(failure, asyncio.CancelledError),
        )
    _without_invoice(failure, started=callback.started)
