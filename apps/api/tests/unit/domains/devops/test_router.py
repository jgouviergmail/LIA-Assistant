"""The Operations screen over HTTP (ADR-408): administrators only.

What is proven on the wire: every route refuses an ordinary account before
anything is asked; a host's address, account and key files never leave the
API; a credential goes in and is never echoed — not in an answer, not in a
refusal; and a failure is a code WITH its sentence in the administrator's
language, never a bare code.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from unittest.mock import MagicMock
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import FastAPI

from src.core.constants import (
    DEVOPS_CREDENTIAL_MAX_CHARS,
    DEVOPS_CREDENTIAL_MIN_CHARS,
    DEVOPS_CREDENTIAL_PATTERN,
)
from src.core.exceptions import BaseAPIException
from src.core.session_dependencies import get_current_active_session_for_stream
from src.domains.devops import router as route_module
from src.domains.devops.admin_service import (
    Actor,
    CliUpdate,
    HostReading,
    Overview,
    RunPage,
    SelfTestOutcome,
    UnknownServer,
)
from src.domains.devops.credentials import CredentialState
from src.domains.devops.host_info import HardRule, SelfTestRecord
from src.domains.devops.journal import RunDetail, RunLine, Waiting
from src.domains.devops.recovery import OperatorClose
from src.domains.devops.servers import DevOpsServer
from tests._routes import served_routes

pytestmark = pytest.mark.unit

_SECRET = "sk-ant-oat01-" + "S" * 40
_RUN = UUID("6f0f3c1e-2a54-4b1b-9d57-0c5a1e7a9a01")
_AT = datetime(2026, 12, 8, 6, 30, tzinfo=UTC)
_SSH = DevOpsServer(
    name="prod",
    description="The production host.",
    transport="ssh",
    host="host.internal.example",
    port=2222,
    username="lia-ops",
    client_key_path="/run/lia-ops/id_ed25519",
    host_key_path="/run/lia-ops/host_key.pub",
)
_LINE = RunLine(
    id=_RUN,
    server="prod",
    kind="act",
    status="failed",
    error_code="timeout",
    commands_count=3,
    denied_count=1,
    duration_ms=300_000,
    created_at=_AT,
    ended_at=_AT,
    followed=False,
    told=True,
)
_CONTENT: dict[str, Any] = {
    "report": "Stopped before the end.",
    "commands": [{"command": "docker ps", "description": "List", "outcome": "ran"}],
    "denied": [
        {
            "command": "sudo poweroff",
            "description": "",
            "approvable": False,
            "rule": "host-power-off",
            "why": "Powering the host off is never approvable.",
        }
    ],
    "refused_tools": [],
    "stderr_tail": "warning",
    "selftest": None,
}


class _Service:
    """A stand-in for the administration service: what it was asked, and its answers."""

    def __init__(self) -> None:
        self.calls: list[tuple[Any, ...]] = []
        self.host_reading: HostReading | Exception = HostReading(
            server="prod",
            kit="5df925b3e953ec39",
            cli_version="2.1.287",
            pinned_cli_version="2.1.287",
            ready=True,
            selftest=SelfTestRecord(passed=True, checks={"read_ran": True}, at=_AT),
            read_rules=("Bash(uptime)",),
            hard_rules=(HardRule(id="host-power-off", why="The kit's own words."),),
        )
        self.self_test_outcome: SelfTestOutcome | Exception = SelfTestOutcome(
            state="passed", run_id=_RUN, checks={"read_ran": True}
        )
        self.cli_update: CliUpdate | Exception = CliUpdate(
            state="updated", before="2.1.287", after="2.2.0", detail="Updated."
        )
        self.detail: RunDetail | None = RunDetail(
            line=_LINE,
            task="Restart the API.",
            session_id=_RUN,
            cli_version="2.1.287",
            model="m",
            content=_CONTENT,
        )
        self.closing = OperatorClose.ABANDONED

    async def overview(self) -> Overview:
        self.calls.append(("overview",))
        return Overview(
            servers=(_SSH,),
            defect=None,
            defect_fields=(),
            credential=CredentialState(
                configured=True, kind="oauth_token", source="database", usable=True, updated_at=_AT
            ),
            waiting=Waiting(open=1, oldest_open_seconds=42.5, untold=0),
        )

    async def host(self, name: str) -> HostReading:
        self.calls.append(("host", name))
        if isinstance(self.host_reading, Exception):
            raise self.host_reading
        return self.host_reading

    async def set_credential(self, actor: Actor, *, kind: str, value: str) -> CredentialState:
        self.calls.append(("set_credential", actor, kind, value))
        return CredentialState(
            configured=True, kind="api_key", source="database", usable=True, updated_at=_AT
        )

    async def clear_credential(self, actor: Actor) -> CredentialState:
        self.calls.append(("clear_credential", actor))
        return CredentialState(
            configured=False, kind=None, source=None, usable=False, updated_at=None
        )

    async def self_test(self, actor: Actor, name: str) -> SelfTestOutcome:
        self.calls.append(("self_test", actor, name))
        if isinstance(self.self_test_outcome, Exception):
            raise self.self_test_outcome
        return self.self_test_outcome

    async def update_cli(self, actor: Actor, name: str, *, version: str | None) -> CliUpdate:
        self.calls.append(("update_cli", actor, name, version))
        if isinstance(self.cli_update, Exception):
            raise self.cli_update
        return self.cli_update

    async def runs(self, *, page: int, page_size: int, open_only: bool) -> RunPage:
        self.calls.append(("runs", page, page_size, open_only))
        return RunPage(lines=[_LINE], total=41, page=page, page_size=page_size)

    async def run(self, run_id: UUID) -> RunDetail | None:
        self.calls.append(("run", run_id))
        return self.detail

    async def close_run(self, actor: Actor, run_id: UUID) -> OperatorClose:
        self.calls.append(("close_run", actor, run_id))
        return self.closing


@pytest.fixture
def service() -> _Service:
    return _Service()


def _client(service: _Service, *, is_superuser: bool = True) -> httpx.AsyncClient:
    app = FastAPI()
    app.include_router(route_module.router)

    @app.exception_handler(BaseAPIException)
    async def _typed(request: Any, error: BaseAPIException) -> Any:
        from fastapi.responses import JSONResponse

        return JSONResponse({"detail": error.detail}, status_code=error.status_code)

    user = MagicMock()
    user.id = uuid4()
    user.is_superuser = is_superuser

    async def _user() -> Any:
        return user

    app.dependency_overrides[get_current_active_session_for_stream] = _user
    app.dependency_overrides[route_module.admin_service] = lambda: service
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
        headers={"user-agent": "pytest-admin"},
    )


_EVERY_ROUTE = [
    ("GET", "/admin/devops", None),
    ("GET", "/admin/devops/servers/prod", None),
    ("PUT", "/admin/devops/credential", {"kind": "oauth_token", "value": _SECRET}),
    ("DELETE", "/admin/devops/credential", None),
    ("POST", "/admin/devops/servers/prod/selftest", None),
    ("POST", "/admin/devops/servers/prod/cli-update", {"version": None}),
    ("GET", "/admin/devops/runs", None),
    ("GET", f"/admin/devops/runs/{_RUN}", None),
    ("POST", f"/admin/devops/runs/{_RUN}/close", None),
]


@pytest.mark.parametrize(("method", "path", "body"), _EVERY_ROUTE)
async def test_an_ordinary_account_is_refused_before_anything_is_asked(
    service: _Service, method: str, path: str, body: Any
) -> None:
    async with _client(service, is_superuser=False) as client:
        response = await client.request(method, path, json=body)

    assert response.status_code == 403 and service.calls == []


def test_the_api_serves_these_routes_where_operations_are_enabled() -> None:
    """The router is wired under the deployment's flag (``DEVOPS_ENABLED``, on by default)."""
    from src.api.v1.routes import api_router
    from src.core.config import settings

    served = {route.path for route in served_routes(api_router)}

    assert settings.devops_enabled, "the default the templates state"
    assert {"/admin/devops", "/admin/devops/runs/{run_id}/close"} <= served


