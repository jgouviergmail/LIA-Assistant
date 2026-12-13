"""The API's only way to a host's operations kit: one protocol over two transports.

Over SSH the client is real and so is the server (asyncssh, in process): what
is proven is the boundary itself — LIA's key, the PINNED host key and no other,
the verb line, the body on stdin, the answer lines as they come.
"""

from __future__ import annotations

import asyncio
import json
import sys
from collections.abc import AsyncIterator
from contextlib import aclosing
from dataclasses import replace
from pathlib import Path
from typing import Any
from uuid import UUID

import asyncssh
import pytest

from src.infrastructure.devops.gate import (
    Gate,
    GateRefusal,
    GateTarget,
    GateUnreachable,
)

pytestmark = pytest.mark.unit

_RUN = UUID("0d6f3c1e-2a54-4b1b-9d57-0c5a1e7a9a01")
_VERDICT = {"t": "verdict", "status": "succeeded", "run_id": str(_RUN)}


class _Kit:
    """What the stand-in gate was asked, and what it answers."""

    def __init__(self) -> None:
        self.asked: list[tuple[str, str]] = []
        self.answers: dict[str, list[Any]] = {
            "info": [{"t": "info", "protocol": 1}],
            "start": [{"t": "started", "run_id": str(_RUN)}],
            f"follow {_RUN} 0": [
                {"t": "started", "cli_version": "9.9.9", "model": "m"},
                {"t": "command", "command": "docker ps", "description": ""},
                _VERDICT,
            ],
            f"result {_RUN}": [{"t": "error", "code": "unknown_run"}],
            "check": [{"t": "error", "code": "invalid_request", "field": "commands"}],
            "garbage": ["not json"],
            "silent": [],
        }
        self.delay = 0.0

    async def serve(self, process: asyncssh.SSHServerProcess[str]) -> None:
        body = await process.stdin.read()
        self.asked.append((process.command or "", body))
        await asyncio.sleep(self.delay)
        for answer in self.answers.get(
            process.command or "", [{"t": "error", "code": "bad_request"}]
        ):
            process.stdout.write((answer if isinstance(answer, str) else json.dumps(answer)) + "\n")
        process.exit(0)


@pytest.fixture
def kit() -> _Kit:
    return _Kit()


@pytest.fixture
async def ssh_target(kit: _Kit, tmp_path: Path) -> AsyncIterator[GateTarget]:
    """A real SSH server on the loopback, whose only command is the stand-in gate."""
    host_key = asyncssh.generate_private_key("ssh-ed25519")
    client_key = asyncssh.generate_private_key("ssh-ed25519")
    (tmp_path / "id_ed25519").write_bytes(client_key.export_private_key())
    (tmp_path / "authorized_keys").write_bytes(client_key.export_public_key())
    (tmp_path / "host_key.pub").write_bytes(host_key.export_public_key())
    server = await asyncssh.create_server(
        asyncssh.SSHServer,
        "127.0.0.1",
        0,
        server_host_keys=[host_key],
        authorized_client_keys=str(tmp_path / "authorized_keys"),
        process_factory=kit.serve,
    )
    yield GateTarget(
        transport="ssh",
        host="127.0.0.1",
        port=server.sockets[0].getsockname()[1],
        username="lia-ops",
        client_key_path=str(tmp_path / "id_ed25519"),
        host_key_path=str(tmp_path / "host_key.pub"),
    )
    server.close()
    await server.wait_closed()


def _gate(target: GateTarget, timeout: float = 10.0) -> Gate:
    return Gate(target, timeout_seconds=timeout)


class TestAskingOverSsh:
    async def test_the_verb_and_its_body_reach_the_kit_and_its_answer_comes_back(
        self, ssh_target: GateTarget, kit: _Kit
    ) -> None:
        answer = await _gate(ssh_target).ask("start", body={"protocol": 1, "prompt": "é"})

        assert answer == {"t": "started", "run_id": str(_RUN)}
        assert kit.asked == [("start", json.dumps({"protocol": 1, "prompt": "é"}))]

    async def test_a_verb_with_no_body_sends_none(self, ssh_target: GateTarget, kit: _Kit) -> None:
        assert (await _gate(ssh_target).ask("info"))["protocol"] == 1
        assert kit.asked == [("info", "")]

    async def test_a_refusal_of_the_kit_is_raised_with_its_code_and_field(
        self, ssh_target: GateTarget
    ) -> None:
        with pytest.raises(GateRefusal) as refusal:
            await _gate(ssh_target).ask("check", body={"protocol": 1})

        assert (refusal.value.code, refusal.value.field) == ("invalid_request", "commands")

    @pytest.mark.parametrize("verb", ["garbage", "silent"])
    async def test_an_answer_that_is_not_the_protocol_is_no_answer(
        self, ssh_target: GateTarget, verb: str
    ) -> None:
        with pytest.raises(GateUnreachable) as failure:
            await _gate(ssh_target).ask(verb)

        assert failure.value.code == "gate_protocol"


