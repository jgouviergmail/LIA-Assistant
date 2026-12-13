"""What an act did to the inbox, said on the shared seam (owner request 2026-12-03).

A mail deleted in the Tools stayed among the analysed mails until the next read of the
mailbox. The rules pinned here: a move is OUT of the inbox wherever it goes but the inbox, and
INTO it there — the old ids leave, the new ones come back —; a deletion is out; the mailbox is
named as the analysis names it; and the seam never fails the act it follows.
"""

from __future__ import annotations

from types import SimpleNamespace
from uuid import uuid4

import pytest

from src.core.content_source import content_source_binding
from src.domains.connectors.models import ConnectorType
from src.domains.shared.inbox_moves import (
    InboxMoves,
    deleted_from,
    install_inbox_listener,
    moved_to,
    note_inbox_moves,
    relabelled,
)

# The seam starts mute in a unit test and is put back after it (``tests/unit/conftest``).
pytestmark = pytest.mark.unit

USER = uuid4()
CLIENT = SimpleNamespace(
    connector_type=ConnectorType.MICROSOFT_OUTLOOK,
    credentials=SimpleNamespace(account_binding="reader@example.org"),
)
BINDING = content_source_binding(CLIENT)


class TestWhatAMoveDidToTheInbox:
    @pytest.mark.parametrize("role", ["trash", "archive", "spam", None])
    def test_anywhere_but_the_inbox_is_out_of_it_by_the_old_ids(self, role: str | None) -> None:
        moves = moved_to(USER, CLIENT, role=role, moved=[("m1", "n1"), ("m2", None)])

        assert moves == InboxMoves(USER, "microsoft_outlook", BINDING, left=("m1", "m2"))

    def test_into_the_inbox_comes_back_by_the_new_ids(self) -> None:
        moves = moved_to(USER, CLIENT, role="inbox", moved=[("m1", "n1"), ("m2", None)])

        # A provider that says no new id leaves the old one: as far as anyone knows, it stayed.
        assert moves == InboxMoves(USER, "microsoft_outlook", BINDING, back=("n1", "m2"))

    def test_a_deletion_is_out_of_the_inbox(self) -> None:
        assert deleted_from(USER, CLIENT, ["m1"]) == InboxMoves(
            USER, "microsoft_outlook", BINDING, left=("m1",)
        )

    def test_a_client_naming_no_account_names_the_empty_binding(self) -> None:
        bare = SimpleNamespace(connector_type=ConnectorType.GOOGLE_GMAIL)

        assert deleted_from(USER, bare, ["m1"]).binding == ""


class TestTheSeamNeverFailsTheAct:
    async def test_with_no_listener_a_move_is_nobody_s_business(self) -> None:
        await note_inbox_moves(deleted_from(USER, CLIENT, ["m1"]))

    async def test_the_listener_hears_what_the_act_did(self) -> None:
        heard: list[InboxMoves] = []

        async def listener(moves: InboxMoves) -> None:
            heard.append(moves)

        install_inbox_listener(listener)
        moves = deleted_from(USER, CLIENT, ["m1"])

        await note_inbox_moves(moves)

        assert heard == [moves]

    async def test_a_move_that_moved_nothing_is_not_said(self) -> None:
        heard: list[InboxMoves] = []

        async def listener(moves: InboxMoves) -> None:
            heard.append(moves)

        install_inbox_listener(listener)

        await note_inbox_moves(moved_to(USER, CLIENT, role="trash", moved=[]))

        assert heard == []

    async def test_a_listener_that_fails_is_said_and_never_raised(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        async def broken(moves: InboxMoves) -> None:
            raise RuntimeError("database unreachable")

        install_inbox_listener(broken)

        await note_inbox_moves(deleted_from(USER, CLIENT, ["m1"]))

        assert "inbox_moves_not_noted" in caplog.text
        assert "database unreachable" not in caplog.text


class TestTheLabelsChanged:
    """A label or folder of the person's own made, renamed or deleted through LIA (2026-12-12).

    The analysis keeps their listing an hour per mailbox: an act of LIA's on them says so here,
    and the listing is read again at the next sort, never a deleted label proposed meanwhile.
    """

    def test_it_names_the_mailbox_and_no_mail(self) -> None:
        assert relabelled(USER, CLIENT) == InboxMoves(
            USER, "microsoft_outlook", BINDING, labels_changed=True
        )

    async def test_it_is_said_though_no_mail_moved(self) -> None:
        heard: list[InboxMoves] = []

        async def listener(moves: InboxMoves) -> None:
            heard.append(moves)

        install_inbox_listener(listener)

        await note_inbox_moves(relabelled(USER, CLIENT))

        assert heard == [relabelled(USER, CLIENT)]
