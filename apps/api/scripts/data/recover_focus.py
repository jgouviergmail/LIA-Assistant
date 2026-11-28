"""Inspect Focus capacity debt, or close an exact worker boot proven stopped."""

import argparse
import asyncio
from uuid import UUID

import structlog

from src.infrastructure.observability import logging_bootstrap as _logging_bootstrap  # noqa: F401

# isort: split

from sqlalchemy import select

from src.domains.account_export.gateway import SavedAccountExports
from src.domains.focus.attempt_models import FocusExecution
from src.domains.focus.recovery import close_stopped_worker
from src.infrastructure.account_exports import configure_account_exports
from src.infrastructure.database.registry import import_all_models
from src.infrastructure.database.session import close_db, get_db_context

logger = structlog.get_logger(__name__)


async def _run(command: str, worker: UUID, attested: UUID | None) -> int:
    """No HTTP, model call, replay or age inference; this loop owns its SQL pool."""
    previous_exports = configure_account_exports(SavedAccountExports())
    try:
        import_all_models()
        async with get_db_context() as db:
            if command == "close" and attested is not None:
                count = await close_stopped_worker(db, worker, attested)
                logger.info("focus_stopped_worker_closed", worker_id=str(worker), count=count)
            else:
                rows = (
                    await db.scalars(
                        select(FocusExecution).where(
                            FocusExecution.worker_boot_id == worker,
                            FocusExecution.closed_at.is_(None),
                        )
                    )
                ).all()
                for row in rows:
                    logger.info(
                        "focus_unclosed_execution",
                        execution_id=str(row.id),
                        worker_id=str(worker),
                        dispatched=row.dispatched_at is not None,
                    )
        return 0
    except Exception as exc:
        logger.error("focus_recovery_failed", error_type=type(exc).__name__)
        return 1
    finally:
        configure_account_exports(previous_exports)
        await close_db()


def main(argv: list[str] | None = None) -> int:
    """Refuse a missing or mismatched attestation before opening a connection."""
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
