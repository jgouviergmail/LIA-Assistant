"""Unit tests for the context an owner call carries (lot 4).

The block is assembled from the SAME readers the chat uses, section by
section, under a token budget, in a priority order, with every cut stated —
and every section actually opened is filed on the ``phone_call`` consultation
surface. The fetchers are injected here so the tests exercise the assembly
and the register, not five repositories.
"""

from __future__ import annotations

from uuid import uuid4

import pytest

import src.domains.telephony.self_call_context as ctx
from src.core.config import settings
from src.domains.telephony.budget import fit_lines, token_count
from src.domains.telephony.self_call_context import (
    SECTION_ORDER,
    ContextSection,
    build_owner_context,
)


@pytest.mark.unit
def test_fit_lines_keeps_whole_lines_in_order_and_states_the_cut() -> None:
    lines = [f"line {i} " + " ".join(["word"] * 20) for i in range(30)]
    text, cut = fit_lines(lines, budget_tokens=token_count("\n".join(lines[:5])) + 2)
    kept = text.splitlines()
    assert kept[0] == lines[0]
    assert cut is True
    assert 1 < len(kept) < 30
    assert kept == lines[: len(kept)]


@pytest.mark.unit
def test_fit_lines_always_keeps_the_first_line() -> None:
    text, cut = fit_lines(["a very long first line " * 50, "second"], budget_tokens=3)
    assert text.startswith("a very long first line")
    assert cut is True


@pytest.mark.unit
def test_fit_lines_under_budget_keeps_everything() -> None:
    text, cut = fit_lines(["one", "two"], budget_tokens=1000)
    assert text == "one\ntwo"
    assert cut is False


def _fetchers(**sections: list[str] | Exception | None) -> dict:
    async def make(value):  # noqa: ANN001, ANN202
        if isinstance(value, Exception):
            raise value
        return value

    return {key: (lambda v=value: make(v)) for key, value in sections.items()}


def _capture_recorder(monkeypatch: pytest.MonkeyPatch) -> list[dict]:
    recorded: list[dict] = []
    monkeypatch.setattr(ctx, "record_surface_consultations", lambda **kw: recorded.append(kw))
    return recorded


@pytest.mark.unit
async def test_sections_are_rendered_in_priority_order_with_localized_headings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    recorded = _capture_recorder(monkeypatch)
    text = await build_owner_context(
        uuid4(),
        language="fr",
        rich_context_enabled=True,
        fetchers=_fetchers(
            memories=["likes early mornings"],
            agenda=["10:00 dentist"],
            reminders=["call the bank"],
            open_loops=["answer Y about the quote"],
            focus=["FOCUS SESSIONS (last 7 days): 2 session(s)"],
            theatre=["THEATRE REHEARSALS (last 7 days): 1 rehearsal(s)"],
            recent_exchanges=["user: hello", "assistant: hi"],
        ),
    )
    positions = [
        text.index(line)
        for line in ("early mornings", "dentist", "bank", "quote", "FOCUS", "THEATRE", "hello")
    ]
    assert positions == sorted(positions)
    assert "## " in text
    (record,) = recorded
    assert record["surface"] == "phone_call"
    assert list(record["opened"]) == list(SECTION_ORDER)
    assert list(record["failed"]) == []


