"""Unit-suite isolation guard (audit F028): no real network in unit tests.

A unit test must never reach out to the *external network* — no real external
API (OpenAI, Perplexity, Nominatim, …). A test that does is either mislabeled or
silently depends on a third party, which produces flaky, slow runs and false
greens (a real call whose error is swallowed, then the test passes).

This autouse guard replaces ``socket.socket.connect`` for the duration of each
unit test so an accidental *external* connection fails loudly. Loopback
(``127.0.0.1`` / ``::1`` / localhost) and unix sockets are still allowed: a large
share of the current unit suite boots the app through ``TestClient``, whose
lifespan legitimately opens the local dev PostgreSQL/Redis — blocking that would
require first reclassifying those app-booting "unit" tests to integration (a
scoped F028 follow-up). Blocking the *external* network already closes the
highest-risk false-green class with a near-zero blast radius; tightening to also
forbid loopback DB/psycopg is the documented next step.

A test that genuinely needs real external I/O must opt out with
``@pytest.mark.real_io`` (and almost always belongs under ``tests/integration``).
The guard is scoped to ``tests/unit`` (this conftest's directory); the
integration suite keeps its real sessions and pools.
"""

from __future__ import annotations

import socket
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from ipaddress import ip_address
from typing import Never
from uuid import UUID

import pytest

from tests._coroutine_leak_guard import assert_no_unawaited_asyncmock

# Bind the genuine implementations once, at import time, so restoring them is
# never affected by another test having patched the class in the meantime.
_REAL_CONNECT = socket.socket.connect
_REAL_CONNECT_EX = socket.socket.connect_ex

_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "localhost", "0.0.0.0", ""})
type _SocketAddress = tuple[object, ...] | str | bytes


class UnitTestNetworkError(OSError):
    """Raised when a unit test attempts a real EXTERNAL socket connection.

    Subclasses ``OSError`` (not ``RuntimeError``) on purpose: callers like
    ``socket.create_connection`` (used by ``smtplib``) create the socket, call
    ``sock.connect()``, and only close it in an ``except OSError`` handler. A
    ``RuntimeError`` slips past that handler, leaving the just-created socket
    unclosed → an ``unclosed <socket>`` ResourceWarning (a false-green leak).
    As an ``OSError`` it is caught there, the socket is closed, and the error
    is also recorded by the guard so swallowing it cannot produce a green test.
    """


def _is_local(address: _SocketAddress) -> bool:
    """True for loopback/unix targets that unit tests may legitimately reach.

    ``address`` is ``(host, port[, ...])`` for AF_INET/AF_INET6 and a path/bytes
    for AF_UNIX; anything not clearly external is treated as local (fail-open on
    the *allow* side so the guard never breaks in-process TestClient lifespans).
    """
    if not isinstance(address, tuple) or not address:
        return True  # AF_UNIX path or unknown shape → local
    host = address[0]
    if not isinstance(host, str):
        return True
    if host in _LOOPBACK_HOSTS:
        return True
    try:
        return ip_address(host).is_loopback
    except ValueError:
        return False


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers",
        "real_io: unit test legitimately performs real external I/O — opts out "
        "of the F028 no-network guard (prefer moving it to tests/integration).",
    )
    config.addinivalue_line(
        "markers",
        "failure_verdict_correction: unit test that proves the connector failure "
        "net itself — opts out of the guard failing any corrected verdict (ADR-347).",
    )


@pytest.fixture(scope="session", autouse=True)
def _prefetch_tiktoken_encodings() -> None:
    """Warm the tiktoken BPE cache once, before the per-test network guard arms.

    ``tiktoken.get_encoding`` downloads the encoding file on first use and
    caches it on disk. On a cold machine (fresh CI runner, empty
    ``TIKTOKEN_CACHE_DIR``) that download happens in the middle of whichever
    unit test touches tiktoken first, and the F028 guard kills it — the suite
    is then green or red depending on the runner's cache, not on the code.
    Prefetching at session scope keeps the download outside any test body; on
    a warm machine this is a pure cache hit with no network at all.
    """
    import tiktoken

    for name in ("o200k_base", "cl100k_base"):
        try:
            tiktoken.get_encoding(name)
        except Exception as exc:  # offline machine with a cold cache: leave the
            # tiktoken-dependent tests to fail on the guard, but say why here.
            print(
                f"WARNING: tiktoken encoding {name!r} prefetch failed ({exc}); "
                "tiktoken-dependent unit tests will fail on the F028 guard.",
                flush=True,
            )


