"""What LIA reads from Composio's API, and the one session configuration it sends.

Typed views of the vendor's answers, keeping only what LIA reads (``extra="ignore"``):
the vendor adds fields freely. The session configuration is ONE pure function: a
Composio session that exposes exactly the chosen tools of one toolkit as plain MCP tools
— no meta-tools (search, multi-execute, workbench), no connection management of its own
(LIA connects through a Connect Link), and no Instant Tools (``instant: false``; omitted,
the vendor turns them on, and they spend the organisation's balance). Measured on
2026-12-09: a creation takes it; an update takes the same shape WITHOUT ``user_id``
(naming it is refused, HTTP 400) and keeps the session's MCP address.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class ComposioErrorCode(StrEnum):
    """Why a Composio call failed — a bounded vocabulary, never the vendor's message."""

    #: The key was refused (401/403): the person checks their connector.
    KEY_REJECTED = "key_rejected"
    #: The toolkit needs an auth configuration the person's Composio project lacks:
    #: decided from the catalogue and the project (``needs_project_auth_config``), never
    #: from a refusal — the tool router answers every refusal with one code (4300).
    SETUP_REQUIRED = "setup_required"
    #: The Composio session behind a server is gone (404, code 4331).
    SESSION_MISSING = "session_missing"
    #: Another resource the request named does not exist (404).
    NOT_FOUND = "not_found"
    #: The vendor asked to slow down (429).
    RATE_LIMITED = "rate_limited"
    #: The vendor did not answer usably (5xx, network, malformed answers, open circuit).
    UNAVAILABLE = "unavailable"
    #: The vendor refused the request itself (another 4xx).
    INVALID_REQUEST = "invalid_request"


#: Composio's own code LIA reads, in the body's ``error.code``.
SESSION_MISSING_VENDOR_CODE = 4331
#: The auth schemes whose credentials the person enters in the Connect Link.
CREDENTIAL_AUTH_SCHEMES: frozenset[str] = frozenset(
    {"API_KEY", "BEARER_TOKEN", "BASIC", "BASIC_WITH_JWT"}
)
#: The OAuth scheme Composio registers an app for by itself (dynamic client registration).
DCR_AUTH_SCHEME = "DCR_OAUTH"

#: How a toolkit connects: nothing to do, Composio's own app, an app Composio registers,
#: credentials the person enters — or an auth config the person's project must hold.
ToolkitConnection = Literal["none", "managed", "oauth", "credentials", "setup"]


class ComposioError(Exception):
    """A Composio call failed, said by its code (the vendor's message is never kept).

    Attributes:
        code: Why, on LIA's vocabulary.
        status: The HTTP status, when one was received.
        request_id: The vendor's request id, for its support (no content).
        retry_after: The vendor's ``Retry-After``, on a 429.
    """

    def __init__(
        self,
        code: ComposioErrorCode,
        *,
        status: int | None = None,
        request_id: str | None = None,
        retry_after: str | None = None,
    ) -> None:
        super().__init__(f"composio {code.value}" + (f" (HTTP {status})" if status else ""))
        self.code = code
        self.status = status
        self.request_id = request_id
        self.retry_after = retry_after


def classify(status: int | None, body: Mapping[str, Any] | None) -> ComposioErrorCode:
    """LIA's code for a failed answer, from its status and the body's ``error.code``.

    Args:
        status: The HTTP status (None: no answer at all).
        body: The parsed body, when it was JSON.

    Returns:
        The code.
    """
    error = body.get("error") if isinstance(body, Mapping) else None
    vendor_code = error.get("code") if isinstance(error, Mapping) else None
    if status is None or status >= 500:
        return ComposioErrorCode.UNAVAILABLE
    if status in (401, 403):
        return ComposioErrorCode.KEY_REJECTED
    if status == 429:
        return ComposioErrorCode.RATE_LIMITED
    if status == 404:
        if vendor_code == SESSION_MISSING_VENDOR_CODE:
            return ComposioErrorCode.SESSION_MISSING
        return ComposioErrorCode.NOT_FOUND
    return ComposioErrorCode.INVALID_REQUEST


def request_id_of(body: Mapping[str, Any] | None) -> str | None:
    """The vendor's request id in an error body (a bounded identifier, never content)."""
    error = body.get("error") if isinstance(body, Mapping) else None
    value = error.get("request_id") if isinstance(error, Mapping) else None
    return value[:64] if isinstance(value, str) else None


_VIEW = ConfigDict(extra="ignore", frozen=True)


def _mapping(value: object) -> Mapping[str, Any]:
    """A nested object of the vendor's answer, or an empty one when it is not an object."""
    return value if isinstance(value, Mapping) else {}


def _strings(values: object) -> tuple[str, ...]:
    """A list of the vendor's answer as strings; nothing when it is not a list."""
    return tuple(str(value) for value in values) if isinstance(values, list | tuple) else ()


def _category_names(categories: object) -> tuple[str, ...]:
    """The names of a toolkit's categories (their id when unnamed)."""
    if not isinstance(categories, list | tuple):
        return ()
    names = (_mapping(c).get("name") or _mapping(c).get("id") for c in categories)
    return tuple(str(name) for name in names if name)


