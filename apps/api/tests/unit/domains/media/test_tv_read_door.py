"""The guide's read door (`tv_ingestion.note_read_and_refresh`): a read is recorded, and the ONE
refresh the guide is owed starts — the rule every reader without a request to hang it on shares
(the airings, the feed's update)."""

from __future__ import annotations

from collections.abc import Coroutine
from typing import Any

import pytest
from sqlalchemy.exc import OperationalError

from src.domains.media import tv_ingestion

pytestmark = pytest.mark.unit


class _Fired:
    """A fire-and-forget stand-in that owns what it is handed: it closes the coroutine."""

    def __init__(self) -> None:
        self.names: list[str] = []

    def __call__(self, coro: Coroutine[Any, Any, Any]) -> None:
        self.names.append(coro.cr_code.co_name)
        coro.close()


def _install(
    monkeypatch: pytest.MonkeyPatch, *, wanted: bool | Exception
) -> tuple[list[str], _Fired]:
    noted: list[str] = []
    fired = _Fired()

    async def note_guide_read(code: str) -> bool:
        noted.append(code)
        if isinstance(wanted, Exception):
            raise wanted
        return wanted

    monkeypatch.setattr(tv_ingestion, "note_guide_read", note_guide_read)
    monkeypatch.setattr(tv_ingestion, "safe_fire_and_forget", fired)
    return noted, fired


async def test_a_read_owed_a_refresh_starts_it(monkeypatch: pytest.MonkeyPatch) -> None:
    noted, fired = _install(monkeypatch, wanted=True)

    await tv_ingestion.note_read_and_refresh("FR")

    assert noted == ["FR"]
    assert fired.names == ["refresh_tv_source"]


async def test_a_read_owed_nothing_only_records_itself(monkeypatch: pytest.MonkeyPatch) -> None:
    # A guide that serves, a refresh holding it or one just tried: the read is noted, no download.
    noted, fired = _install(monkeypatch, wanted=False)

    await tv_ingestion.note_read_and_refresh("FR")

    assert noted == ["FR"] and fired.names == []


async def test_a_country_no_guide_declares_is_no_read(monkeypatch: pytest.MonkeyPatch) -> None:
    noted, fired = _install(monkeypatch, wanted=True)

    await tv_ingestion.note_read_and_refresh("ZZ")

    assert noted == [] and fired.names == []


async def test_an_unrecordable_read_never_fails_its_reader(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    noted, fired = _install(monkeypatch, wanted=OperationalError("note", {}, Exception("down")))

    await tv_ingestion.note_read_and_refresh("FR")

    assert noted == ["FR"] and fired.names == []
