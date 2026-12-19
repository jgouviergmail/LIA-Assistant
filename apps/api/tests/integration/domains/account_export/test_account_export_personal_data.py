"""The person's own data leaves the archive readable, on the real database (ADR-145).

Measured 2026-12-16: the archive carried the SMS command address as ciphertext (v6.0.0)
and left the phone number, the home, the last position and LIA's portrait of the person
out of ``profile.json``. These tests read them back through the builder's own doors, on
PostgreSQL, and hold the generic oracle: nothing the person receives is a Fernet token.
"""

import json
import zipfile
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path, PurePosixPath
from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.security.utils import encrypt_data
from src.domains.account_export import builder, file_roots
from src.domains.account_export.models import AccountExportJob
from src.domains.meetings.models import Meeting, MeetingAudioFormat, MeetingStatus
from src.domains.skills.models import Skill, SkillProvenance
from src.domains.sms.sending_models import SmsSendingSettings
from src.domains.users.models import User
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration

SEEN = datetime(2026, 12, 16, 9, 30, tzinfo=UTC)
FERNET_PREFIX = "gAAAAA"


def _on(engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch) -> None:
    """The builder and the file choosers read the test database, committing like the door."""

    @asynccontextmanager
    async def session() -> AsyncIterator[AsyncSession]:
        async with AsyncSession(engine, expire_on_commit=False) as db:
            yield db
            await db.commit()

    monkeypatch.setattr(builder, "get_db_context", session)
    monkeypatch.setattr(file_roots, "get_db_context", session)


def _meeting(owner: UUID, status: MeetingStatus, **audio: object) -> Meeting:
    return Meeting(
        user_id=owner,
        status=status,
        audio_format=MeetingAudioFormat.WEBM_OPUS,
        started_at=SEEN,
        client_timezone="UTC",
        **audio,
    )


async def _recordings_and_skills(engine: AsyncEngine, owner: UUID, other: UUID) -> dict[str, UUID]:
    """Meetings in every audio state and skills of every provenance, for two accounts."""
    now = datetime.now(UTC)
    ids = {name: uuid4() for name in ("kept", "expired", "failed", "processing", "purged", "other")}
    rows: list[Meeting | Skill] = [
        _meeting(
            owner,
            MeetingStatus.READY,
            id=ids["kept"],
            audio_path=f"{owner}/{ids['kept']}/audio.webm",
            keep_audio_until=now + timedelta(hours=2),
        ),
        _meeting(
            owner,
            MeetingStatus.READY,
            id=ids["expired"],
            audio_path=f"{owner}/{ids['expired']}/audio.webm",
            keep_audio_until=now - timedelta(minutes=5),
        ),
        _meeting(
            owner,
            MeetingStatus.FAILED,
            id=ids["failed"],
            audio_path=f"{owner}/{ids['failed']}/audio.ogg",
        ),
        _meeting(
            owner,
            MeetingStatus.PROCESSING,
            id=ids["processing"],
            audio_path=f"{owner}/{ids['processing']}/audio.webm",
        ),
        _meeting(
            owner,
            MeetingStatus.READY,
            id=ids["purged"],
            audio_path=f"{owner}/{ids['purged']}/audio.webm",
            keep_audio_until=now + timedelta(hours=2),
            audio_purged_at=now - timedelta(hours=1),
        ),
        _meeting(
            other,
            MeetingStatus.READY,
            id=ids["other"],
            audio_path=f"{other}/{ids['other']}/audio.webm",
            keep_audio_until=now + timedelta(hours=2),
        ),
        Skill(name="mine", is_system=False, owner_id=owner, description="written"),
        Skill(
            name="fetched",
            is_system=False,
            owner_id=owner,
            description="fetched",
            provenance=SkillProvenance.URL.value,
        ),
        Skill(
            name="installed",
            is_system=False,
            owner_id=owner,
            description="from a library",
            provenance=SkillProvenance.LIBRARY.value,
        ),
        Skill(name="theirs", is_system=False, owner_id=other, description="another's"),
    ]
    async with AsyncSession(engine) as db:
        db.add_all(rows)
        await db.commit()
    return ids


