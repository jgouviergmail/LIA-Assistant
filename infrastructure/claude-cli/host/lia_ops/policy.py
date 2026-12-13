"""The command policy the kit enforces whatever the API sends.

What runs with no confirmation is a READ, recognised by the kit's own judge on the
command's structure (``reads.py``, R60). This file (``policy.json``, root-owned on a
host) holds the rest, in three sections:

- ``sql_reader_roles`` — the database roles a ``psql`` session reads as: the server
  refuses every write such a role attempts, so its queries are reads whatever their
  SQL (R64);
- ``hard`` — what is refused by the hook whatever was approved (``hook.py``). The
  owner's red line (2026-12-09): destruction never runs. A rule is a regular expression
  over the command, or a ``structure`` the kit reads off its parse (``concealed.py``:
  a program computed when it runs, R67). On a command proven to be a read the
  expressions read its skeleton, quoted strings blanked (R61), and a rule marked
  ``writes_only`` does not judge it (R62: the kit may be read, never changed). On any
  other command they read its text twice, as typed and without its quotes and
  backslashes, so ``"rm"`` or ``\\rm`` is the ``rm`` it runs. A net under the person's
  confirmation, not a sandbox: an obfuscated command is not recognised, and the read
  judge never calls it a read, so it reaches the person as what it is;
- ``deny_tools`` — a few of the hard classes again, in the CLI's rule syntax: a second
  layer should the hook ever fail to run.

The API can only ADD read patterns (an administrator's), each checked here.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

from lia_ops import KIT_ROOT, concealed, reads

POLICY_PATH = KIT_ROOT / "policy.json"

#: The rules the kit reads off a command's parse, by the name ``policy.json`` gives them.
STRUCTURES: dict[str, Callable[[str], bool]] = {
    "computed-program": concealed.computed_program,
}

#: What the second reading of a command that is no read removes: quotes, backslashes.
_QUOTING = str.maketrans("", "", "'\"\\")

#: One plain command family: words, then an optional trailing wildcard set off
#: by a space (``Bash(ss*)`` would also allow ``ssh``). No shell operator, no
#: quote, no expansion — a pattern is a family's name, never a script. No comma
#: either (the rules reach the CLI comma-joined), and no colon (``:*`` is a
#: second wildcard syntax of the CLI's).
_EXTRA_ALLOW = re.compile(r"Bash\(([A-Za-z0-9_./=@%+-]+(?: [A-Za-z0-9_./=@%+-]+)*)(?: \*)?\)")

#: A database role named plainly: what ``psql -U`` reads, never anything a shell expands.
_ROLE = re.compile(r"[a-z_][a-z0-9_]{0,62}")


class PolicyError(ValueError):
    """The policy file, or a pattern added to it, is not one the kit will enforce."""


@dataclass(frozen=True)
class HardRule:
    """One class of command that never runs.

    Attributes:
        id: The rule's name, which the API words in the reader's language.
        pattern: What it recognises in a command's text; None for a structural rule.
        why: Its reason, in the words the model and the person read.
        writes_only: Whether it leaves a command proven to be a read alone.
        structure: What it recognises in a command's parse (``STRUCTURES``), for a
            command that is no read; None for a rule of the text.
    """

    id: str
    pattern: re.Pattern[str] | None
    why: str
    writes_only: bool = False
    structure: Callable[[str], bool] | None = None

    def refuses(self, command: str, unquoted: str | None) -> bool:
        """Whether this rule refuses a command.

        Args:
            command: The command, or a proven read's skeleton.
            unquoted: The command without its quotes and backslashes; None for a
                proven read, which the structural rules leave alone.

        Returns:
            Whether the rule recognises it.
        """
        if self.structure is not None:
            return unquoted is not None and self.structure(command)
        if self.pattern is None:
            return False
        if self.pattern.search(command):
            return True
        return unquoted is not None and self.pattern.search(unquoted) is not None


@dataclass(frozen=True)
class Policy:
    """The baseline, compiled."""

    deny_tools: tuple[str, ...]
    hard: tuple[HardRule, ...]
    sql_reader_roles: tuple[str, ...]

    def hard_rule(self, command: str, *, read: bool = False) -> HardRule | None:
        """The first hard rule a command matches, or None.

        Args:
            command: The command as the CLI would run it, compound or not; for a
                proven read, its skeleton (``reads.Reading.skeleton``).
            read: Whether the read judge proved the command a read: the rules
                marked ``writes_only`` and the structural ones then leave it alone,
                and the expressions read the skeleton once.

        Returns:
            The rule that refuses it, in the file's order.
        """
        unquoted = None if read else command.translate(_QUOTING)
        for rule in self.hard:
            if read and rule.writes_only:
                continue
            if rule.refuses(command, unquoted):
                return rule
        return None

    def checked_extra_allow(self, patterns: Iterable[str]) -> tuple[str, ...]:
        """The read patterns an administrator added, each one checked.

        Args:
            patterns: Patterns in the CLI's rule syntax.

        Returns:
            The same patterns, in order.

        Raises:
            PolicyError: Naming the first pattern that is not one plain command
                family, or that the hard list refuses.
        """
        checked: list[str] = []
        for pattern in patterns:
            match = _EXTRA_ALLOW.fullmatch(pattern)
            if match is None:
                raise PolicyError(f"not a plain command family: {pattern!r}")
            refused = self.hard_rule(match.group(1))
            if refused is not None:
                raise PolicyError(f"refused by the hard rule {refused.id}: {pattern!r}")
            checked.append(pattern)
        return tuple(checked)

    def public(self) -> dict[str, object]:
        """What the API publishes of the policy: what is read, the rules, never their patterns."""
        return {
            "read_allow": list(reads.published()),
            "hard": [{"id": rule.id, "why": rule.why} for rule in self.hard],
        }


def _rules(data: dict[str, object], key: str) -> tuple[str, ...]:
    """A section of rules in the CLI's syntax, which reach it comma-joined."""
    value = data.get(key)
    if not isinstance(value, list) or not all(isinstance(item, str) and item for item in value):
        raise PolicyError(f"policy section {key!r} must be a list of non-empty strings")
    if any("," in item for item in value):
        raise PolicyError(f"a rule of policy section {key!r} holds a comma")
    return tuple(value)


