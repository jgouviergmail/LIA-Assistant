"""Durable native draft adoption, with no transaction spanning the provider call."""

from uuid import UUID, uuid4

from sqlalchemy import delete, update

from src.domains.shared.training_mail import MailAdoptionOutcome, install_training_mail
from src.domains.training.errors import refuse
from src.domains.training.mail_handoffs import handoff_owned, readable_mail_content
from src.domains.training.mail_models import TrainingMailHandoff, TrainingMailPayload
from src.domains.training.repository import database_now
from src.infrastructure.account_exports import get_account_exports
from src.infrastructure.database.session import get_db_context


class NativeTrainingMail:
    """Claim once; a lost or cancelled native write can never acquire a second claim."""

    async def claim(self, owner: UUID, identity: UUID, submission: UUID) -> UUID:
        """Check current source authority immediately before committing native adoption."""
        if submission != identity:
            refuse("training_mail_identity_conflict", 422)
        async with get_db_context() as db:
            row = await handoff_owned(db, owner, identity)
            if row.state != "ready":
                refuse("training_mail_already_submitted")
            # This acquires the source/account fences in their canonical order.
            await readable_mail_content(db, owner, row)
            row = await handoff_owned(db, owner, identity)
            if row.state != "ready":
                refuse("training_mail_already_submitted")
            token = uuid4()
            row.state = "running"
            row.claim_token = token
            row.updated_at = await database_now(db)
            await get_account_exports().invalidate(db, owner)
            if row.expires_at <= await database_now(db):
                refuse("training_expired", 410)
        return token

    async def settle(
        self,
        owner: UUID,
        identity: UUID,
        token: UUID,
        outcome: MailAdoptionOutcome,
        draft_id: str | None = None,
    ) -> None:
        """A source erased during the native write cannot erase or restart that write."""
        if outcome == "saved" and not draft_id:
            raise ValueError("acknowledged adoption requires a provider draft identity")
        async with get_db_context() as db:
            accepted = await db.scalar(
                update(TrainingMailHandoff)
                .where(
                    TrainingMailHandoff.id == identity,
                    TrainingMailHandoff.user_id == owner,
                    TrainingMailHandoff.state == "running",
                    TrainingMailHandoff.claim_token == token,
                )
                .values(
                    state="ready" if outcome == "refused" else outcome,
                    draft_id=draft_id if outcome == "saved" else None,
                    updated_at=await database_now(db),
                )
                .returning(TrainingMailHandoff.id)
            )
            if accepted is not None and outcome != "refused":
                await db.execute(
                    delete(TrainingMailPayload).where(TrainingMailPayload.id == identity)
                )


install_training_mail(NativeTrainingMail())