@pytest.fixture(autouse=True)
def _forbid_real_network(request: pytest.FixtureRequest) -> Iterator[None]:
    """Fail any unit test that opens an external socket, unless marked ``real_io``."""
    if request.node.get_closest_marker("real_io"):
        yield
        return

    attempts = 0

    def _deny(address: _SocketAddress, method: str) -> Never:
        nonlocal attempts
        attempts += 1
        raise UnitTestNetworkError(
            f"unit test '{request.node.nodeid}' attempted a real EXTERNAL network "
            f"connection to {address!r} ({method}). Mock the dependency, or move the test to "
            "tests/integration and mark it @pytest.mark.real_io (F028)."
        )

    def _guarded(self: socket.socket, address: _SocketAddress) -> None:
        if _is_local(address):
            return _REAL_CONNECT(self, address)
        _deny(address, "connect")

    def _guarded_ex(self: socket.socket, address: _SocketAddress) -> int:
        if _is_local(address):
            return _REAL_CONNECT_EX(self, address)
        _deny(address, "connect_ex")

    with pytest.MonkeyPatch.context() as socket_patch:
        socket_patch.setattr(socket.socket, "connect", _guarded)
        socket_patch.setattr(socket.socket, "connect_ex", _guarded_ex)
        yield
    if attempts:
        pytest.fail(
            f"{attempts} forbidden external connection attempt(s); application error handling "
            "does not exempt a unit test from network isolation (F028).",
            pytrace=False,
        )


@pytest.fixture(autouse=True)
def _fail_on_unawaited_asyncmock() -> Iterator[None]:
    """Fail any unit test that leaks an un-awaited AsyncMock coroutine (F028)."""
    yield from assert_no_unawaited_asyncmock()


_VERDICT_METRICS_MODULE = "src.infrastructure.observability.metrics_agents"
_VERDICT_SAMPLE = "tool_failure_verdict_corrected_total"


def _corrected_failure_verdicts() -> float:
    """Every verdict the connector failure net corrected so far in this process.

    Reads ``sys.modules`` instead of importing, like ``_restore_process_globals``:
    a test that never loads the metrics module pays one dictionary lookup.
    """
    import sys

    counter = getattr(sys.modules.get(_VERDICT_METRICS_MODULE), _VERDICT_SAMPLE, None)
    if counter is None:
        return 0.0
    return sum(
        float(sample.value)
        for family in counter.collect()
        for sample in family.samples
        if sample.name == _VERDICT_SAMPLE
    )


@pytest.fixture(autouse=True)
def _fail_on_corrected_failure_verdict(request: pytest.FixtureRequest) -> Iterator[None]:
    """Fail any unit test whose tool formatted a declared failure as a success.

    ``keep_declared_failure`` (ADR-347) corrects that verdict at the connector
    chokepoints: in production it keeps the registers honest, in a test it
    would hide the formatter defect behind a green run. The net's own tests
    opt out with ``@pytest.mark.failure_verdict_correction``.
    """
    if request.node.get_closest_marker("failure_verdict_correction"):
        yield
        return
    before = _corrected_failure_verdicts()
    yield
    if _corrected_failure_verdicts() > before:
        pytest.fail(
            f"unit test '{request.node.nodeid}' ran a connector tool whose formatter "
            "answered a payload declaring a failure with a success; the chokepoint "
            "corrected it (tool_failure_verdict_corrected_total). Fix the formatter "
            "(ADR-347)."
        )


