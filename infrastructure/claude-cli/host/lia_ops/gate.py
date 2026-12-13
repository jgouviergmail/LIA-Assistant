"""The gate: the ONE entry of the kit.

On a host it is sshd's forced command for the operations account: whoever
holds LIA's key can ask for these verbs and nothing else — no shell, no path,
no option. In development LIA's API calls it as a local process. The request
is the verb line (the command line, else what the connection asked to run) and,
for the verbs that take one, a JSON body on stdin. Every answer is a line of
JSON on stdout; a refusal carries a code and the field at fault, never the
content that was refused.

Verbs:

- ``info`` — the protocol, the CLI's version, whether the host passed its
  self-test, the kit's limits and the policy it enforces;
- ``start`` — one run (body: the request, credential included). Answers at
  once: the run goes on detached, whatever happens to this connection;
- ``selftest`` — the kit's own run of canaries (body: model and credential);
- ``follow <run> <offset>`` — the run's progress from an offset, as it comes,
  then its verdict;
- ``result <run>`` — the verdict, ``pending``, or what became of a dead run;
- ``check`` — which of these commands the hard list refuses, whether these
  added read patterns are valid (body: both lists);
- ``cli-update [version]`` — the CLI installs its native build, the newest or
  the one named, never during a run.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
import time
import traceback
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import IO, Any

from lia_ops import KIT_ROOT, PROTOCOL, kit_fingerprint, lock, selftest
from lia_ops.cli import BIN_DIR, base_env, cli_version, find_cli
from lia_ops.policy import Policy, PolicyError, load_policy
from lia_ops.request import (
    CODE_INVALID,
    CODE_PROTOCOL,
    KIND_SELFTEST,
    KIND_TASK,
    LIMITS,
    RequestError,
    parse_request,
    parse_selftest_request,
)
from lia_ops.runs import STATE_DIR, RunExists, RunStore
from lia_ops.stream import StreamReader

#: The CLI version the kit was measured on, installed by ``install.sh``.
PINNED_CLI_VERSION_PATH = KIT_ROOT / "CLI_VERSION"

#: A run nobody is running any more ended with no verdict of its own.
ERROR_INTERRUPTED = "interrupted"

#: The CLI's install of a version ended on an error; the CLI still starts.
CODE_CLI_ERROR = "cli_error"
#: After an update, the CLI no longer states its version: nothing runs until it is repaired.
CODE_CLI_UNUSABLE = "cli_unusable"

#: One ``follow`` lasts no longer than the longest run, and says where to resume.
FOLLOW_MAX_SECONDS = LIMITS["timeout_max_seconds"] + 120
_POLL_SECONDS = 0.5
#: A quiet run still writes this often: a caller that left is then noticed.
_BEAT_SECONDS = 15
_UPDATE_TIMEOUT_SECONDS = 900
#: What an update installs when no version is named: the target the CLI's own
#: ``update`` checks by default (« Checking for updates to latest version »).
_NEWEST = "latest"
_DETAIL_CHARS = 1500
_BODY_MAX_CHARS = 1_000_000
_VERSION = re.compile(r"\d+\.\d+\.\d+|latest|stable")
_OFFSET = re.compile(r"\d{1,9}")

Emit = Callable[[dict[str, Any]], None]


class _Refusal(Exception):
    """A request the gate answers with an error line."""

    def __init__(self, code: str, field: str | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.field = field

    def answer(self) -> dict[str, Any]:
        answer: dict[str, Any] = {"t": "error", "code": self.code}
        if self.field:
            answer["field"] = self.field
        return answer


def _pinned_cli_version() -> str | None:
    try:
        return PINNED_CLI_VERSION_PATH.read_text(encoding="utf-8").strip() or None
    except OSError:
        return None


def _info(store: RunStore, policy: Policy, environ: Mapping[str, str]) -> dict[str, Any]:
    command = find_cli()
    version = cli_version(command, environ) if command else None
    return {
        "t": "info",
        "protocol": PROTOCOL,
        "kit": kit_fingerprint(),
        "cli_version": version,
        "pinned_cli_version": _pinned_cli_version(),
        "selftest": store.selftest(),
        "ready": selftest.holds(store, version),
        "busy": lock.held(store.lock_path),
        "limits": LIMITS,
        "policy": policy.public(),
    }


def _interrupted(store: RunStore, policy: Policy, run_id: str) -> dict[str, Any]:
    """Settle a run nobody is running any more: said once, then kept."""
    verdict = StreamReader().verdict(
        hook_records=[], policy=policy, exit_code=None, timed_out=False, elapsed_ms=0
    )
    verdict.update(
        error_code=ERROR_INTERRUPTED,
        run_id=run_id,
        stderr_tail="",
        commands=[
            {
                "command": event.get("command", ""),
                "description": event.get("description", ""),
                "outcome": "unknown",
            }
            for event in store.events(run_id, 0)
            if event.get("t") == "command"
        ],
    )
    store.write_verdict(run_id, verdict)
    # A dead run's stderr was never redacted (the gate does not hold its credential).
    store.drop_stderr(run_id)
    return verdict


def _settled(store: RunStore, policy: Policy, run_id: str) -> dict[str, Any] | None:
    """A run's verdict; None while it is still running."""
    verdict = store.verdict(run_id)
    if verdict is not None or lock.held(store.lock_path):
        return verdict
    # No runner is alive. Its verdict may have landed between the two looks.
    return store.verdict(run_id) or _interrupted(store, policy, run_id)


