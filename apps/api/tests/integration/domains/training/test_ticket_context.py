"""Only a previewed native ticket may enter fiction; native edits withdraw its copy."""

from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.exceptions import BaseAPIException
from src.domains.training.models import TrainingPayload
from src.domains.training.schemas import CreateAttempt, Preparation, SourceSelection
from src.domains.training.service import TrainingService
from src.domains.users.models import User
from src.domains.workboard.models import WorkboardTicket
from src.domains.workboard.schemas import TicketUpdate
from src.domains.workboard.service import WorkboardService
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration


async def test_native_ticket_edit_withdraws_the_selected_copy_in_the_same_transaction(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "theatre_enabled", True)
    monkeypatch.setattr(settings, "workboard_enabled", True)
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        ticket = WorkboardTicket(
            owner_user_id=owner, title="Fictional request", description="Explicit selected facts"
        )
        db.add(ticket)
        await db.commit()
        service = TrainingService(db)
        preview = await service.ticket_preview(owner, ticket.id)
        grant = await service.grant(owner)
        command = CreateAttempt(
            command_id=uuid4(),
            resource_id=grant.resource_id,
            grant=grant.grant,
            preparation=Preparation(title="Practice", goal="Decline politely"),
            source=SourceSelection(ticket_id=ticket.id, digest=preview.digest),
        )
        await service.create(owner, command)
        await db.commit()
        view = await service.read(owner, grant.resource_id)
        assert view.source is not None and view.source.text == preview.text
        actor = await db.get(User, owner)
        assert actor is not None
        await WorkboardService(db).update(
            actor, ticket.id, TicketUpdate(description="Changed facts")
        )
        assert await db.get(TrainingPayload, grant.resource_id, populate_existing=True) is None
        await db.rollback()
        assert (await service.read(owner, grant.resource_id)).source == preview
        await WorkboardService(db).update(
            actor, ticket.id, TicketUpdate(description="Changed facts")
        )
        await db.commit()
        with pytest.raises(BaseAPIException) as error:
            await service.read(owner, grant.resource_id)
        assert error.value.status_code == 410
        assert (await service.create(owner, command)).replayed


async def test_changed_preview_and_stranger_ticket_are_refused_before_creation(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "theatre_enabled", True)
    monkeypatch.setattr(settings, "workboard_enabled", True)
    owner = await commit_owner(async_engine, committed_user_ids)
    stranger = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        ticket = WorkboardTicket(owner_user_id=owner, title="Original")
        db.add(ticket)
        await db.commit()
        service = TrainingService(db)
        with pytest.raises(BaseAPIException) as error:
            await service.ticket_preview(stranger, ticket.id)
        assert error.value.status_code == 404
        preview = await service.ticket_preview(owner, ticket.id)
        grant = await service.grant(owner)
        ticket.title = "Changed since preview"
        await db.commit()
        with pytest.raises(BaseAPIException) as error:
            await service.create(
                owner,
                CreateAttempt(
                    command_id=uuid4(),
                    resource_id=grant.resource_id,
                    grant=grant.grant,
                    preparation=Preparation(title="Private", goal="Prepare"),
                    source=SourceSelection(ticket_id=ticket.id, digest=preview.digest),
                ),
            )
        assert error.value.status_code == 409
