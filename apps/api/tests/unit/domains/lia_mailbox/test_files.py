"""The files of an e-mail exchange with LIA, both ways.

RECEIVED: what the person attached goes through the chat's own door, under the instance's
switch, all or nothing — an e-mail whose files cannot all be received keeps none and says
why. MADE: what the turn produced leaves attached to its answer while it fits what the
mailbox carries; the rest is named. The upload door and the rows are the chat's own (their
suites prove them): here they are recorded.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest

from src.core.config import settings
from src.core.exceptions import AuthenticationError, ConnectorAPIError, ExternalServiceError
from src.domains.channels.channel_files import FileRefusal, FileRefused, MadeFile
from src.domains.lia_mailbox import files
from src.domains.lia_mailbox.files import OutgoingFiles, outgoing_files, receive_mail_files
from src.domains.lia_mailbox.mailbox import MailFile

pytestmark = pytest.mark.unit

OWNER = uuid4()
MEBIBYTE = 1024 * 1024


def _file(name: str = "facture.pdf", size: int | None = 1200) -> MailFile:
    return MailFile(
        filename=name, mime_type="application/pdf", size=size, attachment_id=f"handle-of-{name}"
    )


@dataclass
class _Client:
    """The mailbox's client, as far as a file is read: what it was asked, what it served."""

    asked: list[tuple[str, str]] = field(default_factory=list)
    failures: dict[str, Exception] = field(default_factory=dict)

    async def get_attachment(self, message_id: str, attachment_id: str) -> bytes:
        self.asked.append((message_id, attachment_id))
        if attachment_id in self.failures:
            raise self.failures[attachment_id]
        return f"<{attachment_id}>".encode()


@dataclass
class _Door:
    """The chat's upload door, recorded."""

    stored: list[tuple[UUID, str, bytes]] = field(default_factory=list)
    forgotten: list[UUID] = field(default_factory=list)
    refusals: dict[str, FileRefusal] = field(default_factory=dict)

    async def store(self, user_id: UUID, *, filename: str, content: bytes) -> UUID:
        assert user_id == OWNER
        if filename in self.refusals:
            raise FileRefused(self.refusals[filename])
        attachment_id = uuid4()
        self.stored.append((attachment_id, filename, content))
        return attachment_id

    async def forget(self, attachment_ids: Sequence[UUID], *, user_id: UUID) -> None:
        assert user_id == OWNER
        self.forgotten.extend(attachment_ids)


@pytest.fixture
def door(monkeypatch: pytest.MonkeyPatch) -> Iterator[_Door]:
    recorded = _Door()
    monkeypatch.setattr(files, "store_file", recorded.store)
    monkeypatch.setattr(files, "forget_files", recorded.forget)
    monkeypatch.setattr(settings, "attachments_enabled", True)
    monkeypatch.setattr(files, "is_capability_enabled", AsyncMock(return_value=True))
    yield recorded


async def _received(client: _Client, *listed: MailFile) -> tuple[UUID, ...] | FileRefusal:
    return await receive_mail_files(client, "m1", listed, user_id=OWNER)


# --- received ---------------------------------------------------------------------------------


async def test_the_files_of_an_email_are_stored_through_the_chat_s_door_in_order(
    door: _Door,
) -> None:
    client = _Client()

    stored = await _received(client, _file("a.pdf"), _file("b.png"))

    assert stored == tuple(attachment_id for attachment_id, _, _ in door.stored)
    assert [(name, content) for _, name, content in door.stored] == [
        ("a.pdf", b"<handle-of-a.pdf>"),
        ("b.png", b"<handle-of-b.png>"),
    ]
    assert client.asked == [("m1", "handle-of-a.pdf"), ("m1", "handle-of-b.png")]


async def test_an_email_with_no_file_asks_nothing(
    door: _Door, monkeypatch: pytest.MonkeyPatch
) -> None:
    switch = AsyncMock(return_value=False)
    monkeypatch.setattr(files, "is_capability_enabled", switch)

    # Nothing attached: the switch that closes files is not even read.
    assert await _received(_Client()) == ()
    switch.assert_not_awaited()


@pytest.mark.parametrize("closed", ["setting", "switch"])
async def test_a_switched_off_instance_receives_no_file(
    door: _Door, monkeypatch: pytest.MonkeyPatch, closed: str
) -> None:
    if closed == "setting":
        monkeypatch.setattr(settings, "attachments_enabled", False)
    else:
        monkeypatch.setattr(files, "is_capability_enabled", AsyncMock(return_value=False))
    client = _Client()

    assert await _received(client, _file()) is FileRefusal.UNAVAILABLE
    assert client.asked == [] and door.stored == []


async def test_more_files_than_a_message_takes_are_refused_before_any_read(door: _Door) -> None:
    client = _Client()
    listed = [_file(f"f{index}.pdf") for index in range(settings.attachments_max_per_message + 1)]

    assert await _received(client, *listed) is FileRefusal.TOO_MANY
    assert client.asked == []


async def test_as_many_files_as_a_message_takes_are_all_received(door: _Door) -> None:
    listed = [_file(f"f{index}.pdf") for index in range(settings.attachments_max_per_message)]

    received = await _received(_Client(), *listed)

    assert isinstance(received, tuple) and len(received) == len(listed)


async def test_a_file_listed_past_every_ceiling_is_refused_before_any_read(door: _Door) -> None:
    client = _Client()
    ceiling = MEBIBYTE * max(
        settings.attachments_max_image_size_mb, settings.attachments_max_doc_size_mb
    )

    refusal = await _received(client, _file("a.pdf"), _file("b.pdf", ceiling + 1))

    assert refusal is FileRefusal.TOO_LARGE and client.asked == []
    # At the ceiling it is the door that decides, from the bytes.
    assert isinstance(await _received(client, _file("c.pdf", ceiling)), tuple)


