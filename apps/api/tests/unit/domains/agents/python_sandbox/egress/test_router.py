"""The grants routes (ADR-298): the RECORD, open whatever the act's switch says."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from httpx import Response

from src.core.constants import PYTHON_SANDBOX_GRANTS_PAGE_MAX_LIMIT
from src.core.dependencies import get_db
from src.core.exceptions import BaseAPIException
from src.core.session_dependencies import get_current_active_session
from src.domains.agents.python_sandbox.egress.hosts import ConnectorHost
from src.domains.agents.python_sandbox.egress.router import REFUSAL_CODES, router
from tests._routes import served_routes

pytestmark = pytest.mark.unit

MODULE = "src.domains.agents.python_sandbox.egress.router"
USER_ID = uuid.uuid4()
NOW = datetime(2026, 9, 18, 12, 0, tzinfo=UTC)


def _grant(**overrides: object) -> SimpleNamespace:
    base: dict[str, object] = {
        "id": uuid.uuid4(),
        "host": "api.example.org",
        "share_turn_data": True,
        "created_at": NOW,
        "last_used_at": None,
    }
    base.update(overrides)
    return SimpleNamespace(**base)


@pytest.fixture
def client() -> TestClient:
    app = FastAPI()
    app.include_router(router)

    @app.exception_handler(BaseAPIException)
    async def _api_error(request: Request, exc: BaseAPIException) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})

    app.dependency_overrides[get_current_active_session] = lambda: SimpleNamespace(
        id=USER_ID, language="fr"
    )
    app.dependency_overrides[get_db] = lambda: MagicMock(commit=AsyncMock())
    return TestClient(app)


class TestListing:
    def test_publishes_the_page_the_exact_total_and_the_bounds(self, client: TestClient) -> None:
        with (
            patch(f"{MODULE}.EgressGrantRepository") as repo_cls,
            patch(
                f"{MODULE}.get_settings",
                return_value=SimpleNamespace(python_sandbox_max_grants_per_user=50),
            ),
        ):
            repo_cls.return_value.list_page = AsyncMock(return_value=([_grant()], 7))
            response = client.get("/sandbox/egress-grants?limit=1&offset=3")

        assert response.status_code == 200
        body = response.json()
        assert body["total"] == 7 and len(body["items"]) == 1
        assert body["limit"] == 1 and body["offset"] == 3
        assert body["max_limit"] == PYTHON_SANDBOX_GRANTS_PAGE_MAX_LIMIT
        assert body["max_per_user"] == 50
        assert body["items"][0]["host"] == "api.example.org"
        repo_cls.return_value.list_page.assert_awaited_once_with(USER_ID, limit=1, offset=3)

    def test_limit_bounds_are_enforced(self, client: TestClient) -> None:
        assert client.get("/sandbox/egress-grants?limit=0").status_code == 422
        assert (
            client.get(
                f"/sandbox/egress-grants?limit={PYTHON_SANDBOX_GRANTS_PAGE_MAX_LIMIT + 1}"
            ).status_code
            == 422
        )


class TestReachable:
    def test_names_connector_hosts_then_the_operators(self, client: TestClient) -> None:
        brave = ConnectorHost(
            host="api.search.brave.com",
            connector="brave_search",
            auth_method="header",
            auth_name="X-Subscription-Token",
            auth_prefix="",
        )
        with (
            patch(
                f"{MODULE}.active_connector_hosts", new=AsyncMock(return_value={brave.host: brave})
            ),
            patch(f"{MODULE}.ConnectorService"),
            patch(
                f"{MODULE}.get_settings",
                return_value=SimpleNamespace(
                    python_sandbox_egress_hosts=["API.Example.org", "api.search.brave.com"],
                    python_sandbox_egress_ask_enabled=True,
                ),
            ),
        ):
            response = client.get("/sandbox/egress-grants/reachable")

        assert response.status_code == 200
        body = response.json()
        assert body["ask_enabled"] is True
        assert body["items"] == [
            {"host": "api.search.brave.com", "status": "connector", "connector": "brave_search"},
            {"host": "api.example.org", "status": "operator", "connector": None},
        ]


class TestAddingAHost:
    """ADR-327 lot 3: where no question can be asked (a pipeline turn, a
    routine), the person allows a host from the settings."""

    def _post(
        self, client: TestClient, body: dict[str, object], row: object
    ) -> tuple[Response, AsyncMock]:
        grant = AsyncMock(return_value=row)
        with (
            patch(f"{MODULE}.EgressGrantService") as service_cls,
            patch(
                f"{MODULE}.get_settings",
                return_value=SimpleNamespace(python_sandbox_egress_ask_enabled=True),
            ),
        ):
            service_cls.return_value.grant = grant
            response = client.post("/sandbox/egress-grants", json=body)
        return response, grant

    def test_the_host_is_stored_as_the_proxy_matches_it(self, client: TestClient) -> None:
        response, grant = self._post(
            client,
            {"host": "  Registry.NPMJS.org. ", "share_turn_data": False},
            _grant(host="registry.npmjs.org", share_turn_data=False),
        )
        assert response.status_code == 201
        assert response.json()["host"] == "registry.npmjs.org"
        grant.assert_awaited_once_with(USER_ID, "registry.npmjs.org", share_turn_data=False)

    def test_the_turns_data_stays_out_unless_asked(self, client: TestClient) -> None:
        response, grant = self._post(client, {"host": "pypi.org"}, _grant(host="pypi.org"))
        assert response.status_code == 201
        grant.assert_awaited_once_with(USER_ID, "pypi.org", share_turn_data=False)

    @pytest.mark.parametrize(
        "host",
        ["https://pypi.org", "pypi.org/simple", "pypi.org:443", "10.0.0.1", "localhost", ""],
    )
    def test_what_the_proxy_could_not_match_is_refused_by_name(
        self, client: TestClient, host: str
    ) -> None:
        response, grant = self._post(client, {"host": host}, _grant())
        assert response.status_code == 422
        assert response.json()["detail"]["code"] == "egress_grant_host_invalid"
        grant.assert_not_awaited()

    def test_an_instance_that_never_asks_refuses_by_name(self, client: TestClient) -> None:
        """The operator's `ask` switch is the policy: off, nobody allows a host by hand."""
        grant = AsyncMock(return_value=_grant())
        with (
            patch(f"{MODULE}.EgressGrantService") as service_cls,
            patch(
                f"{MODULE}.get_settings",
                return_value=SimpleNamespace(python_sandbox_egress_ask_enabled=False),
            ),
        ):
            service_cls.return_value.grant = grant
            response = client.post("/sandbox/egress-grants", json={"host": "pypi.org"})
        assert response.status_code == 403
        assert response.json()["detail"]["code"] == "egress_grant_asking_disabled"
        grant.assert_not_awaited()

    def test_a_new_host_past_the_cap_is_refused_by_name(self, client: TestClient) -> None:
        response, _ = self._post(client, {"host": "pypi.org"}, None)
        assert response.status_code == 409
        assert response.json()["detail"]["code"] == "egress_grant_limit_reached"