@pytest.fixture(autouse=True)
def _mcp_failure_pauses_stay_out_of_redis(monkeypatch: pytest.MonkeyPatch) -> None:
    """A unit test that fails an MCP discovery never pauses a server in Redis.

    The pause lives in Redis and outlives the test (point 29): a unit test
    simulating a dead server under fixed ids paused that server for the next
    test — and in the developer's own dev stack. Here the real tracker pauses
    nothing; its Redis behaviour is proven by
    ``tests/integration/test_mcp_server_failure_pause.py``, and a test that
    needs a pause injects its own tracker into the pool.
    """
    from src.infrastructure.mcp.rate_limit import MCPServerFailures

    async def _never_paused(self: MCPServerFailures, key: tuple[UUID, UUID]) -> float:
        return 0.0

    async def _forget(self: MCPServerFailures, key: tuple[UUID, UUID]) -> None:
        return None

    monkeypatch.setattr(MCPServerFailures, "remaining", _never_paused)
    monkeypatch.setattr(MCPServerFailures, "record", _never_paused)
    monkeypatch.setattr(MCPServerFailures, "clear", _forget)


@pytest.fixture(autouse=True)
def _owner_identity_reads_no_database(monkeypatch: pytest.MonkeyPatch) -> None:
    """Who the person is is read from no database in a unit test (ADR-412).

    Every reader that tells a model who the person is opens a short session of its own
    (``load_owner_identity``): unguarded, a unit test reached the developer's own
    database and read whatever account its fixed ids named. Here that session knows no
    account, so the identity is empty, as for an unknown one. A test that needs the
    person installs one (``tests/helpers/owner_identity.install_owner_identity``); the
    reader itself is proven on PostgreSQL in ``tests/integration``.
    """
    from src.infrastructure import owner_identity_reader

    class _NoRow:
        def one_or_none(self) -> None:
            return None

    class _NoAccount:
        async def execute(self, statement: object) -> _NoRow:
            return _NoRow()

    @asynccontextmanager
    async def _session() -> AsyncIterator[_NoAccount]:
        yield _NoAccount()

    monkeypatch.setattr(owner_identity_reader, "get_db_context", _session)


@pytest.fixture(autouse=True)
async def _close_real_io_on_test_loop(_forbid_real_network: None) -> AsyncIterator[None]:
    """Close real loopback DB/Redis opened DURING an async unit test, on its loop.

    A unit test that invokes real code touching the process singletons — a
    ``@rate_limit`` tool (get_rate_limiter → get_redis_cache), a session
    invalidation, the proactive runner (get_db_context) — opens a real
    loopback PostgreSQL/Redis connection on THIS test's event loop (loopback is
    allowed by the no-external-network guard). Left open, it lingers on the
    module engine pool / Redis singleton bound to this loop; once the loop
    closes it finalizes as an unclosed socket → ``PytestUnraisableException-
    Warning`` (now a hard error), a false green hiding leaked resources.

    Closing here — an ASYNC teardown, so it runs on the SAME loop the
    connection was opened on (unlike a fresh ``asyncio.run`` loop, which cannot
    cleanly close an asyncpg/redis connection bound to another loop) — releases
    the sockets deterministically. It is a no-op for the ~99% of unit tests
    that never connect: two ``is None`` checks and two pool counter reads.

    (Sync TestClient tests that open connections on an internal portal loop —
    e.g. the /health smoke — are handled at their own site instead, since this
    async teardown does not run on that portal loop.)
    """
    yield

    from contextlib import suppress

    from src.infrastructure.cache import redis as _redis_mod
    from src.infrastructure.cache.redis import close_redis
    from src.infrastructure.database.session import close_db, engine

    if _redis_mod._redis_cache is not None or _redis_mod._redis_session is not None:
        with suppress(Exception):
            await close_redis()

    pool = engine.sync_engine.pool
    if getattr(pool, "checkedin", lambda: 0)() or getattr(pool, "checkedout", lambda: 0)():
        with suppress(Exception):
            await close_db()


# --------------------------------------------------------------------------- #
# Process-global isolation: a test puts back what it replaced.                  #
# --------------------------------------------------------------------------- #

