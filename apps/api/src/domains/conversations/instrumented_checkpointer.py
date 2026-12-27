"""
Instrumented checkpointer wrapper for LangGraph state persistence with observability.

Wraps AsyncPostgresSaver to add Prometheus metrics tracking for checkpoint operations
without altering LangGraph's checkpoint semantics (state layout, SQL, serde).

This enables monitoring of:
- Checkpoint save/load duration (detect slow database writes/reads)
- Checkpoint payload sizes (detect conversation bloat)
- Checkpoint operation errors (database connectivity issues)
- Operation success/failure rates by type (save/load)
- Error categorization (``CheckpointErrorType``: the store's failures, and the two
  fences that refuse a write with no authority — ``CheckpointOperationsFailing``
  reads the first kind only)

The wrapper is transparent to LangGraph - it passes through all method calls
while capturing metrics on the critical paths (aget_tuple, aput). Instrumenting
aget_tuple (not the aget convenience helper) matters: the LangGraph runtime
loads checkpoints exclusively through aget_tuple, and BaseCheckpointSaver.aget
itself delegates to aget_tuple, so both entry points are covered.

On an `AsyncConnectionPool` the saver's reads run concurrently: the library takes
its instance lock only around a single shared connection since
langgraph-checkpoint-postgres 3.2.1 (upstream issue langchain-ai/langgraph#7259).
LIA overrode the private `_cursor()` for that until the fix shipped — see ADR-111;
`tests/unit/domains/conversations/test_checkpointer_pool.py` holds the behaviour.

Phase 3.3 Metrics Added:
- checkpoint_operations_total{operation, status} - Counter for all operations
- checkpoint_errors_total{error_type, operation} - Counter for errors with categorization
"""

import pickle
import time
from typing import Literal, get_args

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import (
    ChannelVersions,
    Checkpoint,
    CheckpointMetadata,
    CheckpointTuple,
)
from psycopg import OperationalError
from psycopg.errors import InsufficientPrivilege

from src.core.conversation_execution import ExecutionRevoked
from src.domains.conversations.runtime_checkpointer import RuntimeAsyncPostgresSaver
from src.domains.conversations.runtime_persistence import RetiredConversationRuntime
from src.infrastructure.database.errors import classify_database_error, database_error_fields
from src.infrastructure.observability.logging import get_logger
from src.infrastructure.observability.metrics_agents import (
    checkpoint_errors_total,
    checkpoint_load_duration_seconds,
    checkpoint_operations_total,
    checkpoint_save_duration_seconds,
    checkpoint_size_bytes,
)
from src.infrastructure.observability.series_at_zero import export_at_zero

logger = get_logger(__name__)

#: Why a checkpoint operation failed. The first two are FENCES, not failures of
#: the store: a write refused because its discussion was reset or deleted
#: meanwhile, and a write refused because its run lost its authority (ADR-378).
#: ``CheckpointOperationsFailing`` reads every other value.
CheckpointErrorType = Literal[
    "retired_runtime",
    "execution_revoked",
    "timeout",
    "permission",
    "db_connection",
    "serialization",
    "deserialization",
    "unknown",
]
#: The operations the saver instruments.
CheckpointOperation = Literal["save", "load"]


def export_error_series() -> None:
    """Export every (error type, operation) series at zero.

    CheckpointOperationsFailing reads the first failure after a restart (ADR-119).
    """
    export_at_zero(
        checkpoint_errors_total,
        error_type=get_args(CheckpointErrorType),
        operation=get_args(CheckpointOperation),
    )


export_error_series()


def _checkpoint_error_type(error: Exception, *, loading: bool) -> CheckpointErrorType:
    """Classify facts and types; private exception wording is never a verdict."""
    if isinstance(error, RetiredConversationRuntime):
        return "retired_runtime"
    if isinstance(error, ExecutionRevoked):
        return "execution_revoked"
    database_kind = classify_database_error(error)
    if isinstance(error, TimeoutError) or database_kind == "timeout":
        return "timeout"
    if isinstance(error, (PermissionError, InsufficientPrivilege)):
        return "permission"
    if (
        isinstance(error, (ConnectionError, OperationalError))
        or database_kind == "connection_error"
    ):
        return "db_connection"
    if isinstance(error, pickle.PickleError):
        return "deserialization" if loading else "serialization"
    return "unknown"


