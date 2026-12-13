"""Relations router — favorites write surface (delegation + idempotent 204).

The read endpoints are covered through the service tests; what the router
adds is the favorites star: both verbs must delegate the RAW name (the
service owns the folding) and answer 204 with no body.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from src.domains.relations.overview_scope import OverviewSection, RelationOverviewScope
from src.domains.relations.router import (
    add_relation_favorite,
    get_overview_scope,
    get_relation_context,
    remove_relation_favorite,
    router,
    set_overview_scope,
)
from tests._routes import served_routes


def _user() -> SimpleNamespace:
    return SimpleNamespace(id=uuid4())


@pytest.mark.unit
class TestFavoritesEndpoints:
    async def test_put_delegates_raw_name_and_answers_204(self) -> None:
        service = MagicMock(add_favorite=AsyncMock())
        user = _user()
        with patch("src.domains.relations.router.RelationsService", return_value=service) as ctor:
            response = await add_relation_favorite(name="Mémé Jeanne", current_user=user)
        ctor.assert_called_once_with(user.id)
        service.add_favorite.assert_awaited_once_with("Mémé Jeanne")
        assert response.status_code == 204

    async def test_delete_delegates_and_answers_204_even_when_absent(self) -> None:
        service = MagicMock(remove_favorite=AsyncMock(return_value=False))
        with patch("src.domains.relations.router.RelationsService", return_value=service):
            response = await remove_relation_favorite(
                name="Personne Inconnue", current_user=_user()
            )
        service.remove_favorite.assert_awaited_once_with("Personne Inconnue")
        assert response.status_code == 204


@pytest.mark.unit
class TestContextEndpoint:
    """The provider sections live on their OWN endpoint (Bloc C).

    Separate from the 360° detail on purpose: it reaches the connectors, so it
    is slower and fails differently — the detail must never wait for it.
    """

    async def test_delegates_the_raw_name_to_the_context_service(self) -> None:
        context = MagicMock()
        service = MagicMock(build=AsyncMock(return_value=context))
        user = _user()
        with patch(
            "src.domains.relations.router.RelationContextService", return_value=service
        ) as ctor:
            result = await get_relation_context(
                name="Gérard Dupont", refresh=None, current_user=user
            )
        ctor.assert_called_once_with(user.id)
        service.build.assert_awaited_once_with("Gérard Dupont", refresh=frozenset())
        assert result is context

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("contact", {"contact"}),
            ("emails,events", {"emails", "events"}),
            (" contact , emails ", {"contact", "emails"}),
            ("", set()),
            (",,", set()),
            ("contact,inconnue", {"contact", "inconnue"}),
        ],
    )
    async def test_the_refresh_list_is_parsed_leniently(self, raw, expected) -> None:
        """A cache bypass is not a command surface: an unknown or malformed
        section name is ignored downstream, never turned into a 4xx on a READ."""
        service = MagicMock(build=AsyncMock(return_value=MagicMock()))
        with patch("src.domains.relations.router.RelationContextService", return_value=service):
            await get_relation_context(name="X", refresh=raw, current_user=_user())
        assert service.build.await_args.kwargs["refresh"] == frozenset(expected)


@pytest.mark.unit
class TestRouteTable:
    """The specific routes must beat the `/{name}` catch-all by literal match."""

    def test_favorites_paths_declared(self) -> None:
        paths = {(route.path, tuple(sorted(route.methods))) for route in served_routes(router)}
        assert ("/relations/favorites/{name}", ("DELETE",)) in paths
        assert ("/relations/favorites/{name}", ("PUT",)) in paths

    def test_the_context_route_is_rate_limited(self) -> None:
        """It spends EXTERNAL quota — up to 1 + 2×addresses + 1 API calls —
        and every distinct name is its own cache entry, so the cache cannot
        bound a caller walking through names."""
        context_route = next(
            route for route in served_routes(router) if route.path == "/relations/{name}/context"
        )
        guards = {
            getattr(dependency.call, "__name__", "")
            for dependency in context_route.dependant.dependencies
        }
        assert "rate_limit_dependency" in guards

    def test_the_database_local_reads_are_not_rate_limited(self) -> None:
        """The overview and the detail are indexed queries on our own database:
        a budget there would only punish a user for browsing their own data."""
        for path in ("/relations", "/relations/{name}"):
            route = next(candidate for candidate in served_routes(router) if candidate.path == path)
            guards = {
                getattr(dependency.call, "__name__", "")
                for dependency in route.dependant.dependencies
            }
            assert "rate_limit_dependency" not in guards

    def test_context_is_declared_before_the_catch_all(self) -> None:
        """Starlette matches in declaration order: `/{name}` declared first
        would swallow `/{name}/context`… and answer with the wrong payload."""
        paths = [route.path for route in served_routes(router)]
        assert "/relations/{name}/context" in paths
        assert paths.index("/relations/{name}/context") < paths.index("/relations/{name}")

    def test_the_scope_routes_are_declared_before_the_catch_all(self) -> None:
        """Same hazard, worse symptom: `/{name}` would match "overview-scope"
        as a PERSON and answer a RelationDetail where a scope is expected."""
        paths = [route.path for route in served_routes(router)]
        assert paths.index("/relations/overview-scope") < paths.index("/relations/{name}")


@pytest.mark.unit
class TestOverviewScopeEndpoints:
    """The scope is written BEFORE the chat opens — that is the whole point.

    The `?intent=` carries prose, so the tool reads this. An endpoint that
    silently dropped or reshaped the selection would turn a guarantee back
    into a hint.
    """

    async def test_get_delegates_to_the_service(self) -> None:
        scope = RelationOverviewScope(sections=[OverviewSection.EMAILS], max_items=3)
        service = MagicMock(get_overview_scope=AsyncMock(return_value=scope))
        user = _user()
        with patch("src.domains.relations.router.RelationsService", return_value=service) as ctor:
            result = await get_overview_scope(current_user=user)
        ctor.assert_called_once_with(user.id)
        assert result is scope

    async def test_put_persists_and_echoes_what_it_stored(self) -> None:
        """The caller adopts the ECHO, not what it sent: a value the server
        clamped is what the panel must pre-fill next time."""
        payload = RelationOverviewScope(sections=[OverviewSection.CONTACT], max_items=2)
        service = MagicMock(set_overview_scope=AsyncMock())
        user = _user()
        with patch("src.domains.relations.router.RelationsService", return_value=service) as ctor:
            result = await set_overview_scope(payload=payload, current_user=user)
        ctor.assert_called_once_with(user.id)
        service.set_overview_scope.assert_awaited_once_with(payload)
        assert result == payload

    def test_the_scope_routes_are_not_rate_limited(self) -> None:
        """One row of our own database. A budget there would only punish a
        reader for changing their mind."""
        for route in served_routes(router):
            if route.path != "/relations/overview-scope":
                continue
            guards = {
                getattr(dependency.call, "__name__", "")
                for dependency in route.dependant.dependencies
            }
            assert "rate_limit_dependency" not in guards


@pytest.mark.unit
class TestDebriefEndpoints:
    """Reading is free and never builds; building is a separate, capped verb."""

    async def test_the_read_delegates_the_raw_name_and_never_builds(self) -> None:
        from src.domains.relations.debrief.schemas import DebriefStatus, RelationDebriefRead
        from src.domains.relations.router import get_relation_debrief

        answer = RelationDebriefRead(status=DebriefStatus.ABSENT, person="Mémé Jeanne")
        service = MagicMock(read=AsyncMock(return_value=answer), build=AsyncMock())
        user = _user()
        with patch(
            "src.domains.relations.router.RelationDebriefService", return_value=service
        ) as ctor:
            result = await get_relation_debrief(name="Mémé Jeanne", current_user=user)

        ctor.assert_called_once_with(user.id)
        service.read.assert_awaited_once_with("Mémé Jeanne")
        service.build.assert_not_awaited()
        assert result is answer

    async def test_the_build_forwards_the_force_flag(self) -> None:
        from src.domains.relations.debrief.schemas import DebriefStatus, RelationDebriefRead
        from src.domains.relations.router import build_relation_debrief

        answer = RelationDebriefRead(status=DebriefStatus.READY, person="Mémé Jeanne")
        service = MagicMock(build=AsyncMock(return_value=answer))
        with patch("src.domains.relations.router.RelationDebriefService", return_value=service):
            await build_relation_debrief(name="Mémé Jeanne", force=True, current_user=_user())

        service.build.assert_awaited_once_with("Mémé Jeanne", force=True)

    async def test_the_preference_echoes_what_was_stored(self) -> None:
        """The stored value, not the requested one — a clamp must show through."""
        from src.domains.relations.router import update_relation_settings
        from src.domains.relations.schemas import RelationSettingsUpdate

        service = MagicMock(set_debrief_enabled=AsyncMock(return_value=False))
        with patch("src.domains.relations.router.RelationsService", return_value=service):
            result = await update_relation_settings(
                payload=RelationSettingsUpdate(debrief_enabled=False), current_user=_user()
            )

        service.set_debrief_enabled.assert_awaited_once_with(False)
        assert result.debrief_enabled is False


@pytest.mark.unit
class TestRouteDeclarationOrder:
    """A literal segment declared after ``/{name}`` is a route nobody reaches."""

    def test_every_literal_route_is_declared_before_the_catch_all(self) -> None:
        paths = [getattr(route, "path", "") for route in served_routes(router)]
        catch_all = paths.index("/relations/{name}")
        for literal in ("/relations/settings", "/relations/overview-scope"):
            assert paths.index(literal) < catch_all, literal

    def test_the_two_budgets_are_separate_actions(self) -> None:
        """Sharing one would let each capability exhaust the other's allowance."""
        from src.domains.relations import router as router_module

        assert (
            router_module.rate_limit_relation_debrief
            is not router_module.rate_limit_relation_context
        )


