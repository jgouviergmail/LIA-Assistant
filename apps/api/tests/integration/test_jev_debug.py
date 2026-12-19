"""Native traces use real leases, encrypted Redis storage and authenticated readers."""

import asyncio
import os
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import asynccontextmanager, contextmanager
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import DEBUG_OBSERVATION_TOKEN_HEADER
from src.core.conversation_source import InvocationSource, conversation_source_scope
from src.core.conversation_target import ConversationKind, ConversationRef
from src.core.debug_observation import install_observer, jev_observation_scope
from src.domains.llm_config.jev_registry import JEV_USAGES, JevUsage
from src.domains.users.models import User
from src.infrastructure.debug_observation.control import ObservationController
from src.infrastructure.debug_observation.feed import events
from src.infrastructure.debug_observation.presence import Lease, PresenceStore
from src.infrastructure.llm import jev_debug_store as native
from src.infrastructure.llm.jev_debug_models import (
    TRACE_LIMIT,
    TRACE_TTL_SECONDS,
    JevCallTrace,
    context_preview,
)
from src.infrastructure.llm.typesafe_client import ChoiceAnswer, ChoiceQuestion, DecisionUsage
from tests.helpers.debug_observation import observing
from tests.redis_test_url import validated_test_redis_url

pytestmark = pytest.mark.integration


@pytest.fixture
def presence_factory() -> Callable[[], PresenceStore]:
    url = validated_test_redis_url(os.environ.get("TEST_REDIS_URL"))
    assert url is not None
    prefix = f"debug-test:{uuid4()}"

    def store() -> PresenceStore:
        return PresenceStore(Redis.from_url(url, decode_responses=True), prefix=prefix)

    return store


@pytest.fixture
async def presence(
    monkeypatch: pytest.MonkeyPatch, presence_factory: Callable[[], PresenceStore]
) -> AsyncIterator[PresenceStore]:
    monkeypatch.setattr(native, "new_store", presence_factory)
    monkeypatch.setattr("src.domains.agents.api.debug_router.new_store", presence_factory)
    owned = presence_factory()
    try:
        yield owned
    finally:
        keys = [key async for key in owned.client.scan_iter(match=f"{owned.prefix}:*")]
        if keys:
            await owned.client.delete(*keys)
        await owned.client.aclose()


def discussion(owner: UUID) -> ConversationRef:
    """A discussion of ``owner`` whose work makes a test's native calls."""
    return ConversationRef(owner, uuid4(), ConversationKind.MAIN, 1, uuid4())


def view(target: ConversationRef) -> str:
    """The discussion's JEV view: where its calls are filed and sent."""
    return jev_observation_scope(target.id, target.revision)


@contextmanager
def work_of(target: ConversationRef) -> Iterator[None]:
    """Run as the discussion's turn does: its native calls belong to its view."""
    with conversation_source_scope(InvocationSource(target, "run", "stream")):
        yield


def trace(scope: str | None = None) -> JevCallTrace:
    return JevCallTrace(
        id=uuid4(),
        run_id="run",
        caller="meeting_template_selection",
        usage="meeting_template",
        started_at=datetime.now(UTC),
        requested_model="jev",
        context=context_preview("private transcript"),
        scope=scope,
    )


def native_calls_in(chunk: str) -> list[JevCallTrace]:
    """Read native SSE frames independently of how the transport groups them."""
    return [
        JevCallTrace.model_validate_json(frame.split("data: ", 1)[1])
        for frame in chunk.split("\n\n")
        if "event: jev_call\n" in frame
    ]


