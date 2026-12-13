"""The Composio acts' drafts no test records (ADR-413), built as production builds them."""

from __future__ import annotations

from uuid import UUID, uuid4

from src.domains.agents.application.action_preparation import build_action_content
from src.domains.agents.application.composio_action_schemas import (
    ComposioConnectInput,
    ComposioConnectObservation,
    ComposioConnectPatch,
    ComposioDisconnectInput,
    ComposioDisconnectObservation,
    ComposioDisconnectPatch,
    ComposioServerSnapshot,
    ComposioToolkitSnapshot,
    ComposioToolsInput,
    ComposioToolsObservation,
    ComposioToolsPatch,
    server_target,
    toolkit_target,
    tools_target,
)
from src.domains.agents.application.composio_action_specs import (
    COMPOSIO_CONNECT_OPERATION,
    COMPOSIO_DISCONNECT_OPERATION,
    COMPOSIO_TOOLS_OPERATION,
)
from src.infrastructure.mcp.composio_contract import ToolkitConnectionKind
from tests.unit.domains.agents.application.cards.drafts import prepared

_SERVER = ComposioServerSnapshot(
    server_id=UUID(int=7),
    name="Gmail",
    toolkit="gmail",
    status="active",
    is_enabled=True,
)


def composio_connection(connection: ToolkitConnectionKind) -> dict[str, object]:
    """An app of the person's catalogue to connect, in one way of connecting."""
    toolkit = ComposioToolkitSnapshot(
        slug="gmail", name="Gmail", connection=connection, state="available", tools_count=61
    )
    target = {"composio_connect": toolkit_target(toolkit)}
    return prepared(
        build_action_content(
            uuid4(),
            COMPOSIO_CONNECT_OPERATION,
            ComposioConnectPatch(
                composio_connect=ComposioConnectObservation(
                    request=ComposioConnectInput(slug="gmail"), expected=toolkit
                )
            ),
            target,
            target,
        )
    )


def composio_disconnection() -> dict[str, object]:
    """One of the person's Composio servers to disconnect."""
    return prepared(
        build_action_content(
            uuid4(),
            COMPOSIO_DISCONNECT_OPERATION,
            ComposioDisconnectPatch(
                composio_disconnect=ComposioDisconnectObservation(
                    request=ComposioDisconnectInput(server_id=_SERVER.server_id), expected=_SERVER
                )
            ),
            {"composio_disconnect": server_target(_SERVER)},
            {"composio_disconnect": None},
        )
    )


def composio_tool_choice() -> dict[str, object]:
    """A server whose exposed tools the person changes."""
    exposed = ("GMAIL_SEND_EMAIL", "GMAIL_FETCH_EMAILS")
    chosen = ("GMAIL_FETCH_EMAILS",)
    return prepared(
        build_action_content(
            uuid4(),
            COMPOSIO_TOOLS_OPERATION,
            ComposioToolsPatch(
                composio_tools=ComposioToolsObservation(
                    request=ComposioToolsInput(server_id=_SERVER.server_id, tools=chosen),
                    expected=_SERVER,
                    exposed=exposed,
                )
            ),
            {"composio_tools": tools_target(_SERVER, exposed)},
            {"composio_tools": tools_target(_SERVER, chosen)},
        )
    )


def built_composio_drafts() -> dict[str, list[dict[str, object]]]:
    """Each Composio act, each way an app connects."""
    return {
        "composio.connect": [
            composio_connection(connection)
            for connection in ("none", "managed", "oauth", "credentials", "setup")
        ],
        "composio.disconnect": [composio_disconnection()],
        "composio.tools.update": [composio_tool_choice()],
    }
