"""What an administrator does from the Operations screen (ADR-408).

Reads: the declared hosts and the credential's state; what a host's kit says
of itself; the runs' journal. Acts: set or remove the credential; run a host's
self-test now; install the CLI's newest native build, or a named version; close
a run no pass will ever close.

Three rules hold for all of them:

- a host that cannot be read, or that refuses, is an ANSWER — a state and a
  bounded code — never an exception: the screen says why, in the
  administrator's language;
- no session and no transaction is held while a host is asked (ADR-304): each
  write is a short transaction of its own, and nothing waits for a host longer
  than a request may (``DEVOPS_ADMIN_WAIT_SECONDS``);
- an act on a host leaves its line in the admin audit log BEFORE the host is
  asked: an act can fail, it cannot go unrecorded. A line carries facts — a
  host's name, a kind, a version — never a secret.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Final, Literal, Protocol
from uuid import UUID

import structlog

from src.core.constants import DEVOPS_ADMIN_WAIT_SECONDS, DEVOPS_GATE_PROTOCOL
from src.core.pagination_helpers import get_pagination_params
from src.domains.devops.credentials import (
    CredentialKind,
    CredentialState,
    clear_credential,
    credential_state,
    store_credential,
)
from src.domains.devops.host_info import HardRule, HostInfo, SelfTestRecord, read_info
from src.domains.devops.journal import (
    RunDetail,
    RunLine,
    Waiting,
    count_waiting,
    read_run,
    read_runs_page,
)
from src.domains.devops.recovery import OperatorClose, close_by_operator
from src.domains.devops.servers import DevOpsServer, ServerRegistry, configured_servers
from src.domains.devops.service import (
    SELFTEST_FAILED,
    DevOpsRunService,
    GatePort,
    RunNotStarted,
    gate_of,
)
from src.domains.users.models import AdminAuditLog
from src.infrastructure.database.session import get_db_context
from src.infrastructure.database.worker_liveness import SessionFactory
from src.infrastructure.devops.gate import (
    CODE_PROTOCOL,
    CODE_TIMEOUT,
    GateError,
    GateRefusal,
    GateUnreachable,
)

logger = structlog.get_logger(__name__)

#: The kit installed on the host speaks another protocol than this API.
PROTOCOL_MISMATCH: Final = "protocol_mismatch"
#: A run or an update already holds the host.
BUSY: Final = "busy"
#: The CLI's install of a version ended with an error; the CLI still starts.
CLI_ERROR: Final = "cli_error"
#: After an update, the CLI no longer states its version: nothing runs on that host.
CLI_UNUSABLE: Final = "cli_unusable"
#: The shape of a failure code a kit states, as a verdict's (``verdict.GateVerdict``).
_KIT_CODE: Final = re.compile(r"[a-z_]{1,32}")

_AUDIT_RESOURCE: Final = "devops"

SelfTestState = Literal["passed", "failed", "pending"]
CliUpdateState = Literal["updated", "failed", "unknown"]


class GateFactory(Protocol):
    """How a host's gate is reached, with the time one answer may take."""

    def __call__(self, server: DevOpsServer, timeout_seconds: float | None = None) -> GatePort:
        """A gate to ``server``; the deployment's timeout when none is given."""
        ...


class UnknownServer(Exception):
    """No host of that name is declared."""


@dataclass(frozen=True, slots=True)
class Actor:
    """The administrator behind a request, as the audit log names them.

    Attributes:
        user_id: The administrator.
        ip_address: Where the request came from.
        user_agent: What sent it.
    """

    user_id: UUID
    ip_address: str | None
    user_agent: str | None


@dataclass(frozen=True, slots=True)
class Overview:
    """What is declared and set, with no host asked.

    Attributes:
        servers: The declared hosts, in the declared order.
        defect: Why the declaration was set aside; None when it is usable.
        defect_fields: The names of the fields at fault — never their values.
        credential: The state of what the CLI authenticates with.
        waiting: The open runs and the outcomes nobody was told.
    """

    servers: tuple[DevOpsServer, ...]
    defect: str | None
    defect_fields: tuple[str, ...]
    credential: CredentialState
    waiting: Waiting