def _spawn_runner(
    kind: str, text: str, descriptor: int, store: RunStore, environ: Mapping[str, str]
) -> None:
    """Start the detached runner, which inherits the lock and reads the request on stdin."""
    with open(store.root / "runner.log", "wb") as log:
        process = subprocess.Popen(
            [sys.executable, "-I", str(BIN_DIR / "lia-ops-run"), kind, str(store.root)],
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=log,
            env=base_env(environ),
            cwd=store.root,
            start_new_session=True,
            pass_fds=(descriptor,),
        )
    assert process.stdin is not None
    try:
        process.stdin.write(text.encode("utf-8"))
        process.stdin.close()
    except OSError:
        # The runner died before reading: its run is settled « interrupted »
        # by whoever looks next.
        return


def _run_id_of(kind: str, text: str, policy: Policy) -> str:
    """Validate a start request whole, and name its run."""
    try:
        if kind == KIND_SELFTEST:
            return parse_selftest_request(text)[0]
        return parse_request(text, policy).run_id
    except RequestError as refusal:
        raise _Refusal(refusal.code, refusal.field) from refusal


def _start(
    kind: str, text: str, store: RunStore, policy: Policy, environ: Mapping[str, str]
) -> dict[str, Any]:
    run_id = _run_id_of(kind, text, policy)
    command = find_cli()
    if command is None:
        raise _Refusal("cli_missing")
    if kind == KIND_TASK and not selftest.holds(store, cli_version(command, environ)):
        raise _Refusal("selftest_required")
    if store.exists(run_id):
        raise _Refusal("run_exists")
    descriptor = lock.acquire(store.lock_path)
    if descriptor is None:
        raise _Refusal("busy")
    try:
        # The lock is ours: whatever has no verdict is dead.
        for orphan in store.unsettled():
            _interrupted(store, policy, orphan)
        store.purge()
        try:
            store.create(run_id)
        except RunExists as exc:
            raise _Refusal("run_exists") from exc
        _spawn_runner(kind, text, descriptor, store, environ)
    finally:
        os.close(descriptor)
    return {"t": "started", "run_id": run_id}


def _follow(store: RunStore, policy: Policy, run_id: str, offset: int, emit: Emit) -> None:
    """A run's progress from an offset, as it comes, then its verdict."""
    deadline = time.monotonic() + FOLLOW_MAX_SECONDS
    beat = time.monotonic()
    while True:
        # The verdict is looked at first: a runner writes it last, so every
        # event is already there when it is.
        verdict = _settled(store, policy, run_id)
        events = store.events(run_id, offset)
        for event in events:
            emit(event)
        offset += len(events)
        if verdict is not None:
            emit(verdict)
            return
        now = time.monotonic()
        if now >= deadline:
            emit({"t": "more", "offset": offset})
            return
        if now - beat >= _BEAT_SECONDS:
            emit({"t": "alive", "offset": offset})
            beat = now
        time.sleep(_POLL_SECONDS)


