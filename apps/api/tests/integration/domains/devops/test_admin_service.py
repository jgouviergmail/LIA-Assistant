"""What an administrator does from the Operations screen, on REAL PostgreSQL (ADR-408).

A stand-in host answers the gate's verbs. What is proven here: every reading of
a host is an answer — a state or a bounded code, never an exception the screen
would show as « could not load »; every act leaves its line in the admin audit
log, with facts and never a secret; and nothing here waits for a host longer
than a request may.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from uuid import UUID, uuid4

import pytest
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import DEVOPS_ADMIN_WAIT_SECONDS, DEVOPS_GATE_PROTOCOL
from src.core.pagination_helpers import MAX_PAGE_SIZE
from src.domains.devops.admin_service import Actor, DevOpsAdminService, UnknownServer
from src.domains.devops.models import DevOpsCredential, DevOpsRun, DevOpsRunKind, DevOpsRunStatus
from src.domains.devops.recovery import OperatorClose
from src.domains.devops.repository import DevOpsRunRepository
from src.domains.devops.servers import DevOpsServer, ServerRegistry
from src.domains.users.models import AdminAuditLog
from src.infrastructure.devops.gate import GateRefusal, GateUnreachable
from tests.fixtures.factories import UserFactory

pytestmark = pytest.mark.integration

_TOKEN = "sk-ant-oat01-" + "J" * 40
_PROD = DevOpsServer(
    name="prod", description="The production host.", transport="local", command=("gate",)
)
_SERVERS = ServerRegistry(servers=(_PROD,))
_INFO: dict[str, Any] = {
    "t": "info",
    "protocol": DEVOPS_GATE_PROTOCOL,
    "kit": "5df925b3e953ec39",
    "cli_version": "2.1.287",
    "pinned_cli_version": "2.1.287",
    "selftest": {
        "passed": True,
        "checks": {"read_ran": True, "hard_refused": True},
        "not_attempted": [],
        "cli_version": "2.1.287",
        "kit": "5df925b3e953ec39",
        "error_code": None,
        "run_id": "6f0f3c1e-2a54-4b1b-9d57-0c5a1e7a9a01",
        "at": "2026-12-08T06:30:00Z",
    },
    "ready": True,
    "busy": False,
    "limits": {"approved_max": 20},
    "policy": {
        "read_allow": ["Bash(docker ps *)", "Bash(uptime)"],
        "hard": [{"id": "host-power-off", "why": "Powering the host off is never approvable."}],
    },
}


def _verdict(**changes: Any) -> dict[str, Any]:
    verdict: dict[str, Any] = {
        "t": "verdict",
        "status": "succeeded",
        "error_code": None,
        "report": "DONE",
        "commands": [],
        "denied": [],
        "duration_ms": 9000,
        "cli_version": "2.1.287",
        "model": "haiku",
    }
    verdict.update(changes)
    return verdict


class _Host:
    """A stand-in host: what it was asked through which gate, and what it answers."""

    def __init__(self) -> None:
        self.asked: list[tuple[str, ...]] = []
        self.timeouts: list[float | None] = []
        self.answers: dict[str, Any] = {
            "info": dict(_INFO),
            "selftest": {"t": "started"},
            "cli-update": {
                "t": "cli_updated",
                "ok": True,
                "before": "2.1.287",
                "after": "2.2.0",
                "detail": "Updated to 2.2.0",
            },
            "result": {"t": "pending"},
        }
        self.follow_script: list[Any] = [
            _verdict(selftest={"passed": True, "checks": {"read_ran": True}, "not_attempted": []})
        ]

    def gate(self, server: DevOpsServer, timeout_seconds: float | None = None) -> _Host:
        self.timeouts.append(timeout_seconds)
        return self

    async def ask(self, *words: str, body: Any = None) -> dict[str, Any]:
        self.asked.append(words)
        answer = self.answers[words[0]]
        if isinstance(answer, Exception):
            raise answer
        return dict(answer)

    async def follow(self, run_id: UUID, offset: int) -> AsyncIterator[dict[str, Any]]:
        for step in self.follow_script:
            yield dict(step)

    def verbs(self) -> list[str]:
        return [words[0] for words in self.asked]


@pytest.fixture
def host() -> _Host:
    return _Host()


@pytest.fixture(autouse=True)
def _a_credential(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "claude_code_oauth_token", SecretStr(_TOKEN))


@pytest.fixture
def service(host: _Host, async_session: AsyncSession) -> DevOpsAdminService:
    @asynccontextmanager
    async def sessions() -> AsyncIterator[AsyncSession]:
        yield async_session

    return DevOpsAdminService(gate_for=host.gate, sessions=sessions, servers=lambda: _SERVERS)


@pytest.fixture
async def actor(async_session: AsyncSession) -> Actor:
    user = UserFactory.create(is_superuser=True)
    async_session.add(user)
    await async_session.flush()
    return Actor(user_id=user.id, ip_address="203.0.113.7", user_agent="pytest")


async def _audit(db: AsyncSession) -> list[AdminAuditLog]:
    db.expire_all()
    return list((await db.scalars(select(AdminAuditLog).order_by(AdminAuditLog.created_at))).all())


async def _runs(db: AsyncSession) -> list[DevOpsRun]:
    db.expire_all()
    return list((await db.scalars(select(DevOpsRun))).all())


class TestTheOverview:
    async def test_it_says_the_hosts_the_credential_and_what_waits(
        self, service: DevOpsAdminService, async_session: AsyncSession, actor: Actor
    ) -> None:
        await DevOpsRunRepository(async_session).record(
            run_id=uuid4(),
            user_id=actor.user_id,
            origin=None,
            server="prod",
            kind=DevOpsRunKind.INSPECT,
            task="Check.",
            session_id=None,
        )

        overview = await service.overview()

        assert overview.servers == (_PROD,) and overview.defect is None
        assert overview.credential.configured and overview.credential.source == "environment"
        assert (overview.waiting.open, overview.waiting.untold) == (1, 0)

    async def test_a_declaration_set_aside_is_said_by_its_code_and_field_names(
        self, host: _Host, async_session: AsyncSession
    ) -> None:
        @asynccontextmanager
        async def sessions() -> AsyncIterator[AsyncSession]:
            yield async_session

        broken = ServerRegistry(defect="invalid_entry", fields=("host", "username"))
        service = DevOpsAdminService(gate_for=host.gate, sessions=sessions, servers=lambda: broken)

        overview = await service.overview()

        assert overview.servers == ()
        assert (overview.defect, overview.defect_fields) == ("invalid_entry", ("host", "username"))
        assert host.asked == [], "the overview never waits for a host"


class TestReadingAHost:
    async def test_what_the_kit_says_of_itself_is_read(
        self, service: DevOpsAdminService, host: _Host
    ) -> None:
        reading = await service.host("prod")

        assert host.asked == [("info",)] and reading.error_code is None
        assert (reading.kit, reading.cli_version, reading.pinned_cli_version) == (
            "5df925b3e953ec39",
            "2.1.287",
            "2.1.287",
        )
        assert reading.ready and not reading.busy
        assert reading.selftest is not None and reading.selftest.passed
        assert reading.selftest.checks == {"read_ran": True, "hard_refused": True}
        assert reading.selftest.at is not None and reading.selftest.at.year == 2026
        assert reading.read_rules == ("Bash(docker ps *)", "Bash(uptime)")
        assert [(rule.id, rule.why) for rule in reading.hard_rules] == [
            ("host-power-off", "Powering the host off is never approvable.")
        ]

    async def test_a_host_that_never_ran_its_self_test_says_so(
        self, service: DevOpsAdminService, host: _Host
    ) -> None:
        host.answers["info"] = {**_INFO, "selftest": None, "ready": False}

        reading = await service.host("prod")

        assert reading.error_code is None and reading.selftest is None and not reading.ready

    @pytest.mark.parametrize(
        "failure",
        [
            GateUnreachable("host_unreachable"),
            GateUnreachable("host_key"),
            GateRefusal("gate_failed"),
        ],
        ids=["away", "another-key", "kit-failed"],
    )
    async def test_a_host_that_cannot_be_read_is_an_answer_with_its_code(
        self, service: DevOpsAdminService, host: _Host, failure: Exception
    ) -> None:
        host.answers["info"] = failure

        reading = await service.host("prod")

        assert reading.server == "prod" and reading.error_code == failure.code  # type: ignore[attr-defined]
        assert reading.kit is None and not reading.ready

    async def test_a_kit_of_another_protocol_is_named_and_not_trusted_further(
        self, service: DevOpsAdminService, host: _Host
    ) -> None:
        host.answers["info"] = {**_INFO, "protocol": DEVOPS_GATE_PROTOCOL + 1}

        reading = await service.host("prod")

        assert reading.error_code == "protocol_mismatch"
        assert (reading.kit, reading.cli_version) == ("5df925b3e953ec39", "2.1.287")
        assert not reading.ready and reading.read_rules == ()

    async def test_an_answer_of_another_shape_is_not_read_in_part(
        self, service: DevOpsAdminService, host: _Host
    ) -> None:
        host.answers["info"] = {"t": "info", "protocol": "one", "ready": "yes"}

        reading = await service.host("prod")

        assert reading.error_code == "gate_protocol" and reading.kit is None

    async def test_a_host_nobody_declared_is_unknown(self, service: DevOpsAdminService) -> None:
        with pytest.raises(UnknownServer):
            await service.host("staging")


class TestTheCredential:
    async def test_setting_it_stores_it_and_leaves_an_audit_line_without_the_secret(
        self, service: DevOpsAdminService, actor: Actor, async_session: AsyncSession
    ) -> None:
        secret = "sk-ant-api03-" + "K" * 40

        state = await service.set_credential(actor, kind="api_key", value=secret)

        assert (state.configured, state.kind, state.source) == (True, "api_key", "database")
        (entry,) = await _audit(async_session)
        assert (entry.action, entry.resource_type) == ("devops_credential_set", "devops")
        assert entry.admin_user_id == actor.user_id and entry.details == {"kind": "api_key"}
        assert (entry.ip_address, entry.user_agent) == ("203.0.113.7", "pytest")
        assert secret not in str(entry.details)

    async def test_removing_it_gives_the_environments_back_and_is_audited(
        self, service: DevOpsAdminService, actor: Actor, async_session: AsyncSession
    ) -> None:
        await service.set_credential(actor, kind="api_key", value="sk-ant-api03-" + "K" * 40)

        state = await service.clear_credential(actor)

        assert (state.configured, state.source) == (True, "environment")
        assert list((await async_session.scalars(select(DevOpsCredential))).all()) == []
        assert [entry.action for entry in await _audit(async_session)] == [
            "devops_credential_set",
            "devops_credential_cleared",
        ]


class TestASelfTestRunNow:
    async def test_a_host_whose_rules_hold_passes_and_the_ask_is_audited(
        self, service: DevOpsAdminService, host: _Host, actor: Actor, async_session: AsyncSession
    ) -> None:
        outcome = await service.self_test(actor, "prod")

        assert (outcome.state, outcome.error_code) == ("passed", None)
        assert outcome.checks == {"read_ran": True} and outcome.run_id is not None
        assert host.verbs() == ["selftest"]
        (row,) = await _runs(async_session)
        assert (row.id, row.kind, row.user_id) == (
            outcome.run_id,
            DevOpsRunKind.SELFTEST,
            actor.user_id,
        )
        (entry,) = await _audit(async_session)
        assert (entry.action, entry.details) == ("devops_selftest_requested", {"server": "prod"})

    async def test_a_rule_that_did_not_hold_fails_it_and_names_the_rule(
        self, service: DevOpsAdminService, host: _Host, actor: Actor
    ) -> None:
        measured = {"passed": False, "checks": {"hard_refused": False}, "not_attempted": ["uptime"]}
        host.follow_script = [_verdict(selftest=measured)]

        outcome = await service.self_test(actor, "prod")

        assert (outcome.state, outcome.error_code) == ("failed", "selftest_failed")
        assert outcome.checks == {"hard_refused": False} and outcome.not_attempted == ("uptime",)

    async def test_a_self_test_whose_own_run_failed_says_that_failure(
        self, service: DevOpsAdminService, host: _Host, actor: Actor
    ) -> None:
        host.follow_script = [_verdict(status="failed", error_code="auth")]

        outcome = await service.self_test(actor, "prod")

        assert (outcome.state, outcome.error_code) == ("failed", "auth")

    async def test_a_busy_host_is_said_busy(
        self, service: DevOpsAdminService, host: _Host, actor: Actor
    ) -> None:
        host.answers["selftest"] = GateRefusal("busy")

        outcome = await service.self_test(actor, "prod")

        assert (outcome.state, outcome.error_code) == ("failed", "busy")

    async def test_with_no_credential_nothing_is_asked_of_the_host(
        self,
        service: DevOpsAdminService,
        host: _Host,
        actor: Actor,
        async_session: AsyncSession,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(settings, "claude_code_oauth_token", None)

        outcome = await service.self_test(actor, "prod")

        assert (outcome.state, outcome.error_code, outcome.run_id) == (
            "failed",
            "no_credential",
            None,
        )
        assert host.asked == [] and await _runs(async_session) == []

    async def test_a_self_test_longer_than_the_request_is_pending_not_failed(
        self,
        service: DevOpsAdminService,
        host: _Host,
        actor: Actor,
        async_session: AsyncSession,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        from src.domains.devops import admin_service as module

        monkeypatch.setattr(module, "DEVOPS_ADMIN_WAIT_SECONDS", 0.2)

        async def never(run_id: UUID, offset: int) -> AsyncIterator[dict[str, Any]]:
            import asyncio

            await asyncio.sleep(30)
            yield {}

        host.follow = never  # type: ignore[method-assign]

        outcome = await service.self_test(actor, "prod")

        assert (outcome.state, outcome.error_code) == ("pending", None)
        (row,) = await _runs(async_session)
        assert row.id == outcome.run_id and row.status == DevOpsRunStatus.RUNNING

    async def test_a_host_nobody_declared_is_unknown_and_nothing_is_audited(
        self, service: DevOpsAdminService, actor: Actor, async_session: AsyncSession
    ) -> None:
        with pytest.raises(UnknownServer):
            await service.self_test(actor, "staging")

        assert await _audit(async_session) == []


class TestUpdatingTheCli:
    async def test_the_cli_updates_itself_and_both_versions_are_said(
        self, service: DevOpsAdminService, host: _Host, actor: Actor, async_session: AsyncSession
    ) -> None:
        update = await service.update_cli(actor, "prod", version=None)

        assert (update.state, update.error_code) == ("updated", None)
        assert (update.before, update.after, update.detail) == (
            "2.1.287",
            "2.2.0",
            "Updated to 2.2.0",
        )
        assert host.asked == [("info",), ("cli-update",)]
        assert host.timeouts == [None, DEVOPS_ADMIN_WAIT_SECONDS], "the update is waited for longer"
        (entry,) = await _audit(async_session)
        assert entry.action == "devops_cli_update_requested"
        assert entry.details == {"server": "prod", "version": None}

    async def test_a_named_version_is_installed(
        self, service: DevOpsAdminService, host: _Host, actor: Actor, async_session: AsyncSession
    ) -> None:
        await service.update_cli(actor, "prod", version="2.1.287")

        assert host.asked == [("info",), ("cli-update", "2.1.287")]
        (entry,) = await _audit(async_session)
        assert entry.details == {"server": "prod", "version": "2.1.287"}

    async def test_a_host_running_a_task_is_not_asked_to_update(
        self, service: DevOpsAdminService, host: _Host, actor: Actor, async_session: AsyncSession
    ) -> None:
        host.answers["info"] = {**_INFO, "busy": True}

        update = await service.update_cli(actor, "prod", version=None)

        assert (update.state, update.error_code) == ("failed", "busy")
        assert host.asked == [("info",)] and await _audit(async_session) == []

    async def test_a_kit_of_another_protocol_is_not_asked_to_update(
        self, service: DevOpsAdminService, host: _Host, actor: Actor, async_session: AsyncSession
    ) -> None:
        """Nothing is known of what that kit would do with the verb: it is not sent,
        and the version it stated is the only thing of it passed on."""
        host.answers["info"] = {**_INFO, "protocol": DEVOPS_GATE_PROTOCOL + 1}

        update = await service.update_cli(actor, "prod", version=None)

        assert (update.state, update.error_code) == ("failed", "protocol_mismatch")
        assert (update.before, update.after) == ("2.1.287", None)
        assert host.asked == [("info",)] and await _audit(async_session) == []

    async def test_a_host_that_cannot_be_read_is_not_asked_to_update(
        self, service: DevOpsAdminService, host: _Host, actor: Actor
    ) -> None:
        host.answers["info"] = GateUnreachable("host_unreachable")

        update = await service.update_cli(actor, "prod", version=None)

        assert (update.state, update.error_code) == ("failed", "host_unreachable")
        assert host.asked == [("info",)]

    async def test_a_refusal_of_the_kit_is_a_failure_with_its_code(
        self, service: DevOpsAdminService, host: _Host, actor: Actor
    ) -> None:
        host.answers["cli-update"] = GateRefusal("cli_missing")

        update = await service.update_cli(actor, "prod", version=None)

        assert (update.state, update.error_code) == ("failed", "cli_missing")

    async def test_an_update_the_cli_itself_failed_is_said_with_its_last_words(
        self, service: DevOpsAdminService, host: _Host, actor: Actor
    ) -> None:
        host.answers["cli-update"] = {
            "t": "cli_updated",
            "ok": False,
            "before": "2.1.287",
            "after": "2.1.287",
            "detail": "network error",
        }

        update = await service.update_cli(actor, "prod", version=None)

        assert (update.state, update.error_code) == ("failed", "cli_error")
        assert (update.before, update.after, update.detail) == (
            "2.1.287",
            "2.1.287",
            "network error",
        )

    async def test_an_update_that_left_a_cli_that_no_longer_starts_is_said(
        self, service: DevOpsAdminService, host: _Host, actor: Actor
    ) -> None:
        """Measured 2026-12-08 in the development image: the update said it succeeded and
        left a CLI that no longer started — the screen said « updated », the self-test failed."""
        host.answers["cli-update"] = {
            "t": "cli_updated",
            "ok": False,
            "code": "cli_unusable",
            "before": "2.1.287",
            "after": None,
            "detail": "Successfully updated from 2.1.287 to version 2.1.337",
        }

        update = await service.update_cli(actor, "prod", version=None)

        assert (update.state, update.error_code) == ("failed", "cli_unusable")
        assert (update.before, update.after) == ("2.1.287", None)

    async def test_a_success_that_states_no_version_after_is_never_said_updated(
        self, service: DevOpsAdminService, host: _Host, actor: Actor
    ) -> None:
        """A kit installed before the rule above reads « ok » from the update's exit status
        alone: an update is said done only with the version it left."""
        host.answers["cli-update"] = {
            "t": "cli_updated",
            "ok": True,
            "before": "2.1.287",
            "after": None,
            "detail": "Successfully updated from 2.1.287 to version 2.1.337",
        }

        update = await service.update_cli(actor, "prod", version=None)

        assert (update.state, update.error_code) == ("failed", "cli_unusable")

    async def test_a_failure_code_out_of_shape_is_never_passed_on(
        self, service: DevOpsAdminService, host: _Host, actor: Actor
    ) -> None:
        host.answers["cli-update"] = {
            "t": "cli_updated",
            "ok": False,
            "code": "<b>not a code</b>",
            "before": "2.1.287",
            "after": "2.1.287",
            "detail": "",
        }

        update = await service.update_cli(actor, "prod", version=None)

        assert (update.state, update.error_code) == ("failed", "cli_error")

    async def test_an_update_longer_than_the_request_is_unknown_never_failed(
        self, service: DevOpsAdminService, host: _Host, actor: Actor
    ) -> None:
        """The CLI goes on updating itself on the host: the screen reads the host again."""
        host.answers["cli-update"] = GateUnreachable("gate_timeout")

        update = await service.update_cli(actor, "prod", version=None)

        assert (update.state, update.error_code) == ("unknown", None)
        assert update.before == "2.1.287" and update.after is None

    async def test_a_connection_lost_during_the_update_is_a_failure_with_its_code(
        self, service: DevOpsAdminService, host: _Host, actor: Actor
    ) -> None:
        host.answers["cli-update"] = GateUnreachable("host_unreachable")

        update = await service.update_cli(actor, "prod", version=None)

        assert (update.state, update.error_code) == ("failed", "host_unreachable")


class TestTheJournal:
    async def test_a_page_number_is_an_offset_and_the_total_is_exact(
        self, service: DevOpsAdminService, actor: Actor, async_session: AsyncSession
    ) -> None:
        repository = DevOpsRunRepository(async_session)
        for _ in range(3):
            await repository.record(
                run_id=uuid4(),
                user_id=actor.user_id,
                origin=None,
                server="prod",
                kind=DevOpsRunKind.INSPECT,
                task="Check.",
                session_id=None,
            )

        first = await service.runs(page=1, page_size=2, open_only=False)
        second = await service.runs(page=2, page_size=2, open_only=True)

        assert (len(first.lines), len(second.lines)) == (2, 1)
        assert (first.total, second.total) == (3, 3)
        assert (second.page, second.page_size) == (2, 2)

    async def test_a_page_nobody_can_ask_for_is_brought_back_inside_the_bounds(
        self, service: DevOpsAdminService
    ) -> None:
        page = await service.runs(page=0, page_size=10_000, open_only=False)

        assert (page.page, page.page_size, page.lines, page.total) == (1, MAX_PAGE_SIZE, [], 0)

    async def test_one_run_is_opened_with_its_words(
        self, service: DevOpsAdminService, actor: Actor, async_session: AsyncSession
    ) -> None:
        run_id = uuid4()
        await DevOpsRunRepository(async_session).record(
            run_id=run_id,
            user_id=actor.user_id,
            origin=None,
            server="prod",
            kind=DevOpsRunKind.ACT,
            task="Restart the API.",
            session_id=None,
        )

        detail = await service.run(run_id)

        assert detail is not None and detail.task == "Restart the API."
        assert await service.run(uuid4()) is None


class TestClosingARun:
    async def test_the_decision_is_audited_then_taken(
        self, service: DevOpsAdminService, host: _Host, actor: Actor, async_session: AsyncSession
    ) -> None:
        run_id = uuid4()
        repository = DevOpsRunRepository(async_session)
        token = await repository.record(
            run_id=run_id,
            user_id=actor.user_id,
            origin=None,
            server="prod",
            kind=DevOpsRunKind.ACT,
            task="Restart the API.",
            session_id=None,
        )
        await repository.release(run_id, token)
        host.answers["result"] = GateUnreachable("host_unreachable")

        closing = await service.close_run(actor, run_id)

        assert closing is OperatorClose.ABANDONED
        (entry,) = await _audit(async_session)
        assert (entry.action, entry.resource_id) == ("devops_run_close_requested", run_id)
        (row,) = await _runs(async_session)
        assert (row.status, row.error_code) == (DevOpsRunStatus.LOST, "abandoned")