@dataclass(frozen=True, slots=True)
class HostReading:
    """What a host's kit says of itself, or why it could not be read.

    Attributes:
        server: The host's name.
        error_code: Why the host could not be read, or why what it says is not
            trusted further (another protocol); None for a full reading.
        kit: The installed kit, by fingerprint.
        cli_version: The CLI installed on the host.
        pinned_cli_version: The CLI version the kit was measured on.
        ready: Whether this kit passed its self-test on this CLI.
        busy: Whether a run or an update holds the host.
        selftest: The last self-test the host remembers.
        read_rules: What runs with no approval: the programs the kit's read judge reads.
        hard_rules: What no approval lifts.
    """

    server: str
    error_code: str | None = None
    kit: str | None = None
    cli_version: str | None = None
    pinned_cli_version: str | None = None
    ready: bool = False
    busy: bool = False
    selftest: SelfTestRecord | None = None
    read_rules: tuple[str, ...] = ()
    hard_rules: tuple[HardRule, ...] = ()


@dataclass(frozen=True, slots=True)
class SelfTestOutcome:
    """What a self-test asked from the screen came to.

    Attributes:
        state: ``passed``; ``failed`` (with why); ``pending`` when the request
            stopped waiting first — the canaries go on, and the journal says.
        error_code: Why it failed: the code that kept it from starting, the
            failure of its own run, or ``selftest_failed`` when a rule did not hold.
        run_id: Its run in the journal; None when nothing was recorded.
        checks: Each rule, by name.
        not_attempted: The canaries the model never tried.
    """

    state: SelfTestState
    error_code: str | None = None
    run_id: UUID | None = None
    checks: dict[str, bool] = field(default_factory=dict)
    not_attempted: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class CliUpdate:
    """What an update of the CLI came to.

    Attributes:
        state: ``updated``; ``failed`` (with why); ``unknown`` when the host had
            not answered when the request stopped waiting — the CLI goes on
            updating itself, and the host is read again.
        error_code: Why it failed.
        before: The CLI version before.
        after: The CLI version after; None while unknown.
        detail: The CLI's own last words about its update.
    """

    state: CliUpdateState
    error_code: str | None = None
    before: str | None = None
    after: str | None = None
    detail: str = ""


@dataclass(frozen=True, slots=True)
class RunPage:
    """A page of the journal.

    Attributes:
        lines: The page's runs, newest first.
        total: The exact count of what the page was taken from.
        page: The page served (1-indexed), inside the bounds.
        page_size: Its size, inside the bounds.
    """

    lines: list[RunLine]
    total: int
    page: int
    page_size: int


def _entry(
    actor: Actor, action: str, *, details: dict[str, Any], resource_id: UUID | None = None
) -> AdminAuditLog:
    return AdminAuditLog(
        admin_user_id=actor.user_id,
        action=action,
        resource_type=_AUDIT_RESOURCE,
        resource_id=resource_id,
        details=details,
        ip_address=actor.ip_address,
        user_agent=actor.user_agent,
    )


def _self_test_failure(code: str) -> SelfTestOutcome:
    return SelfTestOutcome(state="failed", error_code=code)


def _update_failure(code: str, *, before: str | None = None) -> CliUpdate:
    return CliUpdate(state="failed", error_code=code, before=before)