def _roles(data: dict[str, object]) -> tuple[str, ...]:
    """The database roles that read: plain lowercase names only."""
    value = data.get("sql_reader_roles")
    if not isinstance(value, list):
        raise PolicyError("policy section 'sql_reader_roles' must be a list")
    if not all(isinstance(role, str) and _ROLE.fullmatch(role) for role in value):
        raise PolicyError("a reader role must be a plain lowercase name")
    return tuple(value)


def _hard_rule(entry: object) -> HardRule:
    """One rule of the hard list: an expression over the text, or a structure the kit reads."""
    if not isinstance(entry, dict):
        raise PolicyError("a hard rule must be an object")
    rule_id, why = entry.get("id"), entry.get("why")
    pattern, structure = entry.get("pattern"), entry.get("structure")
    if not all(isinstance(part, str) and part.strip() for part in (rule_id, why)):
        raise PolicyError("a hard rule needs an id and a reason")
    writes_only = entry.get("writes_only", False)
    if not isinstance(writes_only, bool):
        raise PolicyError(f"hard rule {rule_id!r}: 'writes_only' must be true or false")
    if (pattern is None) == (structure is None):
        raise PolicyError(f"hard rule {rule_id!r} needs a pattern or a structure, not both")
    if structure is not None:
        check = STRUCTURES.get(structure) if isinstance(structure, str) else None
        if check is None:
            raise PolicyError(f"hard rule {rule_id!r}: no structure named {structure!r}")
        if writes_only:
            raise PolicyError(f"hard rule {rule_id!r}: a structure judges no proven read")
        return HardRule(str(rule_id), None, str(why), structure=check)
    if not isinstance(pattern, str) or not pattern.strip():
        raise PolicyError(f"hard rule {rule_id!r} needs a pattern")
    try:
        compiled = re.compile(pattern)
    except re.error as exc:
        raise PolicyError(f"hard rule {rule_id!r} does not compile: {exc}") from exc
    return HardRule(str(rule_id), compiled, str(why), writes_only)


def _hard_rules(data: dict[str, object]) -> tuple[HardRule, ...]:
    value = data.get("hard")
    if not isinstance(value, list) or not value:
        raise PolicyError("policy section 'hard' must be a non-empty list")
    rules = [_hard_rule(entry) for entry in value]
    if len({rule.id for rule in rules}) != len(rules):
        raise PolicyError("two hard rules share an id")
    return tuple(rules)


def load_policy(path: Path = POLICY_PATH) -> Policy:
    """Read and compile the baseline.

    Args:
        path: The policy file; the kit's own by default.

    Returns:
        The compiled policy.

    Raises:
        PolicyError: When the file is unreadable, malformed or incomplete — the
            kit never runs with a partial net.
    """
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise PolicyError(f"unreadable policy file: {exc}") from exc
    if not isinstance(data, dict):
        raise PolicyError("the policy file must hold an object")
    return Policy(
        deny_tools=_rules(data, "deny_tools"),
        hard=_hard_rules(data),
        sql_reader_roles=_roles(data),
    )
