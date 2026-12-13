"""``lia-ops-get``: one GET to a service on this host's loopback, and nothing else.

A general HTTP client is never read-allowed: it reaches anywhere and sends
anything. The monitoring stack and the application's probes listen on the
host's loopback, and reading them is what an operations task needs — so the
kit has a helper that can do only that: this host, one port, one path, a
bounded answer, no proxy and no redirect followed (it would lead off the host).
"""

from __future__ import annotations

import re
import sys
import urllib.error
import urllib.request
from collections.abc import Sequence
from typing import IO, Any

MAX_BYTES = 200_000
_TIMEOUT_SECONDS = 10
_PORT = re.compile(r"[0-9]{1,5}")
#: An absolute path of printable characters: no blank, no control character.
_PATH = re.compile(r"/[\x21-\x7e]{0,2000}")
#: What a service DOES, rather than says, on a plain GET of its last path
#: segment: the log and trace stores of the monitoring stack stop or flush, a
#: notification server publishes. This helper runs with no confirmation.
_ACTS = re.compile(r"/(?:shutdown|flush|quit|reload|publish|send|trigger)/?", re.IGNORECASE)
_USAGE = "usage: lia-ops-get <port> <path>   (GET http://127.0.0.1:<port><path>)"
_ONLY_READS = "lia-ops-get only reads: this path asks the service to act, and was not requested."


def _acts(path: str) -> bool:
    """Whether a path asks a service to act: judged on the path, never on its query."""
    resource = path.split("?", 1)[0].split("#", 1)[0]
    found = _ACTS.search(resource)
    return found is not None and found.end() == len(resource)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect is answered as the status it is, never followed."""

    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


def main(argv: Sequence[str] | None = None, *, stdout: IO[str] | None = None) -> int:
    """Print what a loopback service answers to one GET.

    Args:
        argv: The port and the path; the process's arguments by default.
        stdout: Where the answer is printed.

    Returns:
        0 for an answer, 1 when the service refused or did not answer, 2 for
        anything but a port and a path to read.
    """
    words = list(sys.argv[1:] if argv is None else argv)
    out = sys.stdout if stdout is None else stdout
    valid = len(words) == 2 and _PORT.fullmatch(words[0]) and _PATH.fullmatch(words[1])
    if not valid or not 1 <= int(words[0]) <= 65535:
        out.write(_USAGE + "\n")
        return 2
    port, path = int(words[0]), words[1]
    if _acts(path):
        out.write(_ONLY_READS + "\n")
        return 2
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
    try:
        with opener.open(f"http://127.0.0.1:{port}{path}", timeout=_TIMEOUT_SECONDS) as response:
            body = response.read(MAX_BYTES + 1)
    except urllib.error.HTTPError as refusal:
        excerpt = refusal.read(MAX_BYTES).decode("utf-8", "replace")
        out.write(f"HTTP {refusal.code}\n{excerpt}\n")
        return 1
    except (OSError, ValueError) as exc:
        out.write(f"no answer from 127.0.0.1:{port}: {type(exc).__name__}\n")
        return 1
    out.write(body[:MAX_BYTES].decode("utf-8", "replace") + "\n")
    if len(body) > MAX_BYTES:
        out.write(f"[lia-ops-get: cut at {MAX_BYTES} bytes]\n")
    return 0