@pytest.mark.unit
async def test_a_failed_section_is_filed_failed_and_the_block_still_renders(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    recorded = _capture_recorder(monkeypatch)
    text = await build_owner_context(
        uuid4(),
        language="en",
        rich_context_enabled=True,
        fetchers=_fetchers(
            memories=["fact"],
            agenda=RuntimeError("calendar down"),
            reminders=[],
            open_loops=[],
            recent_exchanges=[],
        ),
    )
    assert "fact" in text
    (record,) = recorded
    assert "agenda" in list(record["failed"])
    assert "agenda" in list(record["opened"])


@pytest.mark.unit
async def test_a_source_the_person_does_not_have_is_not_filed_as_opened(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """No calendar connector: nothing was opened, so nothing is filed — a
    consultation row for a source that does not exist would be a false
    claim (ADR-263: a cache hit is not a consultation, and neither is this)."""
    recorded = _capture_recorder(monkeypatch)
    text = await build_owner_context(
        uuid4(),
        language="en",
        rich_context_enabled=True,
        fetchers=_fetchers(
            memories=["fact"], agenda=None, reminders=[], open_loops=[], recent_exchanges=[]
        ),
    )
    assert "fact" in text
    (record,) = recorded
    assert "agenda" not in list(record["opened"])
    assert "reminders" in list(record["opened"])  # an EMPTY section was still opened


@pytest.mark.unit
async def test_the_switch_off_renders_nothing_and_opens_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    recorded = _capture_recorder(monkeypatch)
    calls: list[str] = []

    async def spy() -> list[str]:
        calls.append("opened")
        return ["x"]

    text = await build_owner_context(
        uuid4(),
        language="en",
        rich_context_enabled=False,
        fetchers=dict.fromkeys(SECTION_ORDER, spy),
    )
    assert text == ""
    assert calls == []
    assert recorded == []


@pytest.mark.unit
async def test_the_budget_is_spent_in_priority_order_and_the_cut_is_stated(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _capture_recorder(monkeypatch)
    monkeypatch.setattr(settings, "telephony_self_context_max_tokens", 60, raising=False)
    text = await build_owner_context(
        uuid4(),
        language="en",
        rich_context_enabled=True,
        fetchers=_fetchers(
            memories=[f"memory {i} " + "word " * 10 for i in range(20)],
            agenda=["an event that will not fit"],
            reminders=[],
            open_loops=[],
            recent_exchanges=[],
        ),
    )
    assert "memory 0" in text
    assert "will not fit" not in text
    assert token_count(text) <= 60 + 40  # the headings and the cut notice
    assert "more not shown" in text


@pytest.mark.unit
async def test_empty_sections_are_omitted(monkeypatch: pytest.MonkeyPatch) -> None:
    recorded = _capture_recorder(monkeypatch)
    text = await build_owner_context(
        uuid4(),
        language="de",
        rich_context_enabled=True,
        fetchers=_fetchers(
            memories=[],
            agenda=[],
            reminders=["x"],
            open_loops=[],
            focus=[],
            theatre=[],
            recent_exchanges=[],
        ),
    )
    assert text.count("## ") == 1
    # Empty is still opened: the calendar WAS read, it just held nothing.
    (record,) = recorded
    assert set(record["opened"]) == set(SECTION_ORDER)


@pytest.mark.unit
def test_context_section_declares_its_domain_on_the_surface() -> None:
    from src.domains.shared.consultation_surfaces import CONSULTATION_SURFACES

    surface = CONSULTATION_SURFACES["phone_call"]
    for key in SECTION_ORDER:
        assert key in surface.domains, key
    assert isinstance(ContextSection(key="agenda", lines=["x"]), ContextSection)


# ---------------------------------------------------------------------------
# The recent exchanges reach the voice as PROSE (cold review, 2026-09-16)
# ---------------------------------------------------------------------------


@pytest.mark.unit
async def test_recent_exchanges_are_flattened_visible_only_and_bounded(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An assistant answer is often an HTML card: the voice must read its
    words, not its markup — through the flattener the caller hands in, since
    the flattening lives in ``agents`` which telephony must not import."""
    from types import SimpleNamespace
    from uuid import uuid4

    import src.domains.conversations.repository as crepo
    import src.infrastructure.cache.conversation_cache as ccache
    import src.infrastructure.database.session as dbsession
    from src.domains.telephony.self_call_context import _fetch_recent_exchanges

    seen: dict[str, object] = {}

    async def _conversation_id(_user_id):  # noqa: ANN001
        return str(uuid4())

    class _Repo:
        def __init__(self, _db) -> None:  # noqa: ANN001
            pass

        async def get_messages_for_conversation(self, conversation_id, **kwargs):  # noqa: ANN001
            seen["kwargs"] = kwargs
            return [
                SimpleNamespace(
                    role="assistant",
                    content="<div class='lia-card'>Dentist at ten</div>",
                    created_at=None,
                ),
                SimpleNamespace(role="user", content="  what's   next  ", created_at=None),
            ]

    class _Db:
        async def __aenter__(self):  # noqa: ANN204
            return object()

        async def __aexit__(self, *exc):  # noqa: ANN002, ANN204
            return False

    monkeypatch.setattr(ccache, "get_conversation_id_cached", _conversation_id)
    monkeypatch.setattr(crepo, "ConversationRepository", _Repo)
    monkeypatch.setattr(dbsession, "get_db_context", lambda: _Db())

    lines = await _fetch_recent_exchanges(
        uuid4(),
        flatten=lambda text: text.replace("<div class='lia-card'>", "").replace("</div>", ""),
        timezone="Asia/Tokyo",
        language="en",
    )

    assert lines == ["user: what's next", "assistant: Dentist at ten"]
    assert seen["kwargs"].get("include_hidden", False) is False  # type: ignore[union-attr]


@pytest.mark.unit
async def test_each_recent_exchange_reads_with_when_it_was_written(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Lot 17: a call days after the chat must not hear « the dentist tomorrow »
    as tomorrow — each exchange carries its moment, in the person's zone and
    words, the form the agenda and reminders sections already use."""
    from datetime import UTC, datetime
    from types import SimpleNamespace
    from uuid import uuid4

    import src.domains.conversations.repository as crepo
    import src.infrastructure.database.session as dbsession
    from src.domains.telephony.self_call_context import _fetch_recent_exchanges

    tuesday = datetime(2026, 11, 10, 0, 12, tzinfo=UTC)  # 09:12 in Tokyo

    class _Repo:
        def __init__(self, _db) -> None:  # noqa: ANN001
            pass

        async def get_messages_for_conversation(self, conversation_id, **kwargs):  # noqa: ANN001
            return [
                SimpleNamespace(role="user", content="Dentist tomorrow at 10", created_at=tuesday)
            ]

    class _Db:
        async def __aenter__(self):  # noqa: ANN204
            return object()

        async def __aexit__(self, *exc):  # noqa: ANN002, ANN204
            return False

    monkeypatch.setattr(crepo, "ConversationRepository", _Repo)
    monkeypatch.setattr(dbsession, "get_db_context", lambda: _Db())

    lines = await _fetch_recent_exchanges(
        uuid4(),
        flatten=lambda text: text,
        timezone="Asia/Tokyo",
        language="en",
        conversation_id=uuid4(),
    )

    assert lines == ["[Tuesday 10 November 2026 at 09:12] user: Dentist tomorrow at 10"]


@pytest.mark.unit
def test_default_fetchers_require_the_flattener() -> None:
    """Like the memory fetcher: a caller cannot forget it and ship a voice
    that reads HTML aloud."""
    from uuid import uuid4

    from src.domains.telephony.self_call_context import default_fetchers

    async def _memories() -> list[str]:
        return []

    with pytest.raises(TypeError):
        default_fetchers(uuid4(), language="fr", timezone="UTC", memory_fetcher=_memories)  # type: ignore[call-arg]


@pytest.mark.unit
async def test_the_agenda_reads_every_owned_calendar_soonest_first(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The default says where events are created; an invitation sits in the main one."""
    from contextlib import asynccontextmanager
    from datetime import UTC, datetime, timedelta
    from typing import Any
    from unittest.mock import AsyncMock, MagicMock

    from src.domains.connectors import calendar_access

    soon = datetime.now(UTC) + timedelta(hours=1)

    def event(event_id: str, hours: int) -> dict[str, Any]:
        start = soon + timedelta(hours=hours)
        return {
            "id": event_id,
            "summary": event_id,
            "start": {"dateTime": start.isoformat()},
            "end": {"dateTime": (start + timedelta(minutes=30)).isoformat()},
        }

    held = {
        "famille": [event(f"famille-{index}", index + 1) for index in range(30)],
        "me@example.com": [event("invitation", 0)],
        "team@example.com": [event("not-mine", 0)],
    }
    client = MagicMock()
    client.list_calendars = AsyncMock(
        return_value={
            "items": [
                {"id": "me@example.com", "accessRole": "owner", "primary": True},
                {"id": "famille", "accessRole": "owner"},
                {"id": "team@example.com", "accessRole": "reader"},
            ]
        }
    )

    async def window(calendar_id: str, *_: Any, **__: Any) -> dict[str, Any]:
        return {"events": held.get(calendar_id, []), "truncated": False}

    client.list_events_window = AsyncMock(side_effect=window)

    @asynccontextmanager
    async def opened(_user_id: Any) -> Any:
        yield calendar_access.CalendarAccess(client, "famille", "google_calendar")

    monkeypatch.setattr(calendar_access, "open_active_calendar", opened)

    lines = await ctx._fetch_agenda(uuid4(), timezone="Europe/Paris", language="en")

    assert lines is not None
    assert "invitation" in lines[0] and "famille-0" in lines[1]
    assert len(lines) == ctx._MAX_LINES_PER_SECTION
    assert not any("not-mine" in line for line in lines)


@pytest.mark.unit
async def test_each_section_read_is_timed_in_one_line_of_facts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Latency lot 0 (2026-12-16): what each section cost, failed ones included,
    # in milliseconds under their keys — never a word of what they read.
    from structlog.testing import capture_logs

    _capture_recorder(monkeypatch)
    # The builder's own start, then a (start, end) pair per section, then its end.
    ticks = iter([0.0, 0.0, 0.25, 0.25, 1.75, 1.75, 1.80, 1.80])
    monkeypatch.setattr(ctx.time, "monotonic", lambda: next(ticks, 1.80))
    with capture_logs() as logs:
        await build_owner_context(
            uuid4(),
            language="en",
            rich_context_enabled=True,
            fetchers=_fetchers(
                memories=["a private memory"],
                agenda=RuntimeError("calendar down"),
                reminders=["call the bank"],
            ),
            surface="live_session",
        )
    [line] = [entry for entry in logs if entry["event"] == "owner_context_read"]
    assert line["surface"] == "live_session"
    assert line["section_ms"] == {"memories": 250, "agenda": 1500, "reminders": 50}
    assert line["failed"] == ["agenda"]
    assert line["total_ms"] == 1800
    assert "private" not in str(line) and "bank" not in str(line)
