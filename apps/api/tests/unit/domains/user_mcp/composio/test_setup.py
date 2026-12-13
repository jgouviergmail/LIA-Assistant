"""A toolkit's project auth config, created from LIA (ADR-413 amendment 2026-12-09).

A toolkit no Composio-managed app, no self-service scheme and no « no account » serves
connects only through an auth config of the person's own Composio project. LIA asks for the
values the toolkit's own description names (its redirect address is shown, never asked) and
creates the config in one request: the values are sent once, kept and logged nowhere, and
the toolkit's sessions then name it.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from uuid import UUID

import pytest
from pydantic import SecretStr

from src.core.exceptions import BaseAPIException
from src.domains.connectors.clients.composio_models import (
    ComposioAuthField,
    ComposioAuthScheme,
    ComposioError,
    ComposioErrorCode,
    ComposioToolkit,
)
from src.domains.user_mcp.composio import setup

pytestmark = pytest.mark.unit

OWNER = UUID(int=21)
SPOTIFY = ComposioToolkit(slug="spotify", name="Spotify", auth_schemes=("OAUTH2",))
GMAIL = ComposioToolkit(
    slug="gmail", name="Gmail", auth_schemes=("OAUTH2",), managed_auth_schemes=("OAUTH2",)
)
REDIRECT = "https://backend.composio.dev/api/v1/auth-apps/add"
OAUTH = ComposioAuthScheme(
    mode="OAUTH2",
    fields=(
        ComposioAuthField(name="client_id", label="Client id", required=True),
        ComposioAuthField(name="client_secret", label="Client secret", required=True),
        ComposioAuthField(name="oauth_redirect_uri", label="Redirect URI", default=REDIRECT),
        ComposioAuthField(name="scopes", label="Scopes", default="user-read-email"),
    ),
)
SECRET = "the-person-s-own-client-secret"


@dataclass
class _Vendor:
    """The person's Composio project, as the setup reads and writes it."""

    configs: dict[str, str] = field(default_factory=dict)
    created: list[tuple[str, str, str, dict[str, str]]] = field(default_factory=list)
    fail: ComposioErrorCode | None = None
    closed: int = 0

    async def project_auth_config(self, toolkit: str) -> str | None:
        return self.configs.get(toolkit)

    async def auth_schemes(self, toolkit: str) -> tuple[ComposioAuthScheme, ...]:
        return (OAUTH, ComposioAuthScheme(mode="S2S_OAUTH2"))

    async def create_auth_config(
        self, toolkit: str, mode: str, name: str, credentials: Mapping[str, str]
    ) -> str:
        if self.fail:
            raise ComposioError(self.fail)
        self.created.append((toolkit, mode, name, dict(credentials)))
        self.configs[toolkit] = "ac_new"
        return "ac_new"

    async def close(self) -> None:
        self.closed += 1


@pytest.fixture
def vendor(monkeypatch: pytest.MonkeyPatch) -> Iterator[_Vendor]:
    project = _Vendor()

    async def client_for(account_id: UUID) -> _Vendor:
        return project

    async def read_toolkits(account_id: UUID) -> list[ComposioToolkit]:
        return [SPOTIFY, GMAIL]

    monkeypatch.setattr(setup, "client_for", client_for)
    monkeypatch.setattr(setup, "read_toolkits", read_toolkits)
    yield project


def _refusal(caught: pytest.ExceptionInfo[BaseAPIException]) -> object:
    return caught.value.detail


class TestTheForm:
    async def test_a_toolkit_a_managed_app_serves_needs_no_setup(self, vendor: _Vendor) -> None:
        with pytest.raises(BaseAPIException) as refused:
            await setup.setup_form(OWNER, "gmail")

        assert _refusal(refused) == {"error_code": "COMPOSIO_SETUP_NOT_NEEDED"}

    async def test_it_asks_the_described_values_and_shows_the_redirect(
        self, vendor: _Vendor
    ) -> None:
        form = await setup.setup_form(OWNER, "spotify")

        assert (form.slug, form.name, form.configured) == ("spotify", "Spotify", False)
        (scheme,) = form.schemes  # a scheme that asks nothing is no form
        assert (scheme.mode, scheme.redirect_uri) == ("OAUTH2", REDIRECT)
        assert [(f.name, f.required, f.secret) for f in scheme.fields] == [
            ("client_id", True, False),
            ("client_secret", True, True),
            ("scopes", False, False),
        ]
        assert vendor.closed == 1

    async def test_it_says_when_the_project_already_holds_one(self, vendor: _Vendor) -> None:
        vendor.configs["spotify"] = "ac_1"

        assert (await setup.setup_form(OWNER, "spotify")).configured is True


