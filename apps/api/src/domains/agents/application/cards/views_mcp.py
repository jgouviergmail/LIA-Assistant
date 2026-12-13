"""The cards of the MCP server operations: personal servers and shared ones (ADR-410).

A server is named by its name and the host it lives on. Who drives it and when
LIA asks before its tools are said in the settings screen's own words — the
screen composes « who drives » from two fields, and the card reads them as it
does. What no row shows is said: a remote service kept, an authorization the
provider keeps, a discovery that may be paid for.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Final

from src.domains.agents.application.cards.engine import choice_words
from src.domains.agents.application.cards.model import (
    CardContext,
    Consequence,
    Fact,
    Kind,
    Nature,
    Show,
    View,
    said_when_false,
)
from src.domains.agents.display.icons import Icons
from src.infrastructure.mcp.confirmation import effective_react_expand

__all__ = ["MCP_VIEWS", "confirmation_words", "driver_words", "seconds"]

_FAMILY: Final = "mcp"

_CONFIGURED: Final = "personal_mcp_configuration"
_TESTED: Final = "personal_mcp_connection"
_DELETED: Final = "personal_mcp_server_delete"
_DESCRIBED: Final = "personal_mcp_description"
_DISCONNECTED: Final = "personal_mcp_oauth_disconnect"
_AUTHORIZED: Final = "personal_mcp_oauth"
_SETTINGS: Final = "personal_mcp_settings"
_STATE: Final = "personal_mcp_state"
_SHARED: Final = "shared_mcp_server"
# The person's Composio apps (ADR-413): named by the vendor's name, never by a slug or id.
_CONNECT: Final = "composio_connect"
_DISCONNECT: Final = "composio_disconnect"
_TOOLS_CHOSEN: Final = "composio_tools"

#: What a confirmation never chosen for a server stands for (``Fact.nothing``):
#: it follows the account's strategy.
_INHERITED: Final = "inherit"
_CONFIRMATIONS: Final[Mapping[object, str]] = {
    True: "always",
    False: "as_declared",
    _INHERITED: _INHERITED,
}
_SAID_BELOW: Final = "said by the sentence below"


def driver_words(server: object, context: CardContext) -> str:
    """Who drives a server, as the settings screen composes it from two fields.

    No dedicated agent: LIA uses its tools directly; an agent: in Pipeline only
    when the ReAct loop drives its tools itself (``effective_react_expand``,
    the instance's default for a server that never chose), else in both modes.
    """
    if not isinstance(server, Mapping):
        raise ValueError("A server's settings that are not a record")
    if server.get("iterative_mode") is not True:
        option = "direct"
    elif effective_react_expand(_choice(server.get("react_expand_iterative"))):
        option = "pipeline_agent"
    else:
        option = "agent_everywhere"
    return choice_words("mcp.driver", option, context)


def _choice(value: object) -> bool | None:
    return value if isinstance(value, bool) else None


def confirmation_words(value: object, context: CardContext) -> str:
    """When LIA asks before a server's tools, in the screen's words for that server."""
    option = _CONFIRMATIONS.get(value) if isinstance(value, bool | str) else None
    if option is None:
        raise ValueError("A confirmation choice the screen does not offer")
    return choice_words("mcp.confirmation", option, context)


def seconds(value: object, context: CardContext) -> str:
    """A wait, in seconds (« 60 s »)."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("A number of seconds that is not a whole number")
    return context.labels["card.word.seconds_count"].format(seconds=value)


def _server(root: str, show: Show = Show.ALWAYS) -> tuple[Fact, ...]:
    """What names a server on every card: its name and the host it lives on."""
    return (
        Fact(f"{root}.name", "card.label.server", show=show, icon=Icons.EXTENSION),
        Fact(f"{root}.endpoint_host", "card.label.address", show=show, icon=Icons.LINK),
    )


def _tools(root: str, path: str = "tool_count") -> Fact:
    return Fact(f"{root}.{path}", "card.label.tools", Kind.COUNT)


MCP_VIEWS: Final[Mapping[str, View]] = {
    "personal_mcp.configuration": View(
        nature=Nature.RUN,
        family=_FAMILY,
        facts=_server(_CONFIGURED),
        hidden={
            f"{_CONFIGURED}.creating": "a new server or the one named: its name says which",
            f"{_CONFIGURED}.server_id": "an identifier: the card names the server",
            f"{_CONFIGURED}.requires_private_browser_form": _SAID_BELOW,
        },
        consequences=(
            Consequence("card.note.private_form", f"{_CONFIGURED}.requires_private_browser_form"),
        ),
    ),
    "personal_mcp.connection.test": View(
        nature=Nature.RUN,
        family=_FAMILY,
        facts=(*_server(_TESTED), _tools(_TESTED)),
        hidden={
            f"{_TESTED}.contacts_endpoint": _SAID_BELOW,
            f"{_TESTED}.refreshes_discovery": _SAID_BELOW,
            f"{_TESTED}.may_compute_embeddings": _SAID_BELOW,
            f"{_TESTED}.may_use_platform_llm": "a description it may write: the same cost",
            f"{_TESTED}.may_call_read_me": "the server's own documentation tool, read",
            f"{_TESTED}.may_refresh_oauth_tokens": "its sign-in, kept fresh if it has one",
        },
        # The test's verdict and what it found — never an error's code.
        returned=(
            Fact(
                "personal_mcp_connection.connection_success",
                "card.label.connection_test",
                Kind.CHOICE,
                choices="connection_test",
            ),
            Fact("personal_mcp_connection.tool_count", "card.label.tools", Kind.COUNT),
        ),
        consequences=(
            Consequence("card.note.server_contacted", f"{_TESTED}.contacts_endpoint"),
            Consequence("card.note.discovery_counts", f"{_TESTED}.may_compute_embeddings"),
        ),
    ),
    "personal_mcp.delete": View(
        nature=Nature.DELETE,
        family=_FAMILY,
        facts=_server(_DELETED),
        consequences=(Consequence("card.note.remote_service_kept"),),
    ),
    "personal_mcp.description.regenerate": View(
        nature=Nature.RUN,
        family=_FAMILY,
        facts=(
            *_server(_DESCRIBED),
            _tools(_DESCRIBED),
            Fact(f"{_DESCRIBED}.domain_description", "card.label.current_description", Kind.BLOCK),
        ),
        hidden={
            f"{_DESCRIBED}.overwrites_description": _SAID_BELOW,
            f"{_DESCRIBED}.may_use_platform_llm": _SAID_BELOW,
            f"{_DESCRIBED}.uses_cached_metadata": "the tools it already knows: nothing contacted",
        },
        consequences=(
            Consequence("card.note.description_replaced", f"{_DESCRIBED}.overwrites_description"),
            Consequence("card.note.writing_counts", f"{_DESCRIBED}.may_use_platform_llm"),
        ),
    ),
    "personal_mcp.oauth.disconnect": View(
        nature=Nature.UPDATE,
        family=_FAMILY,
        facts=(
            *_server(_DISCONNECTED),
            Fact(
                f"{_DISCONNECTED}.status",
                "card.label.status",
                Kind.CHOICE,
                Show.CHANGED,
                choices="mcp.status",
            ),
        ),
        hidden={
            f"{_DISCONNECTED}.connection_tokens_removed": "the act itself, the title names it",
            f"{_DISCONNECTED}.keeps_client_credentials": "a new sign-in needs no new client",
        },
        consequences=(Consequence("card.note.provider_authorization_kept"),),
    ),
    "personal_mcp.oauth_authorize": View(
        nature=Nature.RUN,
        family=_FAMILY,
        facts=_server(_AUTHORIZED),
        hidden={
            f"{_AUTHORIZED}.requires_provider_authorization": _SAID_BELOW,
            f"{_AUTHORIZED}.requires_original_browser_completion": _SAID_BELOW,
        },
        consequences=(
            Consequence(
                "card.note.provider_page_opens", f"{_AUTHORIZED}.requires_provider_authorization"
            ),
        ),
    ),
    "personal_mcp.settings.update": View(
        nature=Nature.UPDATE,
        family=_FAMILY,
        facts=(
            Fact(f"{_SETTINGS}.name", "card.label.server", icon=Icons.EXTENSION),
            Fact(
                f"{_SETTINGS}.domain_description",
                "card.label.description",
                Kind.BLOCK,
                Show.CHANGED,
            ),
            Fact(
                f"{_SETTINGS}.timeout_seconds",
                "card.label.timeout",
                Kind.OWN,
                Show.CHANGED,
                words=seconds,
            ),
            Fact(
                _SETTINGS,
                "card.label.driver",
                Kind.OWN,
                Show.CHANGED,
                words=driver_words,
                reads=("iterative_mode", "react_expand_iterative"),
            ),
            Fact(
                f"{_SETTINGS}.hitl_required",
                "card.label.confirmation",
                Kind.OWN,
                Show.CHANGED,
                words=confirmation_words,
                nothing=_INHERITED,
            ),
            # Present on the « after » side alone, as the change it is.
            Fact(f"{_SETTINGS}.always_ask_tools", "card.label.always_ask_tools"),
            Fact(f"{_SETTINGS}.disabled_tools", "card.label.disabled_tools"),
        ),
    ),
    "personal_mcp.state.update": View(
        nature=Nature.UPDATE,
        family=_FAMILY,
        facts=(
            *_server(_STATE),
            Fact(
                f"{_STATE}.is_enabled",
                "card.label.status",
                Kind.CHOICE,
                Show.CHANGED,
                choices="switched",
                asked=f"{_STATE}.request.enabled",
            ),
        ),
        consequences=(
            Consequence(
                "card.note.session_disconnected",
                f"{_STATE}.is_enabled",
                said_when_false,
                changed_only=True,
            ),
        ),
    ),
    "shared_mcp_preferences.update": View(
        nature=Nature.UPDATE,
        family=_FAMILY,
        facts=(
            Fact(f"{_SHARED}.name", "card.label.server", icon=Icons.EXTENSION),
            _tools(_SHARED, "tools_count"),
            Fact(
                f"{_SHARED}.enabled_for_user",
                "card.label.for_your_account",
                Kind.CHOICE,
                Show.CHANGED,
                choices="switched",
                asked=f"{_SHARED}.enabled_for_user",
            ),
        ),
    ),
    "composio.connect": View(
        nature=Nature.RUN,
        family=_FAMILY,
        facts=(
            Fact(f"{_CONNECT}.name", "card.label.composio_app", icon=Icons.EXTENSION),
            Fact(
                f"{_CONNECT}.connection",
                "card.label.composio_connection",
                Kind.CHOICE,
                choices="composio_connection",
            ),
            _tools(_CONNECT, "tools_count"),
        ),
        # Where the connection stands: usable, to authorize on Composio's page, or prepared
        # elsewhere — never a link (the vendor's page is opened from the settings).
        returned=(
            Fact(
                f"{_CONNECT}.connect_status",
                "card.label.composio_result",
                Kind.CHOICE,
                choices="composio_connect",
            ),
        ),
        consequences=(Consequence("card.note.composio_connect"),),
    ),
    "composio.disconnect": View(
        nature=Nature.DELETE,
        family=_FAMILY,
        facts=(Fact(f"{_DISCONNECT}.name", "card.label.composio_app", icon=Icons.EXTENSION),),
        # Whether Composio could be told (its connector off, LIA's server alone went).
        returned=(
            Fact(
                f"{_DISCONNECT}.vendor_cleared",
                "card.label.composio_vendor",
                Kind.CHOICE,
                choices="composio_vendor_cleared",
            ),
        ),
        consequences=(Consequence("card.note.composio_disconnect"),),
    ),
    "composio.tools.update": View(
        nature=Nature.UPDATE,
        family=_FAMILY,
        facts=(
            Fact(f"{_TOOLS_CHOSEN}.name", "card.label.composio_app", icon=Icons.EXTENSION),
            Fact(f"{_TOOLS_CHOSEN}.tools", "card.label.composio_tools", show=Show.CHANGED),
            _tools(_TOOLS_CHOSEN),
        ),
        consequences=(Consequence("card.note.composio_tools"),),
    ),
}