def _dependency_calls(route: Any) -> list[Any]:
    """Every callable a served operation depends on, at any depth."""
    calls: list[Any] = []
    pending = [getattr(route, "dependant", None)]
    while pending:
        current = pending.pop()
        if current is None:
            continue
        call = getattr(current, "call", None)
        if call is not None:
            calls.append(call)
        pending.extend(getattr(current, "dependencies", ()))
    return calls


#: Where the API's per-account and per-address windows are made: each one is a
#: dependency a factory of this package defines.
_WINDOWS_PACKAGE = "src.infrastructure.rate_limiting."


def test_no_route_of_the_screen_counts_the_administrators_acts() -> None:
    """The owner never asked for a window on their own acts. Measured 2026-12-08 in
    development: a self-test, three updates and a self-test within two minutes, and
    the sixth act (the self-test the last update had made owed) was refused for ten
    minutes, a refusal the page then read as a lost connection. What bounds an act
    on a host is the host itself, one run at a time. Read on the routes: a window is
    a dependency the limiter package makes, whatever its name."""
    counted = {
        (method, served.path)
        for served in served_routes(route_module.router)
        for method in served.methods or ()
        if any(
            getattr(call, "__module__", "").startswith(_WINDOWS_PACKAGE)
            for call in _dependency_calls(served)
        )
    }

    assert counted == set()