class TestRefusalsAreTranslated:
    """A refusal the settings cannot name reaches the reader as a bare error in
    six languages at once: every code has its sentence, and the web reads it."""

    _WEB = Path(__file__).resolve().parents[7] / "web"

    @pytest.mark.parametrize("locale", ["en", "fr", "de", "es", "it", "zh"])
    def test_every_code_has_its_sentence(self, locale: str) -> None:
        tree = json.loads((self._WEB / "locales" / locale / "translation.json").read_text("utf-8"))
        errors = tree["settings"]["sandbox_egress"]["add_errors"]
        assert sorted(errors) == sorted(REFUSAL_CODES)
        assert all(str(errors[code]).strip() for code in REFUSAL_CODES)

    def test_the_web_reads_exactly_the_codes_the_api_sends(self) -> None:
        module = (self._WEB / "src" / "hooks" / "useSandboxEgress.ts").read_text("utf-8")
        assert [code for code in REFUSAL_CODES if f"'{code}'" not in module] == []


class TestChangingAndRevoking:
    def test_the_scope_is_updated_and_committed(self, client: TestClient) -> None:
        grant = _grant(share_turn_data=False)
        with patch(f"{MODULE}.EgressGrantRepository") as repo_cls:
            repo_cls.return_value.set_scope = AsyncMock(return_value=grant)
            response = client.patch(
                f"/sandbox/egress-grants/{grant.id}", json={"share_turn_data": False}
            )
        assert response.status_code == 200
        assert response.json()["share_turn_data"] is False
        repo_cls.return_value.set_scope.assert_awaited_once_with(
            USER_ID, grant.id, share_turn_data=False
        )

    def test_someone_elses_grant_is_a_404(self, client: TestClient) -> None:
        with patch(f"{MODULE}.EgressGrantRepository") as repo_cls:
            repo_cls.return_value.set_scope = AsyncMock(return_value=None)
            repo_cls.return_value.delete_for_user = AsyncMock(return_value=False)
            assert (
                client.patch(
                    f"/sandbox/egress-grants/{uuid.uuid4()}", json={"share_turn_data": True}
                ).status_code
                == 404
            )
            assert client.delete(f"/sandbox/egress-grants/{uuid.uuid4()}").status_code == 404

    def test_revoking_answers_204(self, client: TestClient) -> None:
        with patch(f"{MODULE}.EgressGrantRepository") as repo_cls:
            repo_cls.return_value.delete_for_user = AsyncMock(return_value=True)
            response = client.delete(f"/sandbox/egress-grants/{uuid.uuid4()}")
        assert response.status_code == 204