@pytest.mark.unit
class TestFaceEndpoint:
    """A relationship's face (owner requests 2026-12-05 and 2026-12-11): the photo and the
    job line the person's own address book holds, in one read kept by no cache."""

    async def test_serves_the_job_line_and_the_photo_of_the_folded_name(self) -> None:
        from src.domains.relations.providers.contacts import RelationFace, RelationPhoto
        from src.domains.relations.router import get_relation_face

        face = RelationFace(
            organization="Acme",
            occupation="Directeur commercial",
            photo=RelationPhoto(data=b"\xff\xd8\xff-jpeg", mime_type="image/jpeg"),
        )
        user = _user()
        response = MagicMock(headers={})
        fetch = AsyncMock(return_value=face)
        with patch("src.domains.relations.router.fetch_contact_face", fetch):
            read = await get_relation_face(
                name="Gérard Dupont", response=response, current_user=user
            )
        fetch.assert_awaited_once_with(
            user.id, target_key="gerard dupont", search_name="Gérard Dupont"
        )
        assert read.model_dump(mode="json") == {
            "organization": "Acme",
            "occupation": "Directeur commercial",
            # The image travels whole, in base64: the bytes the provider holds.
            "photo": {"mime_type": "image/jpeg", "data": "/9j/LWpwZWc="},
        }
        assert response.headers["Cache-Control"] == "no-store"

    @pytest.mark.parametrize("unplugged", [False, True])
    async def test_no_contact_and_no_address_book_show_an_empty_face(self, unplugged: bool) -> None:
        """Nothing to show is an answer, never an error: the avatar keeps its initials."""
        from src.domains.relations.providers.client import ProviderNotConfigured
        from src.domains.relations.router import get_relation_face

        fetch = (
            AsyncMock(side_effect=ProviderNotConfigured("contacts"))
            if unplugged
            else AsyncMock(return_value=None)
        )
        with patch("src.domains.relations.router.fetch_contact_face", fetch):
            read = await get_relation_face(
                name="Gérard Dupont", response=MagicMock(headers={}), current_user=_user()
            )
        assert read.model_dump() == {"organization": None, "occupation": None, "photo": None}

    async def test_a_provider_failure_is_said_never_read_as_an_empty_face(self) -> None:
        from src.core.exceptions import ConnectorAPIError
        from src.domains.relations.router import get_relation_face

        fetch = AsyncMock(
            side_effect=ConnectorAPIError(
                connector_type="google_contacts", status_code=503, detail="unavailable"
            )
        )
        with (
            patch("src.domains.relations.router.fetch_contact_face", fetch),
            pytest.raises(ConnectorAPIError),
        ):
            await get_relation_face(
                name="Gérard Dupont", response=MagicMock(headers={}), current_user=_user()
            )

    async def test_the_provider_sections_off_ask_no_provider(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from src.core.config import settings
        from src.domains.relations.router import get_relation_face

        monkeypatch.setattr(settings, "relations_provider_sections_enabled", False)
        fetch = AsyncMock()
        with patch("src.domains.relations.router.fetch_contact_face", fetch):
            read = await get_relation_face(
                name="Gérard Dupont", response=MagicMock(headers={}), current_user=_user()
            )
        fetch.assert_not_awaited()
        assert read.model_dump() == {"organization": None, "occupation": None, "photo": None}

    def test_declared_before_the_catch_all_on_a_budget_of_its_own(self) -> None:
        from src.domains.relations import router as router_module

        paths = [getattr(route, "path", "") for route in served_routes(router)]
        assert paths.index("/relations/face") < paths.index("/relations/{name}")
        assert "/relations/photo" not in paths
        route = next(route for route in served_routes(router) if route.path == "/relations/face")
        guards = {
            getattr(dependency.call, "__name__", "") for dependency in route.dependant.dependencies
        }
        assert "rate_limit_dependency" in guards
        assert router_module.rate_limit_relation_face is not (
            router_module.rate_limit_relation_context
        )

    def test_a_name_asked_is_bounded_as_a_relationship_s_name(self) -> None:
        """A name past what a relationship holds is refused before any provider read."""
        from src.core.constants import RELATION_NAME_MAX_CHARS

        bounds = {}
        for path in ("/relations/face", "/relations/lookup/name"):
            route = next(route for route in served_routes(router) if route.path == path)
            field = next(field for field in route.dependant.query_params if field.name == "name")
            bounds[path] = [
                meta.max_length for meta in field.field_info.metadata if hasattr(meta, "max_length")
            ]
        assert bounds == {
            "/relations/face": [RELATION_NAME_MAX_CHARS],
            "/relations/lookup/name": [RELATION_NAME_MAX_CHARS],
        }