class TestWhoIsTrusted:
    async def test_no_other_host_key_than_the_pinned_one(
        self, ssh_target: GateTarget, tmp_path: Path
    ) -> None:
        """A host that answers with another key is not the host: nothing is sent to it."""
        other = asyncssh.generate_private_key("ssh-ed25519")
        (tmp_path / "other.pub").write_bytes(other.export_public_key())
        target = replace(ssh_target, host_key_path=str(tmp_path / "other.pub"))

        with pytest.raises(GateUnreachable) as failure:
            await _gate(target).ask("info")

        assert failure.value.code == "host_key"

    async def test_a_key_the_host_does_not_know_is_an_authentication_failure(
        self, ssh_target: GateTarget, tmp_path: Path
    ) -> None:
        stranger = asyncssh.generate_private_key("ssh-ed25519")
        (tmp_path / "stranger").write_bytes(stranger.export_private_key())
        target = replace(ssh_target, client_key_path=str(tmp_path / "stranger"))

        with pytest.raises(GateUnreachable) as failure:
            await _gate(target).ask("info")

        assert failure.value.code == "host_auth"

    @pytest.mark.parametrize("missing", ["client_key_path", "host_key_path"])
    async def test_a_key_file_that_is_not_there_is_a_configuration_failure(
        self, ssh_target: GateTarget, tmp_path: Path, missing: str
    ) -> None:
        target = replace(ssh_target, **{missing: str(tmp_path / "absent")})

        with pytest.raises(GateUnreachable) as failure:
            await _gate(target).ask("info")

        assert failure.value.code == "gate_configuration"

    async def test_nothing_listening_is_unreachable(self, ssh_target: GateTarget) -> None:
        target = replace(ssh_target, port=1)

        with pytest.raises(GateUnreachable) as failure:
            await _gate(target).ask("info")

        assert failure.value.code == "host_unreachable"

    async def test_a_host_that_does_not_answer_in_time_is_a_timeout(
        self, ssh_target: GateTarget, kit: _Kit
    ) -> None:
        kit.delay = 5

        with pytest.raises(GateUnreachable) as failure:
            await _gate(ssh_target, timeout=0.5).ask("info")

        assert failure.value.code == "gate_timeout"


