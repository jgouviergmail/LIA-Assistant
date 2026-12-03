"""Native accounting callback that distinguishes a final answer from incomplete usage."""

from uuid import UUID

from langchain_core.messages import BaseMessage
from langchain_core.outputs import LLMResult

from src.infrastructure.observability.callbacks import TokenTrackingCallback
from src.infrastructure.observability.token_extractor import TokenExtractor


class ReceiptTrackingCallback(TokenTrackingCallback):
    """Use native usage extraction and tariffs; never mistake an error observation for an invoice."""

    completed: bool = False
    started: bool = False

    async def on_chat_model_start(
        self,
        serialized: dict[str, object],
        messages: list[list[BaseMessage]],
        *,
        run_id: UUID,
        parent_run_id: UUID | None = None,
        tags: list[str] | None = None,
        metadata: dict[str, object] | None = None,
        **kwargs: object,
    ) -> None:
        """Record that the model boundary was reached, after the innermost quota gate."""
        self.started = True
        await super().on_chat_model_start(
            serialized,
            messages,
            run_id=run_id,
            parent_run_id=parent_run_id,
            tags=tags,
            metadata=metadata,
            **kwargs,
        )

    async def on_llm_end(
        self,
        response: LLMResult,
        *,
        run_id: UUID,
        parent_run_id: UUID | None = None,
        tags: list[str] | None = None,
        **kwargs: object,
    ) -> None:
        """A returned response is final, even when subsequent output validation refuses it."""
        await super().on_llm_end(
            response, run_id=run_id, parent_run_id=parent_run_id, tags=tags, **kwargs
        )
        self.completed = True

    async def on_llm_error(self, error: BaseException, *, run_id: UUID, **kwargs: object) -> None:
        """Record only observed usage; an unknown bill never becomes a synthetic zero bill."""
        partial = kwargs.get("response")
        final = TokenExtractor.extract_error(error)
        observed = TokenExtractor.extract(partial) if isinstance(partial, LLMResult) else None
        if final is not None or observed is not None:
            await super().on_llm_error(error, run_id=run_id, **kwargs)
            self.completed = final is not None