# Every field the 149 toolkits that ask a project auth config name (measured 2026-12-09), with
# what it holds: its name alone does not say it — X's « generic_id » is a bearer token.
MEASURED_FIELDS = [
    # (name, vendor default?, hidden?)
    ("client_id", False, False),
    ("client_secret", False, True),
    ("scopes", True, False),
    ("issuer", False, False),  # a Microsoft Entra tenant
    ("full", True, False),  # an API base address
    ("full", False, False),
    ("app_id", False, False),
    ("authorizationUrl", True, False),
    ("authorizationUrl", False, False),
    ("company_id", False, False),
    ("hostUrl", True, False),
    ("tokenUrl", True, False),  # an address, though it names a token
    ("region", True, False),
    ("generic_id", True, False),  # Gusto: the API version
    ("generic_id", False, True),  # X: a bearer token
    ("generic_secret", False, True),
    ("generic_api_key", False, True),
    ("private_key", False, True),
]


@pytest.mark.parametrize(("name", "has_default", "hidden"), MEASURED_FIELDS)
async def test_a_value_is_hidden_unless_known_to_be_no_secret(
    vendor: _Vendor, monkeypatch: pytest.MonkeyPatch, name: str, has_default: bool, hidden: bool
) -> None:
    field = ComposioAuthField(
        name=name, label=name, required=True, default="vendor-default" if has_default else None
    )

    async def auth_schemes(toolkit: str) -> tuple[ComposioAuthScheme, ...]:
        return (ComposioAuthScheme(mode="OAUTH2", fields=(field,)),)

    monkeypatch.setattr(vendor, "auth_schemes", auth_schemes)
    (scheme,) = (await setup.setup_form(OWNER, "spotify")).schemes
    (shown,) = scheme.fields

    assert shown.secret is hidden
    # A vendor default is never a secret, and it always reaches the form.
    assert shown.default == ("vendor-default" if has_default else None)


class TestTheCreation:
    async def test_the_values_are_sent_once_and_logged_nowhere(
        self, vendor: _Vendor, caplog: pytest.LogCaptureFixture
    ) -> None:
        await setup.create_setup(
            OWNER,
            "spotify",
            "OAUTH2",
            {
                "client_id": SecretStr(" my-id "),
                "client_secret": SecretStr(SECRET),
                "scopes": SecretStr(""),
            },
        )

        assert vendor.created == [
            (
                "spotify",
                "OAUTH2",
                "Spotify (LIA)",
                # Trimmed; an optional value left empty is the vendor's default.
                {"client_id": "my-id", "client_secret": SECRET},
            )
        ]
        assert SECRET not in caplog.text and "my-id" not in caplog.text

    @pytest.mark.parametrize(
        ("mode", "values"),
        [
            ("SAML", {"client_id": "a", "client_secret": "b"}),
            ("OAUTH2", {"client_id": "a"}),
            ("OAUTH2", {"client_id": "a", "client_secret": "  "}),
            ("OAUTH2", {"client_id": "a", "client_secret": "b", "unknown": "c"}),
            ("OAUTH2", {"client_id": "a", "client_secret": "b", "oauth_redirect_uri": "x"}),
        ],
    )
    async def test_values_the_scheme_does_not_ask_are_refused_before_anything(
        self, vendor: _Vendor, mode: str, values: dict[str, str]
    ) -> None:
        with pytest.raises(BaseAPIException) as refused:
            await setup.create_setup(
                OWNER, "spotify", mode, {name: SecretStr(v) for name, v in values.items()}
            )

        assert _refusal(refused) == {"error_code": "COMPOSIO_SETUP_INVALID"}
        assert vendor.created == []

    async def test_a_project_that_holds_one_is_not_given_a_second(self, vendor: _Vendor) -> None:
        vendor.configs["spotify"] = "ac_1"

        with pytest.raises(BaseAPIException) as refused:
            await setup.create_setup(
                OWNER,
                "spotify",
                "OAUTH2",
                {"client_id": SecretStr("a"), "client_secret": SecretStr("b")},
            )

        assert _refusal(refused) == {"error_code": "COMPOSIO_SETUP_EXISTS"}
        assert vendor.created == []

    async def test_a_vendor_refusal_is_said_by_its_code(self, vendor: _Vendor) -> None:
        vendor.fail = ComposioErrorCode.INVALID_REQUEST

        with pytest.raises(BaseAPIException) as refused:
            await setup.create_setup(
                OWNER,
                "spotify",
                "OAUTH2",
                {"client_id": SecretStr("a"), "client_secret": SecretStr("b")},
            )

        assert _refusal(refused) == {"error_code": "COMPOSIO_INVALID_REQUEST"}
        assert vendor.closed == 1