class ComposioToolkit(BaseModel):
    """One toolkit of the vendor's catalogue."""

    model_config = _VIEW

    slug: str = Field(description="The toolkit's stable identifier (gmail, slack…)")
    name: str = Field(description="Its display name")
    logo: str | None = Field(default=None, description="The vendor's logo URL")
    description: str = Field(default="", description="What it does, in the vendor's words")
    tools_count: int = Field(default=0, ge=0, description="How many tools it offers")
    auth_schemes: tuple[str, ...] = Field(default=(), description="How it can authenticate")
    managed_auth_schemes: tuple[str, ...] = Field(
        default=(), description="The schemes Composio provides an app for (no setup)"
    )
    no_auth: bool = Field(default=False, description="Whether it needs no account at all")
    categories: tuple[str, ...] = Field(default=(), description="The vendor's categories")

    @property
    def connection(self) -> ToolkitConnection:
        """How the toolkit connects, the first way that applies."""
        if self.no_auth:
            return "none"
        if self.managed_auth_schemes:
            return "managed"
        if DCR_AUTH_SCHEME in self.auth_schemes:
            return "oauth"
        if any(scheme in CREDENTIAL_AUTH_SCHEMES for scheme in self.auth_schemes):
            return "credentials"
        return "setup"

    @property
    def needs_project_auth_config(self) -> bool:
        """Whether connecting it needs an auth config in the person's Composio project.

        No Composio-managed app, no scheme the person enters or Composio registers itself
        (measured 2026-12-09: 149 such toolkits, their session refused without one).
        """
        return self.connection == "setup"

    @classmethod
    def from_api(cls, raw: Mapping[str, Any]) -> ComposioToolkit:
        """Read one toolkit as the vendor LISTS it (``meta`` holds most facts).

        The list's shape only: one toolkit read alone comes in another (its modes under
        ``auth_config_details``, no ``no_auth``, no ``auth_schemes``), which this reading
        would take for a toolkit needing a project setup (measured 2026-12-09).
        """
        meta = _mapping(raw.get("meta"))
        logo = meta.get("logo")
        return cls(
            slug=str(raw.get("slug", "")),
            name=str(raw.get("name") or raw.get("slug", "")),
            logo=logo if isinstance(logo, str) else None,
            description=str(meta.get("description") or ""),
            tools_count=int(meta.get("tools_count") or 0),
            auth_schemes=_strings(raw.get("auth_schemes")),
            managed_auth_schemes=_strings(raw.get("composio_managed_auth_schemes")),
            no_auth=bool(raw.get("no_auth")),
            categories=_category_names(meta.get("categories")),
        )


class ComposioTool(BaseModel):
    """One tool of a toolkit, as the tool picker reads it."""

    model_config = _VIEW

    slug: str = Field(description="The tool's identifier, its MCP name in a session")
    name: str = Field(description="Its display name")
    description: str = Field(default="", description="What it does")
    tags: tuple[str, ...] = Field(default=(), description="The vendor's tags (readOnlyHint…)")
    deprecated: bool = Field(default=False, description="Whether the vendor deprecated it")
    output_schema: dict[str, Any] | None = Field(
        default=None,
        description=(
            "What the vendor's catalogue declares of the tool's output (output_parameters): "
            "its answer, or the envelope around it"
        ),
    )

    @classmethod
    def from_api(cls, raw: Mapping[str, Any]) -> ComposioTool:
        """Read one tool as the vendor lists it."""
        declared = raw.get("output_parameters")
        return cls(
            slug=str(raw.get("slug", "")),
            name=str(raw.get("name") or raw.get("slug", "")),
            description=str(raw.get("description") or ""),
            tags=tuple(str(t) for t in raw.get("tags") or ()),
            deprecated=bool(raw.get("is_deprecated")),
            output_schema=dict(declared) if isinstance(declared, Mapping) else None,
        )


class ComposioAuthField(BaseModel):
    """One value creating a toolkit's auth config asks for, as the vendor describes it."""

    model_config = _VIEW

    name: str = Field(description="The value's key in the auth config's credentials")
    label: str = Field(description="Its display name, in the vendor's words")
    description: str = Field(default="", description="What it is, in the vendor's words")
    required: bool = Field(default=False, description="Whether the config needs it")
    default: str | None = Field(default=None, description="What the vendor uses when none is given")

    @classmethod
    def from_api(cls, raw: Mapping[str, Any], *, required: bool) -> ComposioAuthField:
        """Read one field descriptor (``auth_config_creation``'s required or optional)."""
        default = raw.get("default")
        return cls(
            name=str(raw.get("name", "")),
            label=str(raw.get("displayName") or raw.get("name", "")),
            description=str(raw.get("description") or ""),
            required=required,
            default=default if isinstance(default, str) else None,
        )