class TestFollowing:
    async def test_events_come_in_order_and_end_at_the_verdict(
        self, ssh_target: GateTarget
    ) -> None:
        async with aclosing(_gate(ssh_target).follow(_RUN, 0)) as events:
            seen = [event async for event in events]

        assert [event["t"] for event in seen] == ["started", "command", "verdict"]
        assert seen[-1] == _VERDICT

    async def test_a_follower_that_stops_listening_leaves_nothing_open(
        self, ssh_target: GateTarget
    ) -> None:
        """Unclosed transports are errors in this suite: leaving early must close them."""
        async with aclosing(_gate(ssh_target).follow(_RUN, 0)) as events:
            async for event in events:
                assert event["t"] == "started"
                break

    async def test_a_verdict_far_longer_than_a_buffer_arrives_whole(
        self, ssh_target: GateTarget, kit: _Kit
    ) -> None:
        """A report is a document, and a verdict lists every command: the line that carries
        them is as long as they are. A transport that cut or refused a long line would be the
        answer that never came back."""
        report = "é" * 1_500_000 + " — the end"
        verdict = {"t": "verdict", "status": "succeeded", "report": report}
        kit.answers[f"follow {_RUN} 0"] = [{"t": "command", "command": "docker ps"}, verdict]
        kit.answers[f"result {_RUN}"] = [verdict]

        async with aclosing(_gate(ssh_target).follow(_RUN, 0)) as events:
            followed = [event async for event in events]
        asked = await _gate(ssh_target).ask("result", str(_RUN))

        assert followed[-1]["report"] == report and asked["report"] == report

    async def test_a_line_beyond_any_verdict_is_not_the_protocol(
        self, ssh_target: GateTarget, kit: _Kit, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Bounded all the same: a host that never ends its line is not waited for with memory."""
        monkeypatch.setattr("src.infrastructure.devops.gate.LINE_MAX_BYTES", 4096)
        kit.answers[f"result {_RUN}"] = [{"t": "verdict", "report": "x" * 20_000}]

        with pytest.raises(GateUnreachable) as failure:
            await _gate(ssh_target).ask("result", str(_RUN))

        assert failure.value.code == "gate_protocol"

    async def test_a_refusal_while_following_is_raised(self, ssh_target: GateTarget) -> None:
        other = UUID("1d6f3c1e-2a54-4b1b-9d57-0c5a1e7a9a02")

        with pytest.raises(GateRefusal) as refusal:
            async with aclosing(_gate(ssh_target).follow(other, 0)) as events:
                _ = [event async for event in events]

        assert refusal.value.code == "bad_request"


@pytest.mark.skipif(
    sys.platform == "win32",
    reason="the local gate is a process of a Linux container; this suite's Windows loop starts none",
)
class TestTheLocalTransport:
    """Development: the gate is a process of the API's own container."""

    @pytest.fixture
    def local_target(self, tmp_path: Path) -> GateTarget:
        script = tmp_path / "gate.py"
        script.write_text(
            "import json, sys\n"
            "words, body = sys.argv[1:], sys.stdin.read()\n"
            "if words == ['info']:\n"
            "    print(json.dumps({'t': 'info', 'protocol': 1, 'body': body}))\n"
            "elif words[:1] == ['follow']:\n"
            "    print(json.dumps({'t': 'note', 'text': words[1] + ':' + words[2]}), flush=True)\n"
            "    print(json.dumps({'t': 'verdict', 'status': 'succeeded'}))\n"
            "elif words == ['start']:\n"
            "    print(json.dumps({'t': 'started', 'echo': json.loads(body)['protocol']}))\n"
            "elif words == ['result', 'long']:\n"
            "    print(json.dumps({'t': 'verdict', 'report': 'x' * int(body or 0)}))\n"
            "else:\n"
            "    print(json.dumps({'t': 'error', 'code': 'bad_request'}))\n",
            encoding="utf-8",
        )
        return GateTarget(transport="local", command=(sys.executable, str(script)))

    async def test_a_verb_is_asked_of_a_local_process(self, local_target: GateTarget) -> None:
        assert await _gate(local_target).ask("start", body={"protocol": 1}) == {
            "t": "started",
            "echo": 1,
        }

    async def test_a_run_is_followed_through_it(self, local_target: GateTarget) -> None:
        async with aclosing(_gate(local_target).follow(_RUN, 7)) as events:
            seen = [event async for event in events]

        assert seen == [
            {"t": "note", "text": f"{_RUN}:7"},
            {"t": "verdict", "status": "succeeded"},
        ]

    async def test_a_refusal_is_raised_the_same_way(self, local_target: GateTarget) -> None:
        with pytest.raises(GateRefusal) as refusal:
            await _gate(local_target).ask("result", str(_RUN))

        assert refusal.value.code == "bad_request"

    async def test_a_verdict_far_longer_than_a_buffer_arrives_whole(
        self, local_target: GateTarget
    ) -> None:
        """A subprocess pipe reads lines of 64 KiB by default: a report is longer than that."""
        answer = await _gate(local_target).ask("result", "long", body=2_000_000)  # type: ignore[arg-type]

        assert len(answer["report"]) == 2_000_000

    async def test_a_line_beyond_any_verdict_is_not_the_protocol(
        self, local_target: GateTarget, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr("src.infrastructure.devops.gate.LINE_MAX_BYTES", 4096)

        with pytest.raises(GateUnreachable) as failure:
            await _gate(local_target).ask("result", "long", body=20_000)  # type: ignore[arg-type]

        assert failure.value.code == "gate_protocol"

    async def test_a_gate_that_is_not_installed_is_a_configuration_failure(self) -> None:
        target = GateTarget(transport="local", command=("/no/such/dir/lia-ops-gate",))

        with pytest.raises(GateUnreachable) as failure:
            await _gate(target).ask("info")

        assert failure.value.code == "gate_configuration"