#: Seams a domain calls and an adapter INSTALLS at import time (ADR-263,
#: ADR-270, ADR-276 lot 5). Each is one module-level name, replaced by the
#: adapter at boot and by mocks in tests.
_INSTALLED_SEAMS: tuple[tuple[str, str], ...] = (
    ("src.domains.shared.proactive_sink", "_notifier"),
    ("src.domains.shared.consultation_sink", "_sink"),
    ("src.domains.shared.consultation_sink", "_collector_factory"),
    ("src.domains.shared.peer_release_sink", "_releaser"),
    ("src.domains.shared.action_sink", "_recorder"),
    ("src.domains.shared.inbox_moves", "_listener"),
    ("src.domains.shared.lia_own_mail", "_reader"),
    ("src.domains.shared.connector_unlink", "_parts"),
    # The boot installs the catalogue here (``set_global_registry``), and every native
    # invocation's fresh capability admission reads it: a registry a test left behind
    # sent the next file's real tools to the database (lot 4 qualification, 2026-11-30).
    ("src.domains.agents.registry.agent_registry", "_global_registry"),
)

#: Seams a unit test starts MUTE, whatever another module installed: the action
#: register's real implementation claims in the database, and a unit test that
#: only meant to send an e-mail must never reach it (measured 2026-09-27: 54
#: tests took 110 s on connection attempts once another file had imported it).
#: A test that wants a register installs one of its own.
_MUTED_SEAMS: tuple[tuple[str, str, str], ...] = (
    ("src.domains.shared.action_sink", "_recorder", "_IGNORE"),
    # The inbox analysis' listener writes its rows in the database (2026-12-03): a test that
    # only meant to move a mail never reaches it.
    ("src.domains.shared.inbox_moves", "_listener", "_NOBODY"),
    # The reader of LIA's own mailbox address reads the connector in the database
    # (2026-12-24): a test that only meant to list a mailbox never reaches it.
    ("src.domains.shared.lia_own_mail", "_reader", "_NOBODY"),
    # What a domain removes with a connector deletes its rows in the database
    # (2026-12-24): a test that only meant to unlink a connector never reaches it.
    ("src.domains.shared.connector_unlink", "_parts", "_NOBODY"),
)

#: Per-conversation in-memory stores: a dict keyed by conversation id, shared by
#: the whole process. Two test modules legitimately use the same ids.
_CONVERSATION_STORES: tuple[tuple[str, str], ...] = (
    ("src.domains.document_generation.document_store", "_pending_documents"),
    ("src.domains.image_generation.image_store", "_pending_images"),
    ("src.domains.skills.proposals", "_pending_proposals"),
)


@pytest.fixture(autouse=True)
def _restore_process_globals() -> Iterator[None]:
    """Put back every process global a unit test replaced or filled.

    Two failures on the same run made the case (2026-09-10): the boot guard for
    the notification seam raised because another module had reset that seam to
    its mute default, and the document store returned a slide deck a simulation
    in a different file had left under the same conversation id. Both tests pass
    alone; both fail when ``--dist loadscope`` puts the two modules on one
    worker, under an order ``pytest-randomly`` picks afresh each run.

    Restoring belongs HERE rather than in each test module: the leak is a
    property of the global, not of the test that happened to touch it, and a
    per-module fixture protects only the module that remembered to write one.

    The fixture reads ``sys.modules`` instead of importing: a test that never
    loads these modules pays four dictionary lookups and nothing else.
    """
    import sys

    before = [
        (module, name, getattr(module, name))
        for path, name in _INSTALLED_SEAMS
        if (module := sys.modules.get(path)) is not None and hasattr(module, name)
    ]
    for path, name in _CONVERSATION_STORES:
        store = getattr(sys.modules.get(path), name, None)
        if store is not None:
            store.clear()
    for path, name, mute in _MUTED_SEAMS:
        module = sys.modules.get(path)
        if module is not None:
            setattr(module, name, getattr(module, mute))

    try:
        yield
    finally:
        for module, name, value in before:
            setattr(module, name, value)
        for path, name in _CONVERSATION_STORES:
            store = getattr(sys.modules.get(path), name, None)
            if store is not None:
                store.clear()
