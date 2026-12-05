"""What makes a skill key acceptable (ADR-327 amendment 2026-12-04).

A person types, in a skill's or a plugin's own screen, a KEY one of its commands
needs: the name of the environment variable the command reads, the host the key
may travel to, the header it travels in, and the key itself.

The key never enters the sandbox (ADR-298): a command holds a per-run opaque
token under the variable's name, and the egress proxy swaps it for the real key
on that host alone — in the declared header, or in the address's query. A name,
a host and a header are therefore rules of the proxy as much as of this screen,
and they are decided HERE, once, for the route that stores a key and the run
that carries it:

- the NAME is one a command reads as a key, never one the sandbox or its tools
  read as configuration (the proxy, a trusted CA, the loader's path);
- the HOST is the exact form the proxy matches (``egress.hosts``);
- the HEADER is a header NAME; the proxy matches it whatever its case, and
  keeps whatever precedes the token in its value (``Bearer`` — both measured on
  the proxy, 2026-12-04);
- the VALUE is one line of visible characters, long enough to be removed
  from whatever a command prints (the scrub's own bound: a shorter value is
  not searched for, so it is not kept).
"""

from __future__ import annotations

import re
from typing import Final

from src.core.constants import (
    PYTHON_SANDBOX_EGRESS_TOKEN_ENV_PREFIX,
    SKILL_KEY_HEADER_MAX_CHARS,
    SKILL_KEY_NAME_MAX_CHARS,
)
from src.domains.agents.python_sandbox.egress.hosts import InvalidHost, normalize_hosts
from src.domains.agents.python_sandbox.egress.scrub import MIN_SECRET_CHARS
from src.domains.skills.sandbox_env import SANDBOX_OWN_ENV

#: A variable's name as a POSIX shell exports it, in the usual upper case.
_NAME: Final = re.compile(rf"^[A-Z][A-Z0-9_]{{0,{SKILL_KEY_NAME_MAX_CHARS - 1}}}$")
#: A header's name (RFC 9110 token, the characters real services use).
_HEADER: Final = re.compile(rf"^[A-Za-z][A-Za-z0-9-]{{0,{SKILL_KEY_HEADER_MAX_CHARS - 1}}}$")
#: Names a process or its tools read as CONFIGURATION whatever their value: a
#: key under one of them would redirect the run instead of authenticating it.
_READ_AS_CONFIGURATION: Final = frozenset(
    {
        "PATH",
        "IFS",
        "ENV",
        "BASH_ENV",
        "SHELL",
        "LD_PRELOAD",
        "LD_LIBRARY_PATH",
        "LD_AUDIT",
        "PYTHONSTARTUP",
        "PYTHONHOME",
        "NODE_OPTIONS",
        "NODE_PATH",
        "HTTP_PROXY",
        "ALL_PROXY",
        "NO_PROXY",
        "LANG",
        "LC_ALL",
        "TZ",
    }
)


class InvalidSkillKey(ValueError):
    """A key the screen must refuse, named by the field at fault.

    Attributes:
        field: ``name``, ``host``, ``header_name`` or ``value``.
        reason: A stable code the screen translates — never the value typed.
    """

    def __init__(self, field: str, reason: str) -> None:
        super().__init__(f"{field}: {reason}")
        self.field = field
        self.reason = reason


def valid_name(raw: str) -> str:
    """The variable's name, or the reason it cannot be one.

    Args:
        raw: What the person typed.

    Returns:
        The name, trimmed.

    Raises:
        InvalidSkillKey: ``malformed`` (not ``UPPER_SNAKE``, or too long) or
            ``reserved`` — a name LIA sets in the sandbox itself, one of its
            connector tokens, or one a tool reads as configuration.
    """
    name = raw.strip()
    if not _NAME.fullmatch(name):
        raise InvalidSkillKey("name", "malformed")
    if (
        name in SANDBOX_OWN_ENV
        or name in _READ_AS_CONFIGURATION
        or name.startswith(PYTHON_SANDBOX_EGRESS_TOKEN_ENV_PREFIX)
    ):
        raise InvalidSkillKey("name", "reserved")
    return name


def valid_host(raw: str) -> str:
    """The host in the exact form the proxy matches.

    Args:
        raw: What the person typed — a bare hostname.

    Returns:
        The lowercase hostname.

    Raises:
        InvalidSkillKey: ``malformed`` for an address, a port, an IP literal or
            anything the proxy could not match exactly.
    """
    try:
        return normalize_hosts([raw], cap=1)[0]
    except InvalidHost as exc:
        raise InvalidSkillKey("host", "malformed") from exc


def valid_header(raw: str) -> str:
    """The header's name, as typed (the proxy matches it whatever its case).

    Args:
        raw: What the person typed.

    Returns:
        The header name, trimmed.

    Raises:
        InvalidSkillKey: ``malformed`` for anything but a header name.
    """
    header = raw.strip()
    if not _HEADER.fullmatch(header):
        raise InvalidSkillKey("header_name", "malformed")
    return header


def valid_value(raw: str, *, max_chars: int) -> str:
    """The key itself: one line of visible characters.

    Args:
        raw: What the person typed or pasted.
        max_chars: The longest value this instance keeps.

    Returns:
        The key, without the blanks a paste leaves around it.

    Raises:
        InvalidSkillKey: ``empty``, ``too_short`` (under the length the output
            scrub searches for), ``too_long``, or ``malformed`` for a line
            break or a control character — a header could not carry it.
    """
    value = raw.strip()
    if not value:
        raise InvalidSkillKey("value", "empty")
    if len(value) < MIN_SECRET_CHARS:
        raise InvalidSkillKey("value", "too_short")
    if len(value) > max_chars:
        raise InvalidSkillKey("value", "too_long")
    if any(ord(char) < 0x20 or ord(char) == 0x7F for char in value):
        raise InvalidSkillKey("value", "malformed")
    return value


__all__ = [
    "MIN_SECRET_CHARS",
    "InvalidSkillKey",
    "valid_header",
    "valid_host",
    "valid_name",
    "valid_value",
]