def test_the_test_names_every_route_of_the_router() -> None:
    """A route added without its refusal test would be a route nobody proved closed."""
    declared = {
        (method, served.path)
        for served in served_routes(route_module.router)
        for method in served.methods or ()
    }
    named = {
        (method, path.replace("prod", "{name}").replace(str(_RUN), "{run_id}"))
        for method, path, _ in _EVERY_ROUTE
    }

    assert declared == named


class TestTheOverview:
    async def test_it_names_the_hosts_and_never_how_they_are_reached(
        self, service: _Service
    ) -> None:
        async with _client(service) as client:
            response = await client.get("/admin/devops")

        body = response.json()
        assert response.status_code == 200
        assert body["servers"] == [
            {"name": "prod", "description": "The production host.", "transport": "ssh"}
        ]
        for secret in ("host.internal.example", "2222", "lia-ops", "id_ed25519", "host_key.pub"):
            assert secret not in response.text
        assert body["declaration_defect"] is None and body["defect_fields"] == []
        assert body["credential"] == {
            "configured": True,
            "kind": "oauth_token",
            "source": "database",
            "usable": True,
            "updated_at": "2026-12-08T06:30:00Z",
        }
        assert body["waiting"] == {"open": 1, "oldest_open_seconds": 42.5, "untold": 0}

    async def test_it_publishes_how_long_an_act_on_a_host_may_take(self, service: _Service) -> None:
        """The page waits as long as the API may, plus its own margin — never a guess:
        a self-test or an update cut by the browser would read as a failure."""
        from src.core.config import settings
        from src.core.constants import DEVOPS_ADMIN_WAIT_SECONDS

        async with _client(service) as client:
            body = (await client.get("/admin/devops")).json()

        assert body["host_act_wait_seconds"] == (
            DEVOPS_ADMIN_WAIT_SECONDS + settings.devops_gate_timeout_seconds
        )

    async def test_it_publishes_the_rule_a_credential_is_held_to(self, service: _Service) -> None:
        """Enforced means published: the form checks what the API then enforces."""
        async with _client(service) as client:
            body = (await client.get("/admin/devops")).json()

        assert body["credential_rule"] == {
            "min_chars": DEVOPS_CREDENTIAL_MIN_CHARS,
            "max_chars": DEVOPS_CREDENTIAL_MAX_CHARS,
            "pattern": DEVOPS_CREDENTIAL_PATTERN,
        }


