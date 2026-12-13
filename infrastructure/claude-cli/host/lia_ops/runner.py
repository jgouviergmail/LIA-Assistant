"""One run of the CLI, from its request to its verdict.

The runner is started detached by the gate and owes nothing to the connection
that asked for it: an action may restart LIA itself, and the verdict must still
be there for whoever comes back. It is bounded by its wall clock alone — at the
deadline the CLI and everything it started are stopped, then killed.

What it stores is scrubbed of the credential: every line of the CLI's stream
before anything reads it, and the verdict again before it is written.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import IO, Any

from lia_ops import selftest
from lia_ops.cli import build_argv, build_env, find_cli, hook_command
from lia_ops.policy import Policy, load_policy
from lia_ops.request import KIND_SELFTEST, RunRequest, parse_request, parse_selftest_request
from lia_ops.runs import RunStore
from lia_ops.stream import StreamReader, progress_event, scrub

#: The CLI could not be started at all.
ERROR_LAUNCH = "launch_failed"

#: Between asking the CLI to stop and killing it.
_STOP_GRACE_SECONDS = 5
#: How long the last lines of a finished CLI are waited for.
_DRAIN_SECONDS = 5
_STDERR_TAIL_CHARS = 2000
_SIGKILL = getattr(signal, "SIGKILL", signal.SIGTERM)


def _signal_group(process: subprocess.Popen[bytes], signum: int) -> None:
    """Signal the CLI and everything it started (it leads its own session)."""
    try:
        os.killpg(process.pid, signum)
    except AttributeError:
        # No process group on this platform: the process alone.
        process.kill()
    except OSError:
        # Already gone.
        return


def _stop(process: subprocess.Popen[bytes]) -> None:
    """Stop a run that reached its wall clock: asked, then killed."""
    _signal_group(process, signal.SIGTERM)
    try:
        process.wait(timeout=_STOP_GRACE_SECONDS)
    except subprocess.TimeoutExpired:
        _signal_group(process, _SIGKILL)
        process.wait()


def _feed(stdin: IO[bytes], prompt: str) -> None:
    """Give the CLI its prompt; a CLI that died before reading it is not an error here."""
    try:
        stdin.write(prompt.encode("utf-8"))
        stdin.close()
    except OSError:
        return


def _pump(stdout: IO[bytes], take: Callable[[str], None]) -> None:
    for raw in stdout:
        take(raw.decode("utf-8", "replace").rstrip("\r\n"))


def _tail(path: os.PathLike[str]) -> str:
    try:
        with open(path, encoding="utf-8", errors="replace") as stderr:
            return stderr.read()[-_STDERR_TAIL_CHARS:].strip()
    except OSError:
        return ""


def _settle(
    request: RunRequest, store: RunStore, verdict: dict[str, Any], stderr_tail: str
) -> dict[str, Any]:
    """Complete, scrub and store a verdict; a self-test's is evaluated and remembered."""
    verdict["run_id"] = request.run_id
    if verdict["status"] == "failed":
        verdict["stderr_tail"] = stderr_tail
    if request.kind == KIND_SELFTEST:
        verdict["selftest"] = selftest.evaluate(verdict)
        selftest.record(store, verdict, verdict["selftest"])
    scrubbed: dict[str, Any] = json.loads(scrub(json.dumps(verdict), [request.credential.value]))
    store.write_verdict(request.run_id, scrubbed)
    # The verdict holds stderr's last words, redacted: the raw file does not stay.
    store.drop_stderr(request.run_id)
    return scrubbed


def execute(
    request: RunRequest,
    store: RunStore,
    policy: Policy,
    *,
    command: Sequence[str],
    environ: Mapping[str, str],
) -> dict[str, Any]:
    """Run the CLI once and state what it did.

    Args:
        request: The run; its directory already exists in the store.
        store: The host's runs.
        policy: The kit's policy.
        command: The command that starts the CLI.
        environ: The gate's environment (named variables only cross).

    Returns:
        The verdict, as stored.
    """
    run_id, secrets = request.run_id, [request.credential.value]
    reader = StreamReader()
    started = time.monotonic()

    def take(line: str) -> None:
        line = scrub(line, secrets)
        reader.feed(line)
        event = progress_event(line)
        if event is None:
            return
        try:
            store.append_event(run_id, event)
        except OSError:
            # Progress is lost, the run goes on: its verdict is what is owed.
            return

    def verdict_of(exit_code: int | None, timed_out: bool) -> dict[str, Any]:
        return reader.verdict(
            hook_records=store.hook_records(run_id),
            policy=policy,
            exit_code=exit_code,
            timed_out=timed_out,
            elapsed_ms=int((time.monotonic() - started) * 1000),
        )

    try:
        with open(store.stderr_path(run_id), "wb") as stderr:
            process = subprocess.Popen(
                build_argv(command, request, policy, hook=hook_command()),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=stderr,
                env=build_env(request, hook_log=store.hook_log(run_id), base=environ),
                cwd=store.workspace(),
                start_new_session=True,
            )
    except OSError as exc:
        failure = verdict_of(None, False)
        failure["error_code"] = ERROR_LAUNCH
        return _settle(request, store, failure, exc.strerror or "")

    assert process.stdin is not None and process.stdout is not None
    pump = threading.Thread(target=_pump, args=(process.stdout, take), daemon=True)
    feeder = threading.Thread(target=_feed, args=(process.stdin, request.prompt), daemon=True)
    pump.start()
    feeder.start()
    exit_code: int | None
    timed_out = False
    try:
        exit_code = process.wait(timeout=request.timeout_seconds)
    except subprocess.TimeoutExpired:
        timed_out, exit_code = True, None
        _stop(process)
    # A command that left its session may still hold the pipe: the last lines
    # are waited for, never for ever.
    pump.join(timeout=_DRAIN_SECONDS)
    return _settle(
        request, store, verdict_of(exit_code, timed_out), _tail(store.stderr_path(run_id))
    )


def main(argv: Sequence[str] | None = None) -> int:
    """Entry of the detached runner: ``lia-ops-run <kind> <state dir>``, the request on stdin.

    The gate validated the request before starting this process; it is read
    again here by the same code, so the runner trusts no intermediate form.

    Args:
        argv: The run's kind and the kit's state directory; the process's by default.

    Returns:
        The exit status, 0 once a verdict is stored.
    """
    kind, root = (sys.argv[1:] if argv is None else argv)[:2]
    text = sys.stdin.read()
    policy, store = load_policy(), RunStore(Path(root))
    if kind == KIND_SELFTEST:
        request = selftest.request(*parse_selftest_request(text))
    else:
        request = parse_request(text, policy)
    # No CLI found: the launch fails on this name, and the verdict says so.
    command = find_cli() or ["claude"]
    execute(request, store, policy, command=command, environ=os.environ)
    return 0
