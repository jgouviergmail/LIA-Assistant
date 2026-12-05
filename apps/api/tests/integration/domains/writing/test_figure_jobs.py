"""A figure job on the real database: one row of the assists' table, its picture a real file row.

What only PostgreSQL proves: the admission statement and its quota run as written, a figure
holds the account's one awaited request like an assist, the picture is a foreign key whose
removal leaves the receipt, the kind is a constraint, and the usage history lists a figure as
what it is, never as a proposal — with what its image cost, billed on the job's own run.
"""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from PIL import Image
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.constants import WRITING_FIGURE_IMAGE_ROUTE
from src.core.exceptions import BaseAPIException
from src.domains.agents.effects.models import AgentDecision, DecisionOutcome
from src.domains.attachments.models import (
    Attachment,
    AttachmentContentType,
    AttachmentOrigin,
    AttachmentStatus,
)
from src.domains.image_generation import billed_call
from src.domains.image_generation.families import OPENAI_GPT_IMAGE
from src.domains.image_generation.options_cache import ModelOptions
from src.domains.image_generation.pricing_service import ImageGenerationPricingService, ImagePrice
from src.domains.image_generation.providers.base import (
    ImageGenerationClient,
    ImageResult,
    SourceImage,
)
from src.domains.writing.assist_jobs import WritingJobs, assist_run_id
from src.domains.writing.assist_schemas import AssistCommand
from src.domains.writing.assist_usage import read_assist_usage
from src.domains.writing.figure_image import ImagePlan
from src.domains.writing.figure_jobs import FigureJobs
from src.domains.writing.figure_runner import run_writing_figure
from src.domains.writing.figure_schemas import ChartSelection, FigureCommand
from src.domains.writing.models import WritingAssistJob
from src.domains.writing.schemas import CreateDocument
from src.domains.writing.service import WritingService
from src.domains.writing.word_files import new_word
from src.infrastructure.cache.pricing_cache import get_cached_usd_eur_rate
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def _word_authoring(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "writing_enabled", True)
    monkeypatch.setattr(settings, "writing_docx_enabled", True)


async def _word_document(db: AsyncSession, owner: UUID) -> UUID:
    payload, source = new_word(
        CreateDocument(command_id=uuid4(), title="Rapport", format="docx", text="Ventes")
    )
    view = await WritingService(db).create(owner, payload, original=source, origin="create")
    return view.document.id


def _image() -> FigureCommand:
    return FigureCommand(command_id=uuid4(), kind="image", description="Un phare au crépuscule")


def _chart() -> FigureCommand:
    return FigureCommand(
        command_id=uuid4(), kind="chart", selection=ChartSelection(text="janvier 12, février 15")
    )


def _picture(owner: UUID) -> Attachment:
    return Attachment(
        id=uuid4(),
        user_id=owner,
        original_filename="writing_image.png",
        stored_filename=f"{uuid4()}.png",
        mime_type="image/png",
        file_size=128,
        file_path=f"{owner}/{uuid4()}.png",
        content_type=AttachmentContentType.IMAGE,
        origin=AttachmentOrigin.GENERATED_IMAGE,
        title="Un phare au crépuscule",
        status=AttachmentStatus.READY,
        expires_at=datetime.now(UTC) + timedelta(hours=1),
    )