class TestAHost:
    async def test_what_the_kit_says_is_served_with_each_rule_in_the_readers_language(
        self, service: _Service
    ) -> None:
        async with _client(service) as client:
            response = await client.get("/admin/devops/servers/prod")

        body = response.json()
        assert response.status_code == 200 and service.calls == [("host", "prod")]
        assert (body["error_code"], body["reason"]) == (None, None)
        assert (body["kit"], body["cli_version"], body["ready"], body["busy"]) == (
            "5df925b3e953ec39",
            "2.1.287",
            True,
            False,
        )
        assert body["selftest"]["passed"] is True
        assert body["selftest"]["at"] == "2026-12-08T06:30:00Z"
        assert body["read_rules"] == ["Bash(uptime)"]
        (rule,) = body["hard_rules"]
        assert rule["rule"] == "host-power-off"
        assert rule["reason"] and rule["reason"] != "The kit's own words."

    async def test_a_rule_this_build_does_not_know_keeps_the_kits_own_words(
        self, service: _Service
    ) -> None:
        assert isinstance(service.host_reading, HostReading)
        service.host_reading = HostReading(
            server="prod", hard_rules=(HardRule(id="a-newer-rule", why="The kit's own words."),)
        )

        async with _client(service) as client:
            body = (await client.get("/admin/devops/servers/prod")).json()

        assert body["hard_rules"] == [{"rule": "a-newer-rule", "reason": "The kit's own words."}]

    async def test_a_host_that_could_not_be_read_is_a_code_and_its_sentence(
        self, service: _Service
    ) -> None:
        service.host_reading = HostReading(server="prod", error_code="host_key")

        async with _client(service) as client:
            response = await client.get("/admin/devops/servers/prod")

        body = response.json()
        assert response.status_code == 200 and body["error_code"] == "host_key"
        assert body["reason"] and "host_key" not in body["reason"]

    async def test_a_host_nobody_declared_is_not_found(self, service: _Service) -> None:
        service.host_reading = UnknownServer("staging")

        async with _client(service) as client:
            response = await client.get("/admin/devops/servers/staging")

        assert response.status_code == 404


class TestTheCredential:
    async def test_it_goes_in_and_is_never_echoed(self, service: _Service) -> None:
        async with _client(service) as client:
            response = await client.put(
                "/admin/devops/credential", json={"kind": "api_key", "value": _SECRET}
            )

        assert response.status_code == 200 and _SECRET not in response.text
        ((name, actor, kind, value),) = service.calls
        assert (name, kind, value) == ("set_credential", "api_key", _SECRET)
        assert isinstance(actor, Actor) and actor.user_agent == "pytest-admin"
        assert response.json()["source"] == "database"

    @pytest.mark.parametrize(
        "value",
        ['sk-ant-"quoted"-0123456789', "too-short", "sk-ant with space 0123456789", "A" * 4097],
    )
    async def test_one_the_kit_cannot_carry_is_refused_and_not_quoted_back(
        self, service: _Service, value: str
    ) -> None:
        async with _client(service) as client:
            response = await client.put(
                "/admin/devops/credential", json={"kind": "oauth_token", "value": value}
            )

        assert response.status_code == 422 and service.calls == []
        assert value not in response.text, "a refusal never carries the refused secret"

    async def test_what_surrounds_a_pasted_credential_is_left_out_before_it_is_judged(
        self, service: _Service
    ) -> None:
        """A token pasted from a terminal brings its line break: the secret is what is
        between, and that is what is judged and stored — never a refusal for a newline."""
        async with _client(service) as client:
            response = await client.put(
                "/admin/devops/credential",
                json={"kind": "oauth_token", "value": f"  {_SECRET}\n"},
            )

        assert response.status_code == 200
        ((_, _, _, stored),) = service.calls
        assert stored == _SECRET

    async def test_a_kind_nobody_knows_is_refused_without_the_secret(
        self, service: _Service
    ) -> None:
        async with _client(service) as client:
            response = await client.put(
                "/admin/devops/credential", json={"kind": "password", "value": _SECRET}
            )

        assert response.status_code == 422 and service.calls == []
        assert _SECRET not in response.text

    async def test_removing_it_says_what_is_used_now(self, service: _Service) -> None:
        async with _client(service) as client:
            response = await client.delete("/admin/devops/credential")

        assert response.status_code == 200 and response.json()["configured"] is False
        assert service.calls[0][0] == "clear_credential"