class TestRevokingAll:
    """« Revoke all » (owner request 2026-12-18): one transaction, the exact count said."""

    def test_every_grant_of_the_caller_goes_in_one_commit_and_the_count_is_said(self) -> None:
        db = MagicMock(commit=AsyncMock())
        app = FastAPI()
        app.include_router(router)
        app.dependency_overrides[get_current_active_session] = lambda: SimpleNamespace(
            id=USER_ID, language="fr"
        )
        app.dependency_overrides[get_db] = lambda: db
        with patch(f"{MODULE}.EgressGrantRepository") as repo_cls:
            repo_cls.return_value.delete_all_for_user = AsyncMock(return_value=3)
            response = TestClient(app).delete("/sandbox/egress-grants/all")

        assert response.status_code == 200
        assert response.json() == {"revoked": 3}
        repo_cls.return_value.delete_all_for_user.assert_awaited_once_with(USER_ID)
        db.commit.assert_awaited_once()

    def test_nothing_to_revoke_says_zero_rather_than_failing(self, client: TestClient) -> None:
        with patch(f"{MODULE}.EgressGrantRepository") as repo_cls:
            repo_cls.return_value.delete_all_for_user = AsyncMock(return_value=0)
            response = client.delete("/sandbox/egress-grants/all")
        assert response.status_code == 200
        assert response.json() == {"revoked": 0}

    def test_the_word_all_is_never_read_as_a_grant_id(self, client: TestClient) -> None:
        """Declared before ``/{grant_id}``: « all » reaches its own route, not a 422."""
        with patch(f"{MODULE}.EgressGrantRepository") as repo_cls:
            repo_cls.return_value.delete_all_for_user = AsyncMock(return_value=1)
            repo_cls.return_value.delete_for_user = AsyncMock(return_value=True)
            assert client.delete("/sandbox/egress-grants/all").status_code == 200
        repo_cls.return_value.delete_for_user.assert_not_awaited()


class TestTheRecordIsNotGuarded:
    def test_no_route_carries_a_capability_dependency(self) -> None:
        """ADR-280: a switch removes the ACT (the tool's network run), never the record."""
        for route in served_routes(router):
            names = [
                getattr(getattr(d, "dependency", None), "__name__", "")
                for d in getattr(route, "dependencies", [])
            ]
            assert not any(name.startswith("require_capability_") for name in names), route
