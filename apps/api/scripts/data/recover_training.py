"""Inspect training capacity debt, or close an exact worker boot proven stopped."""

import argparse
import asyncio
from uuid import UUID

import structlog

from src.infrastructure.observability import logging_bootstrap as _logging_bootstrap  # noqa: F401

# isort: split

from sqlalchemy import select

from src.domains.training.execution_models import TrainingExecution
from src.domains.training.recovery import close_stopped_worker
from src.infrastructure.database.registry import import_all_models
from src.infrastructure.database.session import close_db, get_db_context

logger = structlog.get_logger(__name__)


async def _run(command: str, worker: UUID, attested: UUID | None) -> int:
    """No provider call or replay; the command owns and closes its database pool."""
    try:
        import_all_models()
        async with get_db_context() as db:
            if command == "close" and attested is not None:
                count = await close_stopped_worker(db, worker, attested)
                logger.info("training_stopped_worker_closed", worker_id=str(worker), count=count)
            else:
                rows = (
                    await db.scalars(
                        select(TrainingExecution)
                        .where(
                            TrainingExecution.worker_boot_id == worker,
                            TrainingExecution.closed_at.is_(None),
                        )
                        .order_by(TrainingExecution.id)
                    )
                ).all()
                for row in rows:
                    logger.info(
                        "training_unclosed_execution",
                        execution_id=str(row.id),
                        worker_id=str(worker),
                        dispatched=row.dispatched_at is not None,
                    )
        return 0
    except Exception as error:
        logger.error("training_recovery_failed", error_type=type(error).__name__)
        return 1
    finally:
        await close_db()


def main(argv: list[str] | None = None) -> int:
    """Refuse a missing or mismatched attestation before opening a database connection."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("inspect", "close"))
    parser.add_argument("--worker", type=UUID, required=True)
    parser.add_argument("--confirm-worker-stopped", type=UUID)
    args = parser.parse_args(argv)
    if args.command == "close" and args.confirm_worker_stopped != args.worker:
        parser.error("close requires --confirm-worker-stopped equal to --worker")
    if args.command == "inspect" and args.confirm_worker_stopped is not None:
        parser.error("inspect accepts no stop attestation")
    return asyncio.run(_run(args.command, args.worker, args.confirm_worker_stopped))


if __name__ == "__main__":
    raise SystemExit(main())