def _check(text: str, policy: Policy) -> dict[str, Any]:
    """Judge commands against the hard list, and added read patterns against their contract."""
    try:
        body = json.loads(text)
    except ValueError as exc:
        raise _Refusal(CODE_INVALID) from exc
    if not isinstance(body, dict):
        raise _Refusal(CODE_INVALID)
    if body.get("protocol") != PROTOCOL:
        raise _Refusal(CODE_PROTOCOL)
    commands, patterns = body.get("commands", []), body.get("extra_allow", [])
    if not isinstance(commands, list) or not all(isinstance(item, str) for item in commands):
        raise _Refusal(CODE_INVALID, "commands")
    if not isinstance(patterns, list) or not all(isinstance(item, str) for item in patterns):
        raise _Refusal(CODE_INVALID, "extra_allow")
    try:
        policy.checked_extra_allow(patterns)
        patterns_valid = len(patterns) <= LIMITS["extra_allow_max"]
    except PolicyError:
        patterns_valid = False
    judged = []
    for command in commands:
        rule = policy.hard_rule(command)
        judged.append({"hard": {"id": rule.id, "why": rule.why} if rule else None})
    return {"t": "checked", "commands": judged, "extra_allow_valid": patterns_valid}


def _cli_update(version: str | None, store: RunStore, environ: Mapping[str, str]) -> dict[str, Any]:
    """Install the CLI's native build, the newest or the one named.

    The next run then waits for a self-test on the new version. Always the CLI's
    ``install``, never its ``update``: on a CLI a package manager installed, ``update``
    reinstalls through that manager, and measured 2026-12-08 on the development image
    (npm 12, which runs no install script it was not told to allow) it printed
    « Successfully updated », exited 0 and left a 500-byte launcher where the CLI was.
    ``install`` puts the native build in place whatever installed the CLI before, the
    layout ``install.sh`` gives a host. And an update is done when the CLI states its
    version afterwards, never from the command's own exit status.
    """
    command = find_cli()
    if command is None:
        raise _Refusal("cli_missing")
    descriptor = lock.acquire(store.lock_path)
    if descriptor is None:
        raise _Refusal("busy")
    try:
        before = cli_version(command, environ)
        try:
            done = subprocess.run(
                [*command, "install", version or _NEWEST],
                capture_output=True,
                text=True,
                timeout=_UPDATE_TIMEOUT_SECONDS,
                check=False,
                env=base_env(environ),
            )
            ran, detail = done.returncode == 0, done.stdout + done.stderr
        except (OSError, subprocess.SubprocessError) as exc:
            ran, detail = False, type(exc).__name__
        after = cli_version(find_cli() or command, environ)
    finally:
        os.close(descriptor)
    answer: dict[str, Any] = {
        "t": "cli_updated",
        "ok": ran and after is not None,
        "before": before,
        "after": after,
        "detail": detail[-_DETAIL_CHARS:].strip(),
    }
    if after is None:
        # Nothing runs on this host until its CLI starts again: that is what is said.
        answer["code"] = CODE_CLI_UNUSABLE
    elif not ran:
        answer["code"] = CODE_CLI_ERROR
    return answer


def _known_run(store: RunStore, run_id: str) -> str:
    if not store.exists(run_id):
        raise _Refusal("unknown_run" if _is_run_id(store, run_id) else "bad_request")
    return run_id


def _is_run_id(store: RunStore, run_id: str) -> bool:
    try:
        store.run_dir(run_id)
    except ValueError:
        return False
    return True


@dataclass(frozen=True, slots=True)
class _Asked:
    """What a verb answers with: where its body is read, where it answers, the kit's state."""

    stdin: IO[str]
    emit: Emit
    environ: Mapping[str, str]
    store: RunStore
    policy: Policy

    def body(self) -> str:
        """The request's body, bounded."""
        return self.stdin.read(_BODY_MAX_CHARS)


def _no_arguments(args: Sequence[str]) -> bool:
    return not args


def _a_run_and_an_offset(args: Sequence[str]) -> bool:
    return len(args) == 2 and _OFFSET.fullmatch(args[1]) is not None