async def test_the_profile_carries_the_person_s_own_columns_readable(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        user = await db.get(User, owner)
        assert user is not None
        user.hashed_password = "$argon2id$fictional"
        user.phone_number_encrypted = encrypt_data("+33612345678")
        user.phone_number_verified_at = SEEN
        user.home_location_encrypted = encrypt_data(
            json.dumps({"address": "1 rue de l'Exemple, Lyon", "lat": 45.76, "lon": 4.83})
        )
        user.last_known_location_encrypted = encrypt_data(
            json.dumps({"lat": 45.75, "lon": 4.85, "accuracy": 12.0})
        )
        user.last_known_location_updated_at = SEEN
        user.journal_portrait_full = "A fictional portrait."
        user.journal_portrait_compiled_at = SEEN
        user.ingestion_key_encrypted = encrypt_data("v1:" + "f" * 64)
        await db.commit()
    _on(async_engine, monkeypatch)

    profile = await builder._fetch_user_profile(owner)

    assert profile["phone_number_encrypted"] == "+33612345678"
    assert profile["home_location_encrypted"]["address"] == "1 rue de l'Exemple, Lyon"
    assert profile["last_known_location_encrypted"]["lat"] == 45.75
    assert profile["last_known_location_encrypted"]["updated_at"] == SEEN.isoformat()
    assert profile["journal_portrait_full"] == "A fictional portrait."
    assert profile["phone_number_verified_at"] == SEEN
    assert "hashed_password" not in profile
    assert "ingestion_key_encrypted" not in profile
    assert FERNET_PREFIX not in json.dumps(profile, default=str)


async def test_the_sms_command_address_leaves_readable_and_its_codes_never(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        db.add(
            SmsSendingSettings(
                user_id=owner,
                enabled=True,
                code_encrypted=encrypt_data("483920"),
                destination_digest="a" * 64,
                destination_encrypted=encrypt_data("person@example.org"),
                pending_destination_encrypted=encrypt_data("new@example.org"),
                pending_code_digest="b" * 64,
                pending_sent_at=SEEN,
            )
        )
        await db.commit()
    _on(async_engine, monkeypatch)

    rows = [row async for row in builder._iter_table_rows("sms_sending_settings", owner)]

    assert len(rows) == 1
    assert rows[0]["destination_encrypted"] == "person@example.org"
    assert rows[0]["pending_destination_encrypted"] == "new@example.org"
    for withheld in ("code_encrypted", "destination_digest", "pending_code_digest"):
        assert withheld not in rows[0]
    assert FERNET_PREFIX not in json.dumps(rows, default=str)


async def test_only_kept_recordings_and_written_skills_are_chosen(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    other = await commit_owner(async_engine, committed_user_ids)
    ids = await _recordings_and_skills(async_engine, owner, other)
    _on(async_engine, monkeypatch)

    recordings = await file_roots._kept_recordings(owner)
    skills = await file_roots._written_skills(owner)

    # A ready meeting until its date, a failed one until deleted; never one past its date,
    # still processing, already purged, or another account's.
    assert recordings == {
        PurePosixPath(f"{ids['kept']}/audio.webm"),
        PurePosixPath(f"{ids['failed']}/audio.ogg"),
    }
    assert skills == {PurePosixPath("mine")}


async def test_the_archive_carries_them_and_keeps_its_own_window(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    other = await commit_owner(async_engine, committed_user_ids)
    ids = await _recordings_and_skills(async_engine, owner, other)
    roots = {
        setting: tmp_path / setting
        for setting in (
            "exports_storage_path",
            "attachments_storage_path",
            "rag_spaces_storage_path",
            "meetings_storage_path",
            "skills_users_path",
        )
    }
    for setting, root in roots.items():
        monkeypatch.setattr(settings, setting, str(root))
    meetings = roots["meetings_storage_path"] / str(owner)
    for name in ("kept", "expired", "processing"):
        (meetings / str(ids[name])).mkdir(parents=True)
        (meetings / str(ids[name]) / "audio.webm").write_bytes(name.encode())
    (meetings / str(ids["failed"])).mkdir()
    (meetings / str(ids["failed"]) / "audio.ogg").write_bytes(b"failed")
    (meetings / str(ids["kept"]) / "segments").mkdir()
    (meetings / str(ids["kept"]) / "segments" / "000001.bin").write_bytes(b"segment")
    skills = roots["skills_users_path"] / str(owner)
    for name in ("mine", "fetched", "installed"):
        (skills / name).mkdir(parents=True)
        (skills / name / "SKILL.md").write_text(f"# {name}", encoding="utf-8")
    job_id, window = uuid4(), datetime.now(UTC) + timedelta(hours=24)
    async with AsyncSession(async_engine) as db:
        db.add(AccountExportJob(id=job_id, user_id=owner, status="running", expires_at=window))
        await db.commit()
    _on(async_engine, monkeypatch)

    archive, _ = await builder.build_export_archive(owner, job_id)

    with zipfile.ZipFile(archive) as zipped:
        carried = {name for name in zipped.namelist() if name.startswith("files/")}
        profile = json.loads(zipped.read("profile.json"))
    assert carried == {
        f"files/meetings/{ids['kept']}/audio.webm",
        f"files/meetings/{ids['failed']}/audio.ogg",
        "files/skills/mine/SKILL.md",
    }
    assert profile["id"] == str(owner)
    async with AsyncSession(async_engine) as db:
        job = await db.get(AccountExportJob, job_id)
        assert job is not None
    # A recording due to leave the server in two hours does not shorten the person's own
    # copy: the archive keeps its download window (owner decision 2026-12-16, option B).
    assert job.expires_at == window