class DevOpsAdminService:
    """The Operations screen's readings and acts."""

    def __init__(
        self,
        *,
        gate_for: GateFactory = gate_of,
        sessions: SessionFactory = get_db_context,
        servers: Callable[[], ServerRegistry] = configured_servers,
    ) -> None:
        """Bind the service.

        Args:
            gate_for: How a host's gate is reached.
            sessions: A short transaction, committed when it is left.
            servers: The declared hosts.
        """
        self._gate_for = gate_for
        self._sessions = sessions
        self._servers = servers
        self._runs = DevOpsRunService(gate_for=gate_for, sessions=sessions)

    async def overview(self) -> Overview:
        """What is declared and set. No host is asked.

        Returns:
            The hosts, the declaration's defect if any, the credential's state
            and what waits in the journal.
        """
        registry = self._servers()
        async with self._sessions() as db:
            credential = await credential_state(db)
            waiting = await count_waiting(db)
        return Overview(
            servers=registry.servers,
            defect=registry.defect,
            defect_fields=registry.fields,
            credential=credential,
            waiting=waiting,
        )

    async def host(self, name: str) -> HostReading:
        """What a host's kit says of itself.

        Args:
            name: The host's name.

        Returns:
            The reading, or the code of why the host could not be read.

        Raises:
            UnknownServer: No host of that name is declared.
        """
        server = self._server(name)
        said = await self._info(self._gate_for(server))
        if isinstance(said, str):
            return HostReading(server=server.name, error_code=said)
        if said.protocol != DEVOPS_GATE_PROTOCOL:
            # A kit of another protocol is named, and nothing more of it is trusted.
            return HostReading(
                server=server.name,
                error_code=PROTOCOL_MISMATCH,
                kit=said.kit,
                cli_version=said.cli_version,
                pinned_cli_version=said.pinned_cli_version,
            )
        return HostReading(
            server=server.name,
            kit=said.kit,
            cli_version=said.cli_version,
            pinned_cli_version=said.pinned_cli_version,
            ready=said.ready,
            busy=said.busy,
            selftest=said.selftest,
            read_rules=said.policy.read_allow,
            hard_rules=said.policy.hard,
        )

    async def set_credential(
        self, actor: Actor, *, kind: CredentialKind, value: str
    ) -> CredentialState:
        """Set what the CLI authenticates with, replacing the one before.

        The change and its audit line are one transaction.

        Args:
            actor: The administrator.
            kind: A subscription token or an API key.
            value: The secret, stored encrypted and never returned.

        Returns:
            The credential's new state.
        """
        async with self._sessions() as db:
            await store_credential(db, kind=kind, value=value, updated_by=actor.user_id)
            db.add(_entry(actor, "devops_credential_set", details={"kind": kind}))
            state = await credential_state(db)
        logger.info("devops_credential_set", kind=kind, admin_user_id=str(actor.user_id))
        return state

    async def clear_credential(self, actor: Actor) -> CredentialState:
        """Remove the administrator's credential: the environment's, if any, is used again.

        Args:
            actor: The administrator.

        Returns:
            The credential's new state.
        """
        async with self._sessions() as db:
            await clear_credential(db)
            db.add(_entry(actor, "devops_credential_cleared", details={}))
            state = await credential_state(db)
        logger.info("devops_credential_cleared", admin_user_id=str(actor.user_id))
        return state

    async def self_test(self, actor: Actor, name: str) -> SelfTestOutcome:
        """Run a host's self-test now.

        Args:
            actor: The administrator.
            name: The host's name.

        Returns:
            What it came to — pending when the request stopped waiting first.

        Raises:
            UnknownServer: No host of that name is declared.
        """
        server = self._server(name)
        await self._audit(actor, "devops_selftest_requested", details={"server": server.name})
        try:
            outcome = await self._runs.self_test(
                user_id=actor.user_id, server=server, wait_seconds=DEVOPS_ADMIN_WAIT_SECONDS
            )
        except RunNotStarted as refusal:
            return _self_test_failure(refusal.code)
        if not outcome.settled:
            return SelfTestOutcome(state="pending", run_id=outcome.run_id)
        measured = outcome.selftest
        passed = measured is not None and measured.passed
        return SelfTestOutcome(
            state="passed" if passed else "failed",
            error_code=None if passed else outcome.error_code or SELFTEST_FAILED,
            run_id=outcome.run_id,
            checks=dict(measured.checks) if measured is not None else {},
            not_attempted=measured.not_attempted if measured is not None else (),
        )

    async def update_cli(self, actor: Actor, name: str, *, version: str | None) -> CliUpdate:
        """Install the CLI's newest native build on a host, or a named version.

        The host is read first, on a short wait: a host that is away, busy or
        of another protocol is not asked to act. The next task then waits for a
        self-test on the new version — the kit's own rule.

        Args:
            actor: The administrator.
            name: The host's name.
            version: The version to install; the newest when None.

        Returns:
            What it came to — unknown when the host had not answered in time.

        Raises:
            UnknownServer: No host of that name is declared.
        """
        server = self._server(name)
        said = await self._info(self._gate_for(server))
        if isinstance(said, str):
            return _update_failure(said)
        if said.protocol != DEVOPS_GATE_PROTOCOL:
            return _update_failure(PROTOCOL_MISMATCH, before=said.cli_version)
        if said.busy:
            return _update_failure(BUSY, before=said.cli_version)
        await self._audit(
            actor,
            "devops_cli_update_requested",
            details={"server": server.name, "version": version},
        )
        words = ("cli-update", version) if version else ("cli-update",)
        try:
            answer = await self._gate_for(server, DEVOPS_ADMIN_WAIT_SECONDS).ask(*words)
        except GateRefusal as refusal:
            return _update_failure(refusal.code, before=said.cli_version)
        except GateUnreachable as failure:
            if failure.code == CODE_TIMEOUT:
                # Sent, and not answered in time: the CLI goes on updating itself.
                return CliUpdate(state="unknown", before=said.cli_version)
            return _update_failure(failure.code, before=said.cli_version)
        after = _text(answer.get("after"))
        # Said done only with the version it left: a kit installed before that rule
        # reads « ok » from the update's exit status alone.
        succeeded = answer.get("ok") is True and after is not None
        update = CliUpdate(
            state="updated" if succeeded else "failed",
            error_code=None if succeeded else _update_code(answer.get("code"), after),
            before=_text(answer.get("before")) or said.cli_version,
            after=after,
            detail=_text(answer.get("detail")) or "",
        )
        logger.info(
            "devops_cli_update_done",
            server=server.name,
            succeeded=succeeded,
            version_before=update.before,
            version_after=update.after,
        )
        return update

    async def runs(self, *, page: int, page_size: int, open_only: bool) -> RunPage:
        """A page of the journal, newest first.

        Args:
            page: The page asked (1-indexed), brought back inside the bounds.
            page_size: Its size, brought back inside the bounds.
            open_only: Only the runs no verdict closed yet.

        Returns:
            The page, with the exact total of what it was taken from.
        """
        bounds = get_pagination_params(page, page_size)
        async with self._sessions() as db:
            lines, total = await read_runs_page(
                db, limit=bounds.page_size, offset=bounds.skip, open_only=open_only
            )
        return RunPage(lines=lines, total=total, page=bounds.page, page_size=bounds.page_size)

    async def run(self, run_id: UUID) -> RunDetail | None:
        """One run, with its words.

        Args:
            run_id: The run.

        Returns:
            The run, or None when nobody recorded it.
        """
        async with self._sessions() as db:
            return await read_run(db, run_id)

    async def close_run(self, actor: Actor, run_id: UUID) -> OperatorClose:
        """Close, by the administrator's decision, a run no pass will ever close.

        Args:
            actor: The administrator.
            run_id: The run.

        Returns:
            What the decision came to (``recovery.close_by_operator``).
        """
        await self._audit(actor, "devops_run_close_requested", details={}, resource_id=run_id)
        return await close_by_operator(
            run_id, gate_for=self._gate_for, sessions=self._sessions, servers=self._servers()
        )

    def _server(self, name: str) -> DevOpsServer:
        server = self._servers().named(name) if name else None
        if server is None:
            raise UnknownServer(name)
        return server

    async def _info(self, gate: GatePort) -> HostInfo | str:
        """What the kit says of itself, or the code of why it could not be read."""
        try:
            answer = await gate.ask("info")
        except GateError as failure:
            return failure.code
        info = read_info(answer)
        return info if info is not None else CODE_PROTOCOL

    async def _audit(
        self, actor: Actor, action: str, *, details: dict[str, Any], resource_id: UUID | None = None
    ) -> None:
        async with self._sessions() as db:
            db.add(_entry(actor, action, details=details, resource_id=resource_id))


def _text(value: object) -> str | None:
    """A word a kit stated, when it is one."""
    return value if isinstance(value, str) and value else None


def _update_code(stated: object, after: str | None) -> str:
    """Why an update failed: the kit's own code when it is one, else what can be read."""
    if isinstance(stated, str) and _KIT_CODE.fullmatch(stated):
        return stated
    return CLI_UNUSABLE if after is None else CLI_ERROR


__all__ = [
    "Actor",
    "CliUpdate",
    "CliUpdateState",
    "DevOpsAdminService",
    "GateFactory",
    "HostReading",
    "Overview",
    "RunPage",
    "SelfTestOutcome",
    "SelfTestState",
    "UnknownServer",
]
