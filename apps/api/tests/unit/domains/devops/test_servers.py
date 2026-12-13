"""The hosts a deployment declares: read whole, or set aside with the field at fault.

A declaration is addresses and account names: its defect is told by a code and
by the names of the fields, never by their values. An entry of an older shape
is not half-applied — the host it meant would be reached with the wrong trust.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from src.domains.devops.servers import (
    DEFECT_DUPLICATE_NAME,
    DEFECT_INVALID_ENTRY,
    DEFECT_NOT_A_LIST,
    parse_servers,
)

pytestmark = pytest.mark.unit

_ADDRESS = "host.docker.internal"


def _ssh(**changes: Any) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "name": "prod",
        "description": "The production host",
        "host": _ADDRESS,
        "port": 2022,
        "username": "lia-ops",
        "client_key_path": "/run/lia-ops/id_ed25519",
        "host_key_path": "/run/lia-ops/host_key.pub",
    }
    entry.update(changes)
    return {key: value for key, value in entry.items() if value is not ...}


class TestAValidDeclaration:
    def test_an_ssh_host_gives_its_gate(self) -> None:
        registry = parse_servers(json.dumps([_ssh()]))

        assert registry.defect is None
        target = registry.servers[0].target()
        assert (target.transport, target.host, target.port) == ("ssh", _ADDRESS, 2022)
        assert target.username == "lia-ops"
        assert target.client_key_path == "/run/lia-ops/id_ed25519"
        assert target.host_key_path == "/run/lia-ops/host_key.pub"

    def test_a_local_gate_needs_only_its_command(self) -> None:
        entry = {"name": "dev", "transport": "local", "command": ["python3", "-I", "/opt/gate"]}

        target = parse_servers(json.dumps([entry])).servers[0].target()

        assert (target.transport, target.command) == ("local", ("python3", "-I", "/opt/gate"))

    def test_the_first_host_is_the_default_and_the_others_go_by_name(self) -> None:
        registry = parse_servers(json.dumps([_ssh(), _ssh(name="staging")]))

        assert registry.named("").name == "prod"  # type: ignore[union-attr]
        assert registry.named("staging").name == "staging"  # type: ignore[union-attr]
        assert registry.named("elsewhere") is None

    @pytest.mark.parametrize("raw", ["", "[]"])
    def test_no_host_declared_is_no_defect(self, raw: str) -> None:
        registry = parse_servers(raw)

        assert registry.servers == () and registry.defect is None
        assert registry.named("") is None


class TestADeclarationSetAside:
    @pytest.mark.parametrize("raw", ["{not json", '{"name": "prod"}', '"prod"'])
    def test_a_value_that_is_no_list(self, raw: str) -> None:
        registry = parse_servers(raw)

        assert registry.defect == DEFECT_NOT_A_LIST and registry.servers == ()

    @pytest.mark.parametrize(
        ("changes", "field"),
        [
            ({"host_key_path": ...}, "host_key_path"),
            ({"username": ""}, "username"),
            ({"port": 70000}, "port"),
            ({"name": "Prod Server"}, "name"),
            ({"transport": "telnet"}, "transport"),
            ({"ssh_key_path": "/keys/id"}, "ssh_key_path"),
            ({"max_turns": 10}, "max_turns"),
            ({"allowed_claude_tools": ["Bash"]}, "allowed_claude_tools"),
        ],
    )
    def test_an_entry_of_another_shape_names_its_field_and_no_host_is_kept(
        self, changes: dict[str, Any], field: str
    ) -> None:
        """One bad entry sets the whole value aside: a host is never reached half-configured."""
        registry = parse_servers(json.dumps([_ssh(name="first"), _ssh(**changes)]))

        assert registry.defect == DEFECT_INVALID_ENTRY and registry.servers == ()
        assert field in registry.fields

    def test_a_defect_never_repeats_a_value(self) -> None:
        registry = parse_servers(json.dumps([_ssh(port="not-a-port", host=_ADDRESS)]))

        assert _ADDRESS not in " ".join(registry.fields)
        assert "lia-ops" not in " ".join(registry.fields)

    def test_two_hosts_cannot_share_a_name(self) -> None:
        registry = parse_servers(json.dumps([_ssh(), _ssh()]))

        assert registry.defect == DEFECT_DUPLICATE_NAME and registry.servers == ()

    def test_a_local_gate_without_a_command_is_refused(self) -> None:
        registry = parse_servers(json.dumps([{"name": "dev", "transport": "local"}]))

        assert registry.defect == DEFECT_INVALID_ENTRY and registry.fields == ("command",)

    def test_an_entry_that_is_no_object_is_refused(self) -> None:
        assert parse_servers('["prod"]').defect == DEFECT_INVALID_ENTRY