async def test_attached_viewers_receive_35_calls_before_first_history_read(
    presence: PresenceStore, presence_factory: Callable[[], PresenceStore]
) -> None:
    owner = uuid4()
    shown, other_discussion = discussion(owner), discussion(owner)
    viewers = [
        Lease(str(uuid4()), str(owner), str(uuid4()), view(shown)),
        Lease(str(uuid4()), str(owner), str(uuid4()), view(shown)),
        # Another account, and another discussion of the same account: neither
        # receives a copy.
        Lease(str(uuid4()), str(uuid4()), str(uuid4()), view(discussion(uuid4()))),
        Lease(str(uuid4()), str(owner), str(uuid4()), view(other_discussion)),
    ]
    for viewer in viewers:
        # An account opens two viewers a second: the third waits for the next second.
        async with asyncio.timeout(5):
            while (reserved := await presence.change(viewer, "reserve")) == "rate_limited":
                await asyncio.sleep(0.1)
        assert reserved == "reserved"
        assert await presence.change(viewer, "activate") == "active"
    question = ChoiceQuestion(instructions="Choose a category", criteria={"a": "A", "b": "B"})
    calls: list[JevCallTrace] = []
    controller = ObservationController(presence_factory)
    controller.native_writer = native.write_observed_trace
    install_observer(controller)
    stream = events(presence_factory(), viewers[0])
    try:
        assert "event: attached" in await anext(stream)
        controller.wake()
        async with asyncio.timeout(5):
            while not controller.active(str(owner), view(shown)):
                await asyncio.sleep(0.01)
        for index in range(35):
            with work_of(shown):
                call = await native.begin_trace(
                    user_id=owner,
                    usage=JevUsage.EVENT_CLASSIFICATION,
                    run_id="one-run",
                    model="jev",
                    state={"input": f"private transcript {index}"},
                    question=question,
                )
            assert call is not None
            calls.append(call)
            await native.record_action(owner, call, action="preview", outcome="success")
        expected_frames = 2 * len(calls)
        async with asyncio.timeout(5):
            while (
                await presence.client.xlen(presence.feed_key(viewers[0].member)) < expected_frames
            ):
                await asyncio.sleep(0.01)
        assert len((await native.read_traces(owner, view(shown))).calls) == TRACE_LIMIT
        assert not (await native.read_traces(owner, view(other_discussion))).calls
        assert await presence.client.xlen(presence.feed_key(viewers[1].member)) == expected_frames
        assert not await presence.client.exists(presence.feed_key(viewers[2].member))
        assert not await presence.client.exists(presence.feed_key(viewers[3].member))
        rows = await presence.client.xrange(presence.feed_key(viewers[0].member))
        assert rows and len(rows) == expected_frames
        for _, fields in rows:
            assert fields and isinstance(fields["body"], str)
            assert "private transcript" not in fields["body"]
        received: list[JevCallTrace] = []
        async with asyncio.timeout(3):
            while len(received) < expected_frames:
                received.extend(native_calls_in(await anext(stream)))
        assert [(row.id, row.action) for row in received] == [
            (call.id, action) for call in calls for action in ("pending", "preview")
        ]
        assert all("private transcript" in row.context.text for row in received)
    finally:
        install_observer(None)
        await controller.stop()
        await stream.aclose()
        await presence.client.delete(*native.trace_keys(owner, view(shown)))


