"""Owner-scoped selected-text handoffs; reading never saves or sends a message."""

import hashlib
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import TRAINING_GOAL_MAX_CHARS
from src.core.security.authorization import check_resource_ownership_by_user_id
from src.core.security.utils import decrypt_data, encrypt_data
from src.core.training import TrainingFeature
from src.domains.training import commands
from src.domains.training.errors import refuse
from src.domains.training.grants import fingerprint
from src.domains.training.language_quarter import eligible_dialogue
from src.domains.training.mail_models import HandoffSource, TrainingMailHandoff, TrainingMailPayload
from src.domains.training.mail_schemas import CreateMailHandoff, MailHandoffView
from src.domains.training.repository import database_now, lock_owner
from src.domains.training.saved_repository import SavedOutcomeRepository
from src.domains.training.schemas import CommandResult
from src.domains.training.service import TrainingService


async def handoff_owned(db: AsyncSession, owner: UUID, identity: UUID) -> TrainingMailHandoff:
    """Private lookups do not reveal another account's composition identity."""
    row = await db.scalar(
        select(TrainingMailHandoff)
        .where(TrainingMailHandoff.id == identity, TrainingMailHandoff.user_id == owner)
        .execution_options(populate_existing=True)
    )
    check_resource_ownership_by_user_id(row, owner, "training_mail_handoff", hide_existence=True)
    if row is None:
        refuse("training_unavailable", 404)
    return row


def _require_phrase(request: CreateMailHandoff, eligible: set[UUID]) -> None:
    """A Language handoff originates from one selected phrase and accepts only a short plain edit."""
    if (
        request.selection_id not in eligible
        or request.html
        or len(request.body) > TRAINING_GOAL_MAX_CHARS
    ):
        refuse("training_saved_quote_invalid", 422)


async def check_mail_source(
    db: AsyncSession,
    owner: UUID,
    kind: HandoffSource,
    identity: UUID,
    revision: int,
    *,
    selection: CreateMailHandoff | None = None,
) -> datetime | None:
    """Read the same source authority as the rehearsal; a saved selection is independent."""
    if kind == "saved":
        await lock_owner(db, owner)
        retained = await SavedOutcomeRepository(db).owned(owner, identity)
        if retained.revision != revision:
            refuse("training_revision_conflict")
        return None
    source = await TrainingService(db).read(owner, identity)
    if source.revision != revision or source.phase not in {"review", "closed"}:
        refuse("training_revision_conflict")
    if selection and source.feature == TrainingFeature.LANGUAGE:
        _require_phrase(
            selection, {item.id for item in eligible_dialogue(source.evidence) if item.can_quote}
        )
    return source.expires_at


async def readable_mail_content(
    db: AsyncSession, owner: UUID, row: TrainingMailHandoff
) -> tuple[str, str | None]:
    """A source check and a post-check deadline both precede decryption."""
    await check_mail_source(db, owner, row.source_kind, row.source_id, row.source_revision)
    if row.expires_at <= await database_now(db):
        refuse("training_expired", 410)
    payload = await db.scalar(
        select(TrainingMailPayload).where(
            TrainingMailPayload.id == row.id, TrainingMailPayload.user_id == owner
        )
    )
    if payload is None:
        refuse("training_source_unavailable", 410)
    html = decrypt_data(payload.html_encrypted) if payload.html_encrypted else None
    return decrypt_data(payload.body_encrypted), html


class TrainingMailHandoffs:
    """Short caller-owned transactions only; no model, provider, or automatic adoption."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def create(self, owner: UUID, request: CreateMailHandoff) -> CommandResult:
        """File exactly the selected edited preview under one opaque composition identity."""
        # Plain previews keep their previous command fingerprint.
        digest = fingerprint(
            "mail_handoff", request.source_id, request.model_dump_json(exclude_none=True)
        )
        old = await commands.replay(self.db, owner, request.command_id, digest)
        if old is not None:
            return old
        deadline = await check_mail_source(
            self.db,
            owner,
            request.source_kind,
            request.source_id,
            request.revision,
            selection=request,
        )
        old = await commands.replay(self.db, owner, request.command_id, digest)
        if old is not None:
            return old
        now = await database_now(self.db)
        count = await self.db.scalar(
            select(func.count())
            .select_from(TrainingMailHandoff)
            .where(
                TrainingMailHandoff.user_id == owner,
                TrainingMailHandoff.expires_at > now,
                TrainingMailHandoff.state == "ready",
            )
        )
        if (count or 0) >= settings.training_mail_handoffs_max:
            refuse("training_mail_limit", 422)
        now = await database_now(self.db)
        expires = now + timedelta(seconds=settings.training_mail_handoff_seconds)
        if deadline is not None:
            expires = min(expires, deadline)
        if expires <= now:
            refuse("training_expired", 410)
        identity = uuid4()
        self.db.add(
            TrainingMailHandoff(
                id=identity,
                user_id=owner,
                source_kind=request.source_kind,
                source_id=request.source_id,
                source_revision=request.revision,
                text_digest=hashlib.sha256(request.body.encode()).hexdigest(),
                expires_at=expires,
                state="ready",
                created_at=now,
                updated_at=now,
            )
        )
        await self.db.flush()
        self.db.add(
            TrainingMailPayload(
                id=identity,
                user_id=owner,
                body_encrypted=encrypt_data(request.body),
                html_encrypted=encrypt_data(request.html) if request.html else None,
                created_at=now,
                updated_at=now,
            )
        )
        return await commands.record(
            self.db, owner, request.command_id, identity, "mail_handoff", digest, 1, now
        )

    async def read(self, owner: UUID, identity: UUID) -> MailHandoffView:
        """Redeem repeatedly into the same local composition; submission states carry no words."""
        row = await handoff_owned(self.db, owner, identity)
        body: str | None = None
        html: str | None = None
        if row.state == "ready":
            body, html = await readable_mail_content(self.db, owner, row)
        else:
            await lock_owner(self.db, owner)
        row = await handoff_owned(self.db, owner, identity)
        if row.state != "ready":
            body = html = None
        return MailHandoffView(
            id=row.id,
            state=row.state,
            body=body,
            html=html,
            expires_at=row.expires_at,
            server_now=await database_now(self.db),
            draft_id=row.draft_id,
        )