def _a_run(args: Sequence[str]) -> bool:
    return len(args) == 1


def _a_version_or_none(args: Sequence[str]) -> bool:
    return not args or (len(args) == 1 and _VERSION.fullmatch(args[0]) is not None)


def _answer_info(args: Sequence[str], asked: _Asked) -> None:
    asked.emit(_info(asked.store, asked.policy, asked.environ))


def _answer_start(args: Sequence[str], asked: _Asked) -> None:
    asked.emit(_start(KIND_TASK, asked.body(), asked.store, asked.policy, asked.environ))


def _answer_selftest(args: Sequence[str], asked: _Asked) -> None:
    asked.emit(_start(KIND_SELFTEST, asked.body(), asked.store, asked.policy, asked.environ))


def _answer_follow(args: Sequence[str], asked: _Asked) -> None:
    run_id = _known_run(asked.store, args[0])
    _follow(asked.store, asked.policy, run_id, int(args[1]), asked.emit)


def _answer_result(args: Sequence[str], asked: _Asked) -> None:
    run_id = _known_run(asked.store, args[0])
    asked.emit(_settled(asked.store, asked.policy, run_id) or {"t": "pending"})


def _answer_check(args: Sequence[str], asked: _Asked) -> None:
    asked.emit(_check(asked.body(), asked.policy))


def _answer_cli_update(args: Sequence[str], asked: _Asked) -> None:
    asked.emit(_cli_update(args[0] if args else None, asked.store, asked.environ))


#: Each verb: the arguments it takes, and how it answers. Nothing else is asked of the gate.
_VERBS: dict[str, tuple[Callable[[Sequence[str]], bool], Callable[[Sequence[str], _Asked], None]]]
_VERBS = {
    "info": (_no_arguments, _answer_info),
    "start": (_no_arguments, _answer_start),
    "selftest": (_no_arguments, _answer_selftest),
    "follow": (_a_run_and_an_offset, _answer_follow),
    "result": (_a_run, _answer_result),
    "check": (_no_arguments, _answer_check),
    "cli-update": (_a_version_or_none, _answer_cli_update),
}


def _dispatch(
    words: Sequence[str],
    stdin: IO[str],
    emit: Emit,
    environ: Mapping[str, str],
    store: RunStore,
    policy: Policy,
) -> None:
    """Answer one request; anything but a verb and its arguments is refused."""
    verb, args = (words[0], list(words[1:])) if words else ("", [])
    taken = _VERBS.get(verb)
    if taken is None or not taken[0](args):
        raise _Refusal("bad_request")
    taken[1](args, _Asked(stdin, emit, environ, store, policy))


def main(
    argv: Sequence[str] | None = None,
    *,
    stdin: IO[str] | None = None,
    stdout: IO[str] | None = None,
    environ: Mapping[str, str] | None = None,
    root: Path = STATE_DIR,
) -> int:
    """Answer one request of the gate.

    Args:
        argv: The verb line; the process's by default, else what the SSH
            connection asked to run (``SSH_ORIGINAL_COMMAND``).
        stdin: Where a request body is read.
        stdout: Where the answer lines go.
        environ: The gate's environment.
        root: The kit's state directory.

    Returns:
        0 once the request is answered — a refusal is an answer — and 1 when
        the gate itself failed.
    """
    source = sys.stdin if stdin is None else stdin
    sink = sys.stdout if stdout is None else stdout
    env = os.environ if environ is None else environ

    def emit(answer: dict[str, Any]) -> None:
        sink.write(json.dumps(answer) + "\n")
        sink.flush()

    try:
        words = list(sys.argv[1:] if argv is None else argv)
        try:
            words = words or shlex.split(env.get("SSH_ORIGINAL_COMMAND", ""))
        except ValueError as exc:
            raise _Refusal("bad_request") from exc
        _dispatch(words, source, emit, env, RunStore(root), load_policy())
    except _Refusal as refusal:
        emit(refusal.answer())
    except BrokenPipeError:
        # Whoever asked has left; a run goes on without them.
        return 0
    except Exception:
        traceback.print_exc()
        emit({"t": "error", "code": "gate_failed"})
        return 1
    return 0
