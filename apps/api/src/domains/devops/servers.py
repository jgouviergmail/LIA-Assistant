"""The hosts an administrator can operate, as the deployment declares them.

``DEVOPS_SERVERS`` is a JSON array, one object per host. Each entry says how
the host's gate is reached: over SSH with LIA's key and the host's PINNED key
(both written by the kit's installer on the host), or as a local process in
development. An entry of another shape is not half-applied: the whole value is
set aside and the defect is said — to the administration screen and to whoever
asks for a run — by a code and the names of the fields at fault, never by the
values, which are addresses and account names.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from src.core.config import get_settings
from src.infrastructure.devops.gate import GateTarget

#: Why a task cannot reach a host at all, as failure codes (``core.i18n_devops``).
#: No host is declared.
CODE_NO_SERVER = "no_server"
#: No host of the name asked is declared.
CODE_UNKNOWN_SERVER = "unknown_server"
#: The declaration was set aside as a whole.
CODE_SERVERS_INVALID = "servers_invalid"

#: The value is not a JSON array.
DEFECT_NOT_A_LIST = "not_a_list"
#: An entry does not have the declared shape.
DEFECT_INVALID_ENTRY = "invalid_entry"
#: Two entries share a name.
DEFECT_DUPLICATE_NAME = "duplicate_name"

#: What each transport needs to reach a gate.
_NEEDED_BY_TRANSPORT: dict[str, tuple[str, ...]] = {
    "ssh": ("host", "username", "client_key_path", "host_key_path"),
    "local": ("command",),
}


class DevOpsServer(BaseModel):
    """One host, and how its gate is reached."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(
        pattern=r"^[a-z0-9][a-z0-9_-]{0,31}$",
        description="The name the administrator and the assistant call this host by.",
    )
    description: str = Field(
        default="", max_length=200, description="What this host is, for the assistant."
    )
    transport: Literal["ssh", "local"] = Field(
        default="ssh", description="`ssh` for a host, `local` for a process of this container."
    )
    host: str = Field(default="", max_length=253, description="The host's address (ssh).")
    port: int = Field(default=22, ge=1, le=65535, description="The host's SSH port (ssh).")
    username: str = Field(default="", max_length=32, description="The operations account (ssh).")
    client_key_path: str = Field(default="", description="LIA's private key file (ssh).")
    host_key_path: str = Field(default="", description="The host's pinned public key file (ssh).")
    command: tuple[str, ...] = Field(
        default=(), description="The command that starts the gate (local)."
    )

    def missing_fields(self) -> tuple[str, ...]:
        """The fields this entry's transport needs and does not have."""
        needed = _NEEDED_BY_TRANSPORT[self.transport]
        return tuple(name for name in needed if not getattr(self, name))

    @model_validator(mode="after")
    def _its_transport_is_complete(self) -> Self:
        if self.missing_fields():
            raise ValueError("incomplete for its transport")
        return self

    def target(self) -> GateTarget:
        """Where this host's gate is."""
        return GateTarget(
            transport=self.transport,
            host=self.host,
            port=self.port,
            username=self.username,
            client_key_path=self.client_key_path,
            host_key_path=self.host_key_path,
            command=self.command,
        )


@dataclass(frozen=True, slots=True)
class ServerRegistry:
    """The declared hosts, or why the declaration was set aside.

    Attributes:
        servers: The hosts, in the declared order (the first is the default).
        defect: A code when the declaration is not usable; None otherwise.
        fields: The names of the fields at fault — never their values.
    """

    servers: tuple[DevOpsServer, ...] = ()
    defect: str | None = None
    fields: tuple[str, ...] = ()

    def named(self, name: str) -> DevOpsServer | None:
        """The host of this name; the first one for an empty name."""
        if not name:
            return self.servers[0] if self.servers else None
        return next((server for server in self.servers if server.name == name), None)


def _fields_at_fault(entry: object, error: ValidationError) -> tuple[str, ...]:
    """The names of the fields a refused entry got wrong — never their values."""
    named = {str(issue["loc"][0]) for issue in error.errors() if issue["loc"]}
    if not named and isinstance(entry, dict):
        # The entry is well-formed but incomplete for its transport.
        transport = entry.get("transport", "ssh")
        named = {name for name in _NEEDED_BY_TRANSPORT.get(transport, ()) if not entry.get(name)}
    return tuple(sorted(named))


def parse_servers(raw: str) -> ServerRegistry:
    """Read a ``DEVOPS_SERVERS`` value.

    Args:
        raw: The JSON text.

    Returns:
        The hosts, or the defect that set the whole value aside.
    """
    try:
        entries = json.loads(raw or "[]")
    except ValueError:
        return ServerRegistry(defect=DEFECT_NOT_A_LIST)
    if not isinstance(entries, list):
        return ServerRegistry(defect=DEFECT_NOT_A_LIST)
    servers: list[DevOpsServer] = []
    for entry in entries:
        try:
            servers.append(DevOpsServer.model_validate(entry))
        except ValidationError as error:
            return ServerRegistry(
                defect=DEFECT_INVALID_ENTRY, fields=_fields_at_fault(entry, error)
            )
    if len({server.name for server in servers}) != len(servers):
        return ServerRegistry(defect=DEFECT_DUPLICATE_NAME, fields=("name",))
    return ServerRegistry(servers=tuple(servers))


def configured_servers() -> ServerRegistry:
    """The hosts this deployment declares."""
    return parse_servers(get_settings().devops_servers)


__all__ = [
    "CODE_NO_SERVER",
    "CODE_SERVERS_INVALID",
    "CODE_UNKNOWN_SERVER",
    "DEFECT_DUPLICATE_NAME",
    "DEFECT_INVALID_ENTRY",
    "DEFECT_NOT_A_LIST",
    "DevOpsServer",
    "ServerRegistry",
    "configured_servers",
    "parse_servers",
]