class TestASelfTest:
    async def test_a_pass_is_served_with_its_checks(self, service: _Service) -> None:
        async with _client(service) as client:
            response = await client.post("/admin/devops/servers/prod/selftest")

        assert response.status_code == 200
        assert response.json() == {
            "state": "passed",
            "error_code": None,
            "reason": None,
            "run_id": str(_RUN),
            "checks": {"read_ran": True},
            "not_attempted": [],
        }

    async def test_a_failure_is_a_code_and_its_sentence(self, service: _Service) -> None:
        service.self_test_outcome = SelfTestOutcome(state="failed", error_code="busy")

        async with _client(service) as client:
            body = (await client.post("/admin/devops/servers/prod/selftest")).json()

        assert (body["state"], body["error_code"]) == ("failed", "busy")
        assert body["reason"] and "busy" not in body["reason"]

    async def test_a_host_nobody_declared_is_not_found(self, service: _Service) -> None:
        service.self_test_outcome = UnknownServer("staging")

        async with _client(service) as client:
            response = await client.post("/admin/devops/servers/staging/selftest")

        assert response.status_code == 404


class TestUpdatingTheCli:
    async def test_the_clis_own_update_is_asked_when_no_version_is_named(
        self, service: _Service
    ) -> None:
        async with _client(service) as client:
            response = await client.post("/admin/devops/servers/prod/cli-update", json={})

        assert response.status_code == 200 and service.calls[0][3] is None
        assert response.json() == {
            "state": "updated",
            "error_code": None,
            "reason": None,
            "before": "2.1.287",
            "after": "2.2.0",
            "detail": "Updated.",
        }

    @pytest.mark.parametrize("version", ["2.1.287", "latest", "stable"])
    async def test_a_named_version_is_passed_on(self, service: _Service, version: str) -> None:
        async with _client(service) as client:
            response = await client.post(
                "/admin/devops/servers/prod/cli-update", json={"version": version}
            )

        assert response.status_code == 200 and service.calls[0][3] == version

    @pytest.mark.parametrize(
        "version",
        ["2.1", "v2.1.287", "2.1.287; reboot", "--force", "latest ", "latest\n", ""],
    )
    async def test_a_version_the_kit_would_refuse_is_refused_here(
        self, service: _Service, version: str
    ) -> None:
        async with _client(service) as client:
            response = await client.post(
                "/admin/devops/servers/prod/cli-update", json={"version": version}
            )

        assert response.status_code == 422 and service.calls == []

    async def test_an_update_nobody_can_tell_about_yet_is_said_so(self, service: _Service) -> None:
        service.cli_update = CliUpdate(state="unknown", before="2.1.287")

        async with _client(service) as client:
            body = (await client.post("/admin/devops/servers/prod/cli-update", json={})).json()

        assert (body["state"], body["error_code"], body["after"]) == ("unknown", None, None)