async def test_a_figure_holds_the_accounts_one_request_and_names_its_picture(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        document = await _word_document(db, owner)
        jobs = FigureJobs(db)
        command = _image()
        receipt, ticket = await jobs.admit_figure(
            owner, document, command, cost_micros=40_000, timeout=180
        )
        assert ticket is not None and (receipt.state, receipt.kind) == ("running", "image")
        await db.commit()

    async with AsyncSession(async_engine) as db:
        # The one awaited request of the account: neither another figure nor an assist starts.
        for refused in (
            lambda: FigureJobs(db).admit_figure(
                owner, document, _chart(), cost_micros=1, timeout=1
            ),
            lambda: WritingJobs(db).admit(
                owner,
                document,
                AssistCommand(command_id=uuid4(), expected_revision=1, operation="verify"),
                cost_micros=1,
                timeout=1,
            ),
        ):
            with pytest.raises(BaseAPIException) as busy:
                await refused()
            assert busy.value.detail == {"error_code": "writing_assist_busy"}
            await db.rollback()
        # The same command again: the receipt it already has, and no second generation.
        again, second = await FigureJobs(db).admit_figure(
            owner, document, command, cost_micros=40_000, timeout=180
        )
        assert (again.id, again.state, second) == (receipt.id, "running", None)
        await db.rollback()

    async with AsyncSession(async_engine) as db:
        picture = _picture(owner)
        picture_id = picture.id
        db.add(picture)
        await db.flush()
        assert await FigureJobs(db).running(ticket) is True
        assert await FigureJobs(db).publish_figure(ticket, picture_id) is True
        await db.commit()

    async with AsyncSession(async_engine) as db:
        jobs = FigureJobs(db)
        ready = await jobs.read_figure(owner, document, ticket.job)
        assert ready.state == "ready" and ready.figure is not None
        assert ready.figure.attachment_id == picture_id
        # A figure is no proposal: the assists' own routes neither list nor reach it.
        assert await WritingJobs(db).recent(owner, document) == []
        with pytest.raises(BaseAPIException) as hidden:
            await WritingJobs(db).read(owner, document, ticket.job)
        assert hidden.value.status_code == 404
        usage = await read_assist_usage(db, owner, document, offset=0)
        assert [(item.kind, item.state, item.proposal_id) for item in usage.items] == [
            ("image", "ready", None)
        ]
        # Finished: the account may ask again.
        _, next_ticket = await jobs.admit_figure(
            owner, document, _chart(), cost_micros=1, timeout=1
        )
        assert next_ticket is not None
        await db.rollback()

    async with AsyncSession(async_engine) as db:
        # The file follows its own lifetime: gone, the receipt stays and names no picture.
        await db.execute(delete(Attachment).where(Attachment.id == picture_id))
        await db.commit()
    async with AsyncSession(async_engine) as db:
        kept = await FigureJobs(db).read_figure(owner, document, ticket.job)
        assert (kept.state, kept.figure) == ("ready", None)


async def test_only_the_owners_word_document_takes_a_figure(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    stranger = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        word = await _word_document(db, owner)
        text = (
            await WritingService(db).create(
                owner, CreateDocument(command_id=uuid4(), title="Note", format="md", text="12")
            )
        ).document.id
        await db.commit()

    async with AsyncSession(async_engine) as db:
        with pytest.raises(BaseAPIException) as refused:
            await FigureJobs(db).admit_figure(owner, text, _chart(), cost_micros=1, timeout=1)
        assert refused.value.detail == {"error_code": "writing_figure_format"}
        await db.rollback()
        with pytest.raises(BaseAPIException) as hidden:
            await FigureJobs(db).admit_figure(stranger, word, _image(), cost_micros=1, timeout=1)
        assert hidden.value.status_code == 404
        await db.rollback()
        with pytest.raises(BaseAPIException) as missing:
            await FigureJobs(db).read_figure(owner, word, uuid4())
        assert missing.value.status_code == 404


async def test_a_job_of_an_unknown_kind_is_refused_by_the_table(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    now = datetime.now(UTC)
    async with AsyncSession(async_engine) as db:
        db.add(
            WritingAssistJob(
                id=uuid4(),
                user_id=owner,
                command_id=uuid4(),
                fingerprint="test",
                state="running",
                kind="video",
                cost_micros=1,
                deadline_at=now + timedelta(seconds=20),
            )
        )
        with pytest.raises(IntegrityError, match="ck_writing_assist_kind"):
            await db.flush()
        await db.rollback()
        # A row written without a kind is an assist: what every earlier row became.
        plain = WritingAssistJob(
            id=uuid4(),
            user_id=owner,
            command_id=uuid4(),
            fingerprint="test",
            state="running",
            cost_micros=1,
            deadline_at=now + timedelta(seconds=20),
        )
        db.add(plain)
        await db.flush()
        await db.refresh(plain)
        assert plain.kind == "assist"
        await db.rollback()


class _Vendor(ImageGenerationClient):
    """An image vendor that delivers one small picture, and remembers what it was asked."""

    def __init__(self) -> None:
        self.prompts: list[str] = []
        picture = BytesIO()
        Image.new("RGB", (8, 8), "navy").save(picture, format="PNG")
        self.picture = picture.getvalue()

    async def generate(self, *, prompt: str, model: str, quality: str, size: str) -> ImageResult:
        self.prompts.append(prompt)
        return ImageResult(self.picture, "image/png", model, "vendor")

    async def edit(
        self, *, prompt: str, source: SourceImage, model: str, quality: str, size: str
    ) -> ImageResult:
        raise NotImplementedError

    async def aclose(self) -> None:
        return None


async def test_an_image_is_billed_on_its_run_kept_as_a_file_and_shown_in_the_usage(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """The whole road of a paid image: the vendor's bill reaches the document's usage."""
    monkeypatch.setattr(settings, "attachments_storage_path", str(tmp_path))
    vendor = _Vendor()
    monkeypatch.setattr(billed_call, "create_image_client", lambda provider: vendor)
    price = ImagePrice(output_usd=Decimal("0.042"), input_usd=None)
    monkeypatch.setattr(
        ImageGenerationPricingService,
        "_pricing_cache",
        {"controlled-image:medium:1024x1024": price},
    )
    plan = ImagePlan(
        options=ModelOptions(
            model="controlled-image",
            provider="vendor",
            family=OPENAI_GPT_IMAGE,
            qualities=(),
            sizes=(),
        ),
        quality="medium",
        size="1024x1024",
        output_format="png",
        enhance=False,
        reserved_micros=42_000,
    )
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        document = await _word_document(db, owner)
        _, ticket = await FigureJobs(db).admit_figure(
            owner, document, _image(), cost_micros=plan.reserved_micros, timeout=30
        )
        assert ticket is not None
        await db.commit()

    await run_writing_figure(ticket, plan, "fr")

    # The person's words reached the vendor unchanged: no enhancement was asked for.
    assert vendor.prompts == ["Un phare au crépuscule"]
    billed = price.output_usd * Decimal(str(get_cached_usd_eur_rate()))
    async with AsyncSession(async_engine) as db:
        receipt = await FigureJobs(db).read_figure(owner, document, ticket.job)
        assert receipt.state == "ready" and receipt.figure is not None
        assert receipt.figure.alt == "Un phare au crépuscule"
        file = await db.get(Attachment, receipt.figure.attachment_id)
        assert file is not None and file.user_id == owner and file.file_size > 0
        assert (file.origin, file.mime_type) == (AttachmentOrigin.GENERATED_IMAGE, "image/png")
        assert (tmp_path / file.file_path).is_file()
        usage = await read_assist_usage(db, owner, document, offset=0)
        (item,) = usage.items
        assert (item.kind, item.state, item.accounting_pending) == ("image", "ready", False)
        # An image bills no token: its price alone, on the job's own run.
        assert item.usage is not None and item.usage.tokens == 0
        assert item.usage.cost_eur == pytest.approx(billed)
        assert usage.totals.cost_eur == pytest.approx(billed)
        decision = await db.scalar(
            select(AgentDecision).where(AgentDecision.run_id == assist_run_id(ticket.job))
        )
        assert decision is not None and decision.user_id == owner
        assert (decision.route, decision.outcome) == (
            WRITING_FIGURE_IMAGE_ROUTE,
            DecisionOutcome.ANSWERED,
        )
