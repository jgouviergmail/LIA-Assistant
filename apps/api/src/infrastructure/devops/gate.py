"""Talking to a host's operations kit through its gate: one protocol, two transports.

The kit installed on a host (``infrastructure/claude-cli/host``) is the one
authority there: it validates every request again, enforces its own policy and
owns the Claude CLI's stream. This module is the API's only way to it.

- ``ssh`` — a host. The connection authenticates with LIA's key and trusts ONE
  host key, the pinned one: a host that answers with another key is not the
  host, and nothing is sent to it. sshd forces the gate as the only command of
  the operations account, so the « command » sent is the verb line.
- ``local`` — development: the gate is a process of the API's own container.

A request is a verb line and, for the verbs that take one, a JSON body on
stdin. Every answer is a line of JSON. A refusal of the kit carries a code and
the field at fault, never the content it refused — so does every error raised
here: a code is a bounded word, safe to log.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncGenerator, Awaitable, Callable, Mapping
from contextlib import aclosing
from dataclasses import dataclass
from typing import Any, Final, Literal
from uuid import UUID

#: The gate could not be reached at all.
CODE_UNREACHABLE: Final = "host_unreachable"
#: The host answered with another key than the pinned one.
CODE_HOST_KEY: Final = "host_key"
#: The host refused LIA's key.
CODE_AUTH: Final = "host_auth"
#: No answer within the time allowed.
CODE_TIMEOUT: Final = "gate_timeout"
#: What came back is not the gate's protocol.
CODE_PROTOCOL: Final = "gate_protocol"
#: A key file or the local gate is missing on LIA's side.
CODE_CONFIGURATION: Final = "gate_configuration"

#: An idle followed run still writes this often (the kit's beat is 15 s): the
#: transport's own keepalive notices a host that vanished between two beats.
_KEEPALIVE_SECONDS: Final = 20

#: The longest answer line read. A verdict carries a report and every command of
#: its run on ONE line, so that line is as long as they are — megabytes, far past
#: what a library's line reader takes (asyncio refuses a line of 64 KiB, asyncssh
#: cut one near 2 MiB: both measured). Beyond this, a host is not speaking the
#: protocol, and is not waited for with memory.
LINE_MAX_BYTES = 32 * 1024 * 1024
_CHUNK_BYTES: Final = 64 * 1024

#: Reads up to that many bytes; empty at the end of the stream.
_Read = Callable[[int], Awaitable[bytes]]


class GateError(Exception):
    """The gate was not reached, or refused. ``code`` is a bounded word, never content."""

    def __init__(self, code: str, field: str | None = None) -> None:
        super().__init__(code if field is None else f"{code}:{field}")
        self.code = code
        self.field = field


class GateUnreachable(GateError):
    """No usable answer came back: the transport, the trust or the protocol failed."""


class GateRefusal(GateError):
    """The kit answered, and refused: its own code (``busy``, ``selftest_required``…)."""


@dataclass(frozen=True, slots=True)
class GateTarget:
    """Where a gate is, and how it is reached.

    Attributes:
        transport: ``ssh`` for a host, ``local`` for a process of this container.
        host: The host's address (ssh).
        port: The host's SSH port (ssh).
        username: The operations account (ssh).
        client_key_path: LIA's private key (ssh).
        host_key_path: The host's pinned public key (ssh).
        command: The command that starts the gate (local).
    """

    transport: Literal["ssh", "local"]
    host: str = ""
    port: int = 22
    username: str = ""
    client_key_path: str = ""
    host_key_path: str = ""
    command: tuple[str, ...] = ()


async def _lines_of(read: _Read) -> AsyncGenerator[str]:
    """Split a byte stream into its lines, whatever their length.

    The transports' own line readers are not used: each bounds a line far below
    a verdict's, one by refusing it and one by cutting it.

    Args:
        read: Reads the next bytes of the stream.

    Yields:
        Each line, decoded, without its line ending.

    Raises:
        GateUnreachable: A line longer than ``LINE_MAX_BYTES``.
    """
    pending = bytearray()
    while chunk := await read(_CHUNK_BYTES):
        scanned = len(pending)
        pending += chunk
        while (end := pending.find(b"\n", scanned)) >= 0:
            if end > LINE_MAX_BYTES:
                raise GateUnreachable(CODE_PROTOCOL)
            yield bytes(pending[:end]).decode("utf-8", "replace").rstrip("\r")
            del pending[: end + 1]
            scanned = 0
        if len(pending) > LINE_MAX_BYTES:
            raise GateUnreachable(CODE_PROTOCOL)
    if pending:
        yield bytes(pending).decode("utf-8", "replace").rstrip("\r")


def _answer(line: str) -> dict[str, Any]:
    """One answer line of the gate, or the error it stands for."""
    try:
        answer = json.loads(line)
    except ValueError as exc:
        raise GateUnreachable(CODE_PROTOCOL) from exc
    if not isinstance(answer, dict) or not isinstance(answer.get("t"), str):
        raise GateUnreachable(CODE_PROTOCOL)
    if answer["t"] == "error":
        field = answer.get("field")
        raise GateRefusal(str(answer.get("code")), field if isinstance(field, str) else None)
    return answer


class Gate:
    """One host's gate."""

    def __init__(self, target: GateTarget, *, timeout_seconds: float) -> None:
        """Bind a gate.

        Args:
            target: Where the gate is.
            timeout_seconds: How long a connection and a one-answer verb may take.
        """
        self._target = target
        self._timeout = timeout_seconds

    async def ask(self, *words: str, body: Mapping[str, Any] | None = None) -> dict[str, Any]:
        """Ask a verb that gives one answer.

        Args:
            *words: The verb and its arguments.
            body: The request body, for the verbs that take one.

        Returns:
            The gate's answer.

        Raises:
            GateRefusal: The kit refused, by its own code.
            GateUnreachable: No usable answer came back.
        """
        answer: dict[str, Any] | None = None
        try:
            async with asyncio.timeout(self._timeout):
                async with aclosing(self._lines(words, body)) as lines:
                    async for line in lines:
                        answer = _answer(line)
        except TimeoutError as exc:
            raise GateUnreachable(CODE_TIMEOUT) from exc
        if answer is None:
            raise GateUnreachable(CODE_PROTOCOL)
        return answer

    async def follow(self, run_id: UUID, offset: int) -> AsyncGenerator[dict[str, Any]]:
        """A run's progress from an offset, as it comes, then its verdict.

        The stream is not bounded here: whoever follows bounds its own wait,
        and closes this iterator when it stops listening (``aclosing``).

        Args:
            run_id: The run.
            offset: How many progress events the follower already holds.

        Yields:
            Each answer line: ``started``, ``command``, ``tool``, ``note``,
            ``alive``, then ``verdict`` — or ``more`` with the offset to resume
            from when the kit's own window ended first.

        Raises:
            GateRefusal: The kit refused, by its own code.
            GateUnreachable: The stream broke or was not the protocol.
        """
        seen = False
        async with aclosing(self._lines(("follow", str(run_id), str(offset)), None)) as lines:
            async for line in lines:
                seen = True
                yield _answer(line)
        if not seen:
            raise GateUnreachable(CODE_PROTOCOL)

    def _lines(self, words: tuple[str, ...], body: Mapping[str, Any] | None) -> AsyncGenerator[str]:
        payload = "" if body is None else json.dumps(body)
        if self._target.transport == "local":
            return self._local_lines(words, payload)
        return self._ssh_lines(words, payload)

    async def _ssh_lines(self, words: tuple[str, ...], payload: str) -> AsyncGenerator[str]:
        # Imported where it is used: the SSH stack is loaded by a worker that
        # reaches a host, not by every worker at boot.
        import asyncssh

        target = self._target
        try:
            pinned = await asyncio.to_thread(asyncssh.read_public_key, target.host_key_path)
            client_key = await asyncio.to_thread(asyncssh.read_private_key, target.client_key_path)
        except (OSError, asyncssh.KeyImportError) as exc:
            raise GateUnreachable(CODE_CONFIGURATION) from exc
        try:
            async with asyncssh.connect(
                target.host,
                port=target.port,
                username=target.username,
                client_keys=[client_key],
                # ONE trusted key, the pinned one: no known_hosts file, no CA.
                known_hosts=([pinned], [], []),
                agent_path=None,
                config=[],
                connect_timeout=self._timeout,
                keepalive_interval=_KEEPALIVE_SECONDS,
            ) as connection:
                # Bytes, not text: the lines are split here (see ``_lines_of``). asyncssh
                # 2.25 types the process by its ``input`` alone, so the stream type the
                # ``encoding=None`` decides is stated where the process is bound.
                process: asyncssh.SSHClientProcess[bytes] = await connection.create_process(
                    " ".join(words), encoding=None
                )
                process.stdin.write(payload.encode("utf-8"))
                process.stdin.write_eof()
                async for line in _lines_of(process.stdout.read):
                    yield line
        except asyncssh.HostKeyNotVerifiable as exc:
            raise GateUnreachable(CODE_HOST_KEY) from exc
        except asyncssh.PermissionDenied as exc:
            raise GateUnreachable(CODE_AUTH) from exc
        except TimeoutError as exc:
            raise GateUnreachable(CODE_TIMEOUT) from exc
        except (OSError, asyncssh.Error) as exc:
            raise GateUnreachable(CODE_UNREACHABLE) from exc

    async def _local_lines(self, words: tuple[str, ...], payload: str) -> AsyncGenerator[str]:
        try:
            process = await asyncio.create_subprocess_exec(
                *self._target.command,
                *words,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
            )
        except OSError as exc:
            raise GateUnreachable(CODE_CONFIGURATION) from exc
        assert process.stdin is not None and process.stdout is not None
        try:
            process.stdin.write(payload.encode("utf-8"))
            await process.stdin.drain()
            process.stdin.close()
            async for line in _lines_of(process.stdout.read):
                yield line
        except (BrokenPipeError, ConnectionResetError) as exc:
            raise GateUnreachable(CODE_UNREACHABLE) from exc
        finally:
            # A follower that stops listening ends the gate's reader; the run
            # itself is detached and goes on.
            if process.returncode is None:
                process.kill()
            await process.wait()


__all__ = [
    "CODE_AUTH",
    "CODE_CONFIGURATION",
    "CODE_HOST_KEY",
    "CODE_PROTOCOL",
    "CODE_TIMEOUT",
    "CODE_UNREACHABLE",
    "Gate",
    "GateError",
    "GateRefusal",
    "GateTarget",
    "GateUnreachable",
]