class TestTheJournal:
    async def test_a_page_carries_its_exact_total_and_each_failure_its_sentence(
        self, service: _Service
    ) -> None:
        async with _client(service) as client:
            response = await client.get(
                "/admin/devops/runs", params={"page": 2, "page_size": 20, "open_only": "true"}
            )

        body = response.json()
        assert response.status_code == 200 and service.calls == [("runs", 2, 20, True)]
        assert (body["total"], body["page"], body["page_size"], body["total_pages"]) == (
            41,
            2,
            20,
            3,
        )
        (line,) = body["items"]
        assert (line["id"], line["status"], line["error_code"]) == (str(_RUN), "failed", "timeout")
        assert line["reason"], "a failure is never a bare code"
        assert "task" not in line and "report" not in line

    async def test_the_first_page_is_the_default(self, service: _Service) -> None:
        async with _client(service) as client:
            await client.get("/admin/devops/runs")

        ((name, page, _, open_only),) = service.calls
        assert (name, page, open_only) == ("runs", 1, False)

    async def test_one_run_is_served_with_its_words_and_why_each_command_was_refused(
        self, service: _Service
    ) -> None:
        async with _client(service) as client:
            response = await client.get(f"/admin/devops/runs/{_RUN}")

        body = response.json()
        assert response.status_code == 200 and service.calls == [("run", _RUN)]
        assert (body["task"], body["report"]) == ("Restart the API.", "Stopped before the end.")
        assert body["commands"] == [
            {"command": "docker ps", "description": "List", "outcome": "ran"}
        ]
        (denied,) = body["denied"]
        assert (denied["command"], denied["approvable"], denied["rule"]) == (
            "sudo poweroff",
            False,
            "host-power-off",
        )
        assert denied["reason"] and denied["reason"] != "Powering the host off is never approvable."
        assert body["content_unreadable"] is False and body["stderr_tail"] == "warning"

    async def test_a_command_that_waits_for_an_approval_carries_no_reason_of_a_refusal(
        self, service: _Service
    ) -> None:
        """Nothing refused it for good: it waits for the administrator. A reason there
        would say a rule held it back, which is what « approvable » denies."""
        assert service.detail is not None
        waiting = {
            "command": "docker restart lia-api",
            "description": "Restart the API",
            "approvable": True,
            "rule": None,
            "why": None,
        }
        service.detail = RunDetail(
            line=_LINE,
            task="Restart the API.",
            session_id=None,
            cli_version=None,
            model=None,
            content={**_CONTENT, "denied": [waiting, *_CONTENT["denied"]]},
        )

        async with _client(service) as client:
            body = (await client.get(f"/admin/devops/runs/{_RUN}")).json()

        approvable, for_good = body["denied"]
        assert (approvable["approvable"], approvable["reason"]) == (True, None)
        assert for_good["approvable"] is False and for_good["reason"]

    async def test_a_run_whose_stored_words_cannot_be_read_says_so(self, service: _Service) -> None:
        assert service.detail is not None
        service.detail = RunDetail(
            line=_LINE,
            task="Restart the API.",
            session_id=None,
            cli_version=None,
            model=None,
            content={"commands": "not a list"},
        )

        async with _client(service) as client:
            body = (await client.get(f"/admin/devops/runs/{_RUN}")).json()

        assert body["content_unreadable"] is True
        assert (body["report"], body["commands"], body["denied"]) == ("", [], [])

    async def test_a_run_nobody_recorded_is_not_found(self, service: _Service) -> None:
        service.detail = None

        async with _client(service) as client:
            response = await client.get(f"/admin/devops/runs/{uuid4()}")

        assert response.status_code == 404

    async def test_closing_a_run_says_what_the_decision_came_to(self, service: _Service) -> None:
        async with _client(service) as client:
            response = await client.post(f"/admin/devops/runs/{_RUN}/close")

        assert response.status_code == 200 and response.json() == {"outcome": "abandoned"}
        ((name, actor, run_id),) = service.calls
        assert (name, run_id) == ("close_run", _RUN) and isinstance(actor, Actor)