class InstrumentedAsyncPostgresSaver(RuntimeAsyncPostgresSaver):
    """
    Instrumented wrapper around LangGraph's AsyncPostgresSaver.

    Tracks Prometheus metrics for checkpoint operations while preserving
    all AsyncPostgresSaver functionality and behavior.

    Metrics tracked (Phase 3.3):
    - checkpoint_save_duration_seconds: Time to save checkpoint (histogram)
    - checkpoint_load_duration_seconds: Time to load checkpoint (histogram)
    - checkpoint_size_bytes: Payload size in bytes (histogram)
    - checkpoint_operations_total: Operation count by type and status (counter)
    - checkpoint_errors_total: Error count by type and operation (counter)

    The wrapper intercepts these critical methods:
    - aput(): Checkpoint save (writes state to PostgreSQL)
    - aget_tuple(): Checkpoint load (reads state from PostgreSQL) — the method
      the LangGraph runtime actually calls; the inherited aget() convenience
      helper delegates here, so it is instrumented transitively

    All other methods (setup, alist, etc.) are passed through unchanged.

    Usage:
        >>> checkpointer = InstrumentedAsyncPostgresSaver(conn=connection)
        >>> await checkpointer.setup()  # Creates checkpoint tables
        >>> graph = build_graph(checkpointer=checkpointer)

    Notes:
        - node_name label extracted from config metadata if available
        - Size calculation uses pickle.dumps() to estimate serialized size
        - Errors are categorized (db_connection/serialization/timeout/permission)
        - All errors are logged AND re-raised (no silent failures)
    """

    async def aput(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        """
        Save checkpoint to PostgreSQL with metrics instrumentation.

        Tracks:
        - Duration of checkpoint save operation
        - Size of checkpoint payload (serialized)

        Args:
            config: RunnableConfig with thread_id, checkpoint_id, etc.
            checkpoint: Checkpoint data to save (state dictionary)
            metadata: Checkpoint metadata (step, source, writes, etc.)
            new_versions: Version tracking for channels

        Returns:
            Updated RunnableConfig with new checkpoint_id

        Metrics:
            - checkpoint_save_duration_seconds{node_name}
            - checkpoint_size_bytes{node_name}
        """
        # Extract node_name from metadata for labeling
        node_name = metadata.get("source", "unknown") if metadata else "unknown"

        # Track save duration
        start_time = time.perf_counter()

        try:
            # Call parent implementation
            result = await super().aput(config, checkpoint, metadata, new_versions)

            # Calculate duration
            duration = time.perf_counter() - start_time
            checkpoint_save_duration_seconds.labels(node_name=node_name).observe(duration)

            # Track successful operation
            checkpoint_operations_total.labels(operation="save", status="success").inc()

            # Estimate checkpoint size (serialized payload)
            try:
                # Serialize checkpoint to estimate size
                serialized = pickle.dumps(checkpoint)
                size_bytes = len(serialized)
                checkpoint_size_bytes.labels(node_name=node_name).observe(size_bytes)

                logger.debug(
                    "checkpoint_saved",
                    node_name=node_name,
                    duration_ms=round(duration * 1000, 2),
                    size_bytes=size_bytes,
                    thread_id=config.get("configurable", {}).get("thread_id"),
                )
            except Exception as e:
                # Size calculation is best-effort, don't fail if it errors
                logger.warning(
                    "checkpoint_size_calculation_failed",
                    node_name=node_name,
                    error_type=type(e).__name__,
                )

            return result

        except Exception as e:
            # Log error but re-raise (don't swallow checkpoint failures)
            duration = time.perf_counter() - start_time

            # Track failed operation and categorize error
            checkpoint_operations_total.labels(operation="save", status="error").inc()

            error_type = _checkpoint_error_type(e, loading=False)

            checkpoint_errors_total.labels(error_type=error_type, operation="save").inc()

            logger.error(
                "checkpoint_save_failed",
                node_name=node_name,
                duration_ms=round(duration * 1000, 2),
                error_type=error_type,
                **database_error_fields(e),
                thread_id=config.get("configurable", {}).get("thread_id"),
                exc_info=True,
            )
            raise

    async def aget_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        """
        Load checkpoint tuple from PostgreSQL with metrics instrumentation.

        This overrides the method the LangGraph runtime uses for every
        checkpoint read (BaseCheckpointSaver.aget also delegates here), so the
        load metrics below cover all load paths. Tracks duration of the load
        operation; size is not tracked on load (already tracked during save).

        Args:
            config: RunnableConfig with thread_id, checkpoint_id to load

        Returns:
            CheckpointTuple with state data, or None if no checkpoint exists

        Metrics:
            - checkpoint_load_duration_seconds{node_name="checkpoint_load"}
        """
        start_time = time.perf_counter()

        try:
            # Call parent implementation
            result = await super().aget_tuple(config)

            # Calculate duration
            duration = time.perf_counter() - start_time

            # Track checkpoint load duration with generic node_name
            checkpoint_load_duration_seconds.labels(node_name="checkpoint_load").observe(duration)

            # Track successful operation
            checkpoint_operations_total.labels(operation="load", status="success").inc()

            logger.debug(
                "checkpoint_loaded",
                duration_ms=round(duration * 1000, 2),
                has_checkpoint=result is not None,
                thread_id=config.get("configurable", {}).get("thread_id"),
            )

            return result

        except Exception as e:
            duration = time.perf_counter() - start_time

            # Track failed operation and categorize error
            checkpoint_operations_total.labels(operation="load", status="error").inc()

            error_type = _checkpoint_error_type(e, loading=True)

            checkpoint_errors_total.labels(error_type=error_type, operation="load").inc()

            logger.error(
                "checkpoint_load_failed",
                duration_ms=round(duration * 1000, 2),
                error_type=error_type,
                **database_error_fields(e),
                thread_id=config.get("configurable", {}).get("thread_id"),
                exc_info=True,
            )
            raise

    # All other methods (setup, alist, aget, etc.) are inherited unchanged from
    # AsyncPostgresSaver. The aget convenience helper delegates to aget_tuple,
    # so it is covered by the instrumentation above without an override.