class ComposioAuthScheme(BaseModel):
    """One way a toolkit authenticates, and what creating its auth config asks for."""

    model_config = _VIEW

    mode: str = Field(description="The scheme (OAUTH2, S2S_OAUTH2…)")
    fields: tuple[ComposioAuthField, ...] = Field(
        default=(), description="What creating the config asks, required first"
    )

    @classmethod
    def from_details(cls, raw: Mapping[str, Any]) -> ComposioAuthScheme:
        """Read one ``auth_config_details`` entry of a toolkit read ALONE.

        A field the vendor marks not visible to a user is left out: it is not the
        person's to give.
        """
        creation = _mapping(_mapping(raw.get("fields")).get("auth_config_creation"))
        fields = [
            ComposioAuthField.from_api(field, required=group == "required")
            for group in ("required", "optional")
            for field in creation.get(group) or ()
            if isinstance(field, Mapping)
            and field.get("name")
            and field.get("user_visible", True) is not False
        ]
        return cls(mode=str(raw.get("mode", "")), fields=tuple(fields))


class ComposioSession(BaseModel):
    """A Composio session: one toolkit's chosen tools behind one MCP endpoint."""

    model_config = _VIEW

    session_id: str = Field(description="The session's identifier (trs_…)")
    mcp_url: str = Field(description="Its MCP endpoint (Streamable HTTP, POST only)")
    tools: tuple[str, ...] = Field(default=(), description="The tools it exposes")

    @classmethod
    def from_api(cls, raw: Mapping[str, Any]) -> ComposioSession:
        """Read a session as the vendor answers its creation or update."""
        mcp = _mapping(raw.get("mcp"))
        return cls(
            session_id=str(raw.get("session_id", "")),
            mcp_url=str(mcp.get("url", "")),
            tools=tuple(str(t) for t in raw.get("tool_router_tools") or ()),
        )


class ComposioConnectLink(BaseModel):
    """A Connect Link: where the person authorizes a toolkit at the vendor."""

    model_config = _VIEW

    redirect_url: str = Field(description="The vendor's page the person is sent to")
    connected_account_id: str = Field(description="The account it will connect (ca_…)")


class ComposioConnectedAccount(BaseModel):
    """One connected account of a Composio user."""

    model_config = _VIEW

    id: str = Field(description="The account's identifier (ca_…)")
    toolkit: str = Field(description="The toolkit it connects")
    status: str = Field(description="INITIATED, INITIALIZING, ACTIVE, FAILED, EXPIRED…")
    user_id: str = Field(default="", description="The Composio user it belongs to")

    @classmethod
    def from_api(cls, raw: Mapping[str, Any]) -> ComposioConnectedAccount:
        """Read one connected account as the vendor lists it."""
        toolkit = _mapping(raw.get("toolkit"))
        return cls(
            id=str(raw.get("id", "")),
            toolkit=str(toolkit.get("slug", "")),
            status=str(raw.get("status", "")).upper(),
            user_id=str(raw.get("user_id") or ""),
        )


def session_update(toolkit: str, tools: Sequence[str]) -> dict[str, Any]:
    """The configuration a session update restates: the direct-tools shape, no user.

    Args:
        toolkit: The toolkit's slug.
        tools: The tool slugs to expose, in the picker's order.

    Returns:
        The request body of a session update.
    """
    return {
        "toolkits": {"enable": [toolkit]},
        "tools": {toolkit: {"enable": list(tools)}},
        "manage_connections": {"enable": False},
        "workbench": {"enable": False},
        "preload": {"tools": "all"},
        "search": {"enable": False},
        "execute": {"enable_multi_execute": False},
        "instant": False,
    }


def session_config(
    user_id: str, toolkit: str, tools: Sequence[str], auth_config: str | None = None
) -> dict[str, Any]:
    """The configuration of a new session exposing exactly these tools of one toolkit.

    A toolkit with no Composio-managed app gets a session only when the session NAMES the
    project's auth config: its mere presence in the project does not suffice (measured
    2026-12-09). A session's update keeps that link without restating it.

    Args:
        user_id: The Composio user (``lia-`` and the account's UUID).
        toolkit: The toolkit's slug.
        tools: The tool slugs to expose, in the picker's order.
        auth_config: The project's auth config the session authenticates with, if any.

    Returns:
        The request body of a session creation.
    """
    named = {"auth_configs": {toolkit: auth_config}} if auth_config else {}
    return {"user_id": user_id, **session_update(toolkit, tools), **named}


def auth_config_creation(
    toolkit: str, mode: str, name: str, credentials: Mapping[str, str]
) -> dict[str, Any]:
    """The request body creating a project auth config from the person's own values.

    Args:
        toolkit: The toolkit's slug.
        mode: The scheme the config authenticates with.
        name: The config's name in the person's Composio dashboard.
        credentials: The values its fields ask for, keyed by field name.

    Returns:
        The body of ``POST /api/v3.1/auth_configs``.
    """
    return {
        "toolkit": {"slug": toolkit},
        "auth_config": {
            "type": "use_custom_auth",
            "authScheme": mode,
            "name": name,
            "credentials": dict(credentials),
        },
    }