async def test_a_file_whose_size_the_mailbox_does_not_state_is_left_to_the_door(
    door: _Door,
) -> None:
    assert isinstance(await _received(_Client(), _file("scan.pdf", None)), tuple)


@pytest.mark.parametrize("refusal", [FileRefusal.TOO_LARGE, FileRefusal.REFUSED_TYPE])
async def test_what_the_door_refuses_is_said_and_nothing_is_kept(
    door: _Door, refusal: FileRefusal
) -> None:
    door.refusals["b.exe"] = refusal

    assert await _received(_Client(), _file("a.pdf"), _file("b.exe")) is refusal
    assert door.forgotten == [door.stored[0][0]]


async def test_a_file_the_mailbox_refuses_to_serve_keeps_nothing(door: _Door) -> None:
    client = _Client()
    client.failures["handle-of-b.pdf"] = ConnectorAPIError(
        connector_type="google_lia_mailbox", status_code=404, detail="gone"
    )

    assert await _received(client, _file("a.pdf"), _file("b.pdf")) is FileRefusal.UNREADABLE
    assert door.forgotten == [door.stored[0][0]]


@pytest.mark.parametrize(
    "failure",
    [
        ExternalServiceError(service_name="gmail", detail="unreachable"),
        AuthenticationError(detail="token refused"),
        RuntimeError("disk away"),
    ],
    ids=["provider_unreachable", "token_refused", "defect"],
)
async def test_a_failure_that_is_no_refusal_is_raised_and_nothing_is_kept(
    door: _Door, failure: Exception
) -> None:
    client = _Client()
    client.failures["handle-of-b.pdf"] = failure

    # The mailbox may serve it at the next pass: the e-mail is not refused for it.
    with pytest.raises(type(failure)):
        await _received(client, _file("a.pdf"), _file("b.pdf"))
    assert door.forgotten == [door.stored[0][0]]


async def test_a_name_the_door_would_refuse_is_made_storable(door: _Door) -> None:
    await _received(_Client(), _file("rap\x00port.pdf"))

    assert door.stored[0][1] == "rapport.pdf"


# --- made --------------------------------------------------------------------------------------


@dataclass
class _Rows:
    """The person's ready files, as their rows say them."""

    listed: list[MadeFile] = field(default_factory=list)
    asked: list[tuple[tuple[UUID, ...], UUID]] = field(default_factory=list)

    async def made_files(self, attachment_ids: Sequence[UUID], user_id: UUID) -> list[MadeFile]:
        self.asked.append((tuple(attachment_ids), user_id))
        return list(self.listed)


@pytest.fixture
def rows(monkeypatch: pytest.MonkeyPatch) -> _Rows:
    recorded = _Rows()
    monkeypatch.setattr(files, "made_files", recorded.made_files)
    return recorded


def _made(tmp_path: Path, name: str, content: bytes | None, size: int | None = None) -> MadeFile:
    path = tmp_path / f"{uuid4()}.bin"
    if content is not None:
        path.write_bytes(content)
    return MadeFile(path, name, "application/pdf", len(content or b"") if size is None else size)


async def test_the_files_a_turn_made_leave_as_themselves(rows: _Rows, tmp_path: Path) -> None:
    rows.listed += [_made(tmp_path, "rapport.pdf", b"%PDF"), _made(tmp_path, "note.pdf", b"note")]
    ids = (uuid4(), uuid4())

    sent = await outgoing_files(ids, user_id=OWNER, max_bytes=100)

    assert [(file.filename, file.mime_type, file.data) for file in sent.attached] == [
        ("rapport.pdf", "application/pdf", b"%PDF"),
        ("note.pdf", "application/pdf", b"note"),
    ]
    assert sent.left == ()
    assert rows.asked == [(ids, OWNER)]


async def test_what_the_mailbox_cannot_carry_is_named_and_the_rest_still_leaves(
    rows: _Rows, tmp_path: Path
) -> None:
    rows.listed += [
        _made(tmp_path, "a.pdf", b"1234"),
        _made(tmp_path, "film.mp4", b"12345678"),
        _made(tmp_path, "b.pdf", b"123456"),
    ]

    sent = await outgoing_files((uuid4(),), user_id=OWNER, max_bytes=10)

    # Ten bytes carry a.pdf and b.pdf; the one that does not fit is said, never cut.
    assert [file.filename for file in sent.attached] == ["a.pdf", "b.pdf"]
    assert sent.left == ("film.mp4",)


async def test_files_exactly_filling_the_bound_all_leave(rows: _Rows, tmp_path: Path) -> None:
    rows.listed += [_made(tmp_path, "a.pdf", b"12345"), _made(tmp_path, "b.pdf", b"12345")]

    sent = await outgoing_files((uuid4(),), user_id=OWNER, max_bytes=10)

    assert [file.filename for file in sent.attached] == ["a.pdf", "b.pdf"] and sent.left == ()


async def test_a_file_gone_from_disk_is_neither_sent_nor_promised(
    rows: _Rows, tmp_path: Path
) -> None:
    rows.listed += [_made(tmp_path, "parti.pdf", None, size=4), _made(tmp_path, "b.pdf", b"1234")]

    sent = await outgoing_files((uuid4(),), user_id=OWNER, max_bytes=100)

    # It is in the app no more than in the e-mail: naming it there would be a promise.
    assert [file.filename for file in sent.attached] == ["b.pdf"]
    assert sent.left == ()


async def test_a_turn_that_made_nothing_reads_nothing(rows: _Rows) -> None:
    assert await outgoing_files((), user_id=OWNER, max_bytes=100) == OutgoingFiles((), ())
    assert rows.asked == []