async def test_native_gap_counts_unread_calls_and_closing_stops_a_paused_reader(
    presence: PresenceStore,
    presence_factory: Callable[[], PresenceStore],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(native, "DEBUG_OBSERVATION_BUFFER_EVENTS", 2)
    owner = uuid4()
    viewer = Lease(str(uuid4()), str(owner), str(uuid4()), view(discussion(owner)))
    await presence.change(viewer, "reserve")
    await presence.change(viewer, "activate")
    stream = events(presence_factory(), viewer)
    calls = [trace() for _ in range(6)]

    async def write(call: JevCallTrace) -> None:
        assert await native.write_observed_trace(presence, viewer, call.model_dump_json())

    try:
        async with asyncio.timeout(4):
            assert "event: attached" in await anext(stream)
            await write(calls[0])
            assert [c.id for c in native_calls_in(await anext(stream))] == [calls[0].id]
            for call in calls[1:4]:
                await write(call)
            delivered: list[JevCallTrace] = []
            chunks: list[str] = []
            while len(delivered) < 2:
                chunk = await anext(stream)
                chunks.append(chunk)
                delivered.extend(native_calls_in(chunk))
            assert "".join(chunks).count('event: gap\ndata: {"dropped": 1}') == 1
            assert [c.id for c in delivered] == [calls[2].id, calls[3].id]
            for call in calls[4:]:
                await write(call)
            while not native_calls_in(await anext(stream)):
                continue
            await presence.change(viewer, "close")
            assert not [c async for chunk in stream for c in native_calls_in(chunk)]
    finally:
        await stream.aclose()
        await presence.client.delete(*native.trace_keys(owner, viewer.scope))


@pytest.mark.parametrize("usage", list(JevUsage))
async def test_five_concurrent_calls_of_every_usage_keep_five_distinct_records(
    presence: PresenceStore,
    usage: JevUsage,
) -> None:
    owner = uuid4()
    lease = Lease(str(uuid4()), str(owner), str(uuid4()), view(discussion(owner)))
    await presence.change(lease, "reserve")
    await presence.change(lease, "activate")
    entries = [
        trace().model_copy(
            update={"usage": usage.value, "caller": JEV_USAGES[usage].llm_type, "question_count": 1}
        )
        for _ in range(5)
    ]
    try:
        for values, expected in (
            (entries, True),
            ([entry.model_copy(update={"action": "preview"}) for entry in reversed(entries)], True),
            (entries, False),
        ):
            written = await asyncio.gather(
                *(
                    native.write_trace(
                        owner,
                        entry,
                        store=presence,
                        lease_key=presence.key(lease.member),
                        scope=lease.scope,
                    )
                    for entry in values
                )
            )
            assert written == [expected] * len(entries)
        page = await native.read_traces(owner, lease.scope)
        assert {entry.id for entry in page.calls} == {entry.id for entry in entries}
        assert all(entry.action == "preview" and entry.question_count == 1 for entry in page.calls)
        await presence.change(lease, "close")
        assert not await native.write_trace(
            owner,
            trace(),
            store=presence,
            lease_key=presence.key(lease.member),
            scope=lease.scope,
        )
        assert len((await native.read_traces(owner, lease.scope)).calls) == 5
    finally:
        await presence.client.delete(*native.trace_keys(owner, lease.scope))


async def test_native_writer_checks_presence_and_retains_finality_encryption_and_bounds(
    presence: PresenceStore,
) -> None:
    owner, other = uuid4(), uuid4()
    shown = view(discussion(owner))
    lease = Lease(str(uuid4()), str(owner), str(uuid4()), shown)
    entry = trace(shown)
    key = presence.key(lease.member)

    async def write(value: JevCallTrace, scope: str = shown) -> bool:
        return await native.write_trace(owner, value, store=presence, lease_key=key, scope=scope)

    try:
        assert not await write(entry)
        assert await presence.change(lease, "reserve") == "reserved"
        assert not await write(entry)
        assert await presence.change(lease, "activate") == "active"
        assert await write(entry)
        # A lease writes only its own view, never another discussion's.
        assert not await write(entry, view(discussion(owner)))
        with observing(owner_id=owner) as probe:
            await native.record_action(
                owner,
                entry,
                action="observed",
                outcome="success",
                observed_result=(
                    "extraction_proposal",
                    context_preview({"actions": ["private extractor proposal"]}),
                ),
            )
        assert await native.write_observed_trace(presence, lease, probe.bodies[-1])
        page = await native.read_traces(owner, shown)
        assert page.calls[0].action == "observed"
        assert page.calls[0].observed_result is not None
        assert page.calls[0].observed_result_origin == "extraction_proposal"
        assert "private extractor proposal" in page.calls[0].observed_result.text
        assert await write(entry.model_copy(update={"action": "selected"}))
        await write(entry)  # Pending cannot overwrite a final consumer action.
        assert (await native.read_traces(owner, shown)).calls[0].action == "selected"
        assert not (await native.read_traces(other, shown)).calls
        values = await presence.client.hvals(native.trace_keys(owner, shown)[0])
        assert values and all("private" not in value for value in values)
        deadline = await presence.client.hpexpiretime(
            native.trace_keys(owner, shown)[0], str(entry.id)
        )
        assert deadline == [int((entry.started_at.timestamp() + TRACE_TTL_SECONDS) * 1000)]
        await presence.client.delete(*native.trace_keys(owner, shown))
        old = entry.model_copy(update={"started_at": entry.started_at - timedelta(hours=2)})
        await write(old)
        await write(old.model_copy(update={"action": "selected"}))
        assert not (await native.read_traces(owner, shown)).calls
        for index in range(TRACE_LIMIT + 5):
            await write(
                entry.model_copy(
                    update={
                        "id": uuid4(),
                        "run_id": f"run-{index}",
                        "started_at": entry.started_at + timedelta(milliseconds=index),
                    }
                )
            )
        page = await native.read_traces(owner, shown)
        assert len(page.calls) == TRACE_LIMIT and page.calls[0].run_id == f"run-{TRACE_LIMIT + 4}"
        await presence.change(lease, "close")
        assert not await write(entry)
    finally:
        await presence.client.delete(
            *native.trace_keys(owner, shown), *native.trace_keys(other, shown)
        )


def calls_of(target: ConversationRef) -> str:
    """The history route of one discussion's JEV view."""
    return (
        f"/api/v1/debug/jev?conversation_id={target.id}" f"&conversation_revision={target.revision}"
    )


async def test_anonymous_cannot_read_jev_context(async_client: AsyncClient) -> None:
    assert (await async_client.get(calls_of(discussion(uuid4())))).status_code == 401


async def test_disabled_debug_panel_cannot_read_context(
    authenticated_client: tuple[AsyncClient, User],
) -> None:
    client, user = authenticated_client
    assert (await client.get(calls_of(discussion(user.id)))).status_code == 403


async def test_real_session_read_ownership_and_permission_revocation_closes_the_lease(
    admin_client: tuple[AsyncClient, User],
    presence: PresenceStore,
    presence_factory: Callable[[], PresenceStore],
    monkeypatch: pytest.MonkeyPatch,
    async_session: AsyncSession,
) -> None:
    from unittest.mock import AsyncMock

    @asynccontextmanager
    async def session() -> AsyncIterator[AsyncSession]:
        # Share the fixture's external transaction, not its ORM session. Auth
        # still queries PostgreSQL and closes/detaches before the route runs.
        async with AsyncSession(
            bind=async_session.bind,
            expire_on_commit=False,
            join_transaction_mode="create_savepoint",
        ) as db:
            yield db

    monkeypatch.setattr("src.core.session_dependencies.get_db_context", session)
    monkeypatch.setattr("src.infrastructure.database.get_db_context", session)
    # The reservation resolves its discussion in the same transaction.
    monkeypatch.setattr("src.domains.agents.api.run_controls.get_db_context", session)

    from src.domains.conversations.catalogue_service import ConversationCatalogueService

    client, owner = admin_client
    enabled = await client.put("/api/v1/admin/system-settings/debug-panel", json={"enabled": True})
    assert enabled.status_code == 200
    async with session() as db:
        shown = await ConversationCatalogueService(db).ensure_primary(owner.id)
        await db.commit()
    reserved = await client.post(
        "/api/v1/debug/observations",
        json={
            "kind": "jev",
            "operation_id": str(uuid4()),
            "conversation_id": str(shown.id),
            "conversation_revision": shown.revision,
        },
    )
    assert reserved.status_code == 200
    body = reserved.json()
    # The JEV view is the discussion's own.
    assert (body["conversation_id"], body["conversation_revision"]) == (
        str(shown.id),
        shown.revision,
    )
    lease = await presence.authorize(str(owner.id), body["id"], body["token"])
    assert lease is not None
    assert await presence.change(lease, "activate") == "active"
    assert lease.scope == view(shown)
    entry = trace()
    controller = ObservationController(presence_factory)
    controller.native_writer = native.write_observed_trace
    install_observer(controller)
    try:
        controller.wake()
        async with asyncio.timeout(5):
            while not controller.active(str(owner.id), lease.scope):
                await asyncio.sleep(0.01)
        question = ChoiceQuestion(instructions="Choose.", criteria={"a": "A", "none": "None"})
        with work_of(shown):
            started = await native.begin_trace(
                user_id=owner.id,
                usage=JevUsage.MEETING_TEMPLATE,
                run_id="run",
                model="synthetic",
                state={"input": "Synthetic native context"},
                question=question,
            )
        assert started is not None
        finished = await native.finish_trace(
            owner.id,
            started,
            answer=ChoiceAnswer(
                type="choice", choice="a", confidence=1.0, probabilities={"a": 1.0, "none": 0.0}
            ),
            question=question,
            reported_model="synthetic",
            duration_ms=25,
            outcome="success",
            action="selected",
            status_code=200,
            counters=DecisionUsage(input_tokens=42, output_tokens=2),
            cost_eur=0.001,
        )
        assert finished is not None
        entry = finished
        async with asyncio.timeout(5):
            while not any(
                call.action == "selected"
                for call in (await native.read_traces(owner.id, lease.scope)).calls
            ):
                await asyncio.sleep(0.01)
        response = await client.get(f"{calls_of(shown)}&user_id={uuid4()}")
        assert response.status_code == 200 and response.headers["Cache-Control"] == "no-store"
        assert [row["id"] for row in response.json()["calls"]] == [str(entry.id)]
        row = response.json()["calls"][0]
        assert "Synthetic native context" in row["context"]["text"]
        assert row["response"]["choice"] == "a"
        assert (row["input_tokens"], row["output_tokens"], row["cost_eur"]) == (42, 2, 0.001)
        # Another discussion's coordinates read that discussion's calls: none here.
        elsewhere = await client.get(calls_of(discussion(owner.id)))
        assert elsewhere.status_code == 200 and elsewhere.json()["calls"] == []
        # The discussion is named: a read without it is refused.
        assert (await client.get("/api/v1/debug/jev")).status_code == 422
        with monkeypatch.context() as broken:
            broken.setattr(
                "src.domains.llm_config.jev_debug_router.read_traces",
                AsyncMock(side_effect=ConnectionError("private-provider-body")),
            )
            response = await client.get(calls_of(shown))
            assert response.status_code == 503 and "private-provider-body" not in response.text
        disabled = await client.put(
            "/api/v1/admin/system-settings/debug-panel", json={"enabled": False}
        )
        assert disabled.status_code == 200
        renewed = await client.patch(
            f"/api/v1/debug/observations/{lease.id}",
            json={"sequence": 2},
            headers={DEBUG_OBSERVATION_TOKEN_HEADER: lease.token},
        )
        assert renewed.status_code == 403
        assert await presence.read(lease.member) is None
        assert not await native.write_observed_trace(presence, lease, entry.model_dump_json())
        assert (await client.get(calls_of(shown))).status_code == 403
    finally:
        install_observer(None)
        await controller.stop()
        await presence.client.delete(*native.trace_keys(owner.id, lease.scope))
