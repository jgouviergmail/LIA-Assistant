"""LIA's own mailbox writes to its owner alone: the structure that makes it so.

The owner's rule (2026-12-23): LIA sends e-mails from its mailbox to the account's address
and to NO other. A rule a caller could forget is no rule, so three facts are held here,
read from the code itself:

1. the send door takes no recipient — nobody can hand it one;
2. the mailbox's client has ONE way out, and the door is its only caller in ``src``;
3. every sender the Gmail client offers a person's own mailbox is refused on LIA's — a
   sender added to the Gmail client tomorrow fails this guard until it is refused too.

Each check is proved on a faulty source first: a guard that catches nothing guards nothing.
"""

from __future__ import annotations

import ast
import inspect
from dataclasses import fields
from pathlib import Path

import pytest

from src.domains.connectors.clients import google_lia_mailbox_client
from src.domains.connectors.clients.google_lia_mailbox_client import (
    GoogleLiaMailboxClient,
    OwnerMail,
)
from src.domains.lia_mailbox.sending import send_to_owner

pytestmark = pytest.mark.unit

SRC = Path(__file__).resolve().parents[2] / "src"
THE_DOOR = "domains/lia_mailbox/sending.py"
THE_WAY_OUT = "send_owner_mail"
#: A parameter by which a caller could say who is written to.
RECIPIENT_WORDS = frozenset({"to", "cc", "bcc", "recipient", "recipients", "address", "email"})


def callers_of(method: str, sources: dict[str, str]) -> set[str]:
    """The files that call ``<anything>.<method>(…)``."""
    found: set[str] = set()
    for name, source in sources.items():
        for node in ast.walk(ast.parse(source)):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == method
            ):
                found.add(name)
    return found


def _texts(node: ast.AST) -> list[str]:
    return [
        part.value
        for part in ast.walk(node)
        if isinstance(part, ast.Constant) and isinstance(part.value, str)
    ]


def senders_in(source: str) -> set[str]:
    """The methods of a module that put a message on the wire.

    One that hands a built message to ``_send_message``, or posts to an endpoint ending
    in ``/send`` (a draft sent as it is stored).
    """
    found: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.AsyncFunctionDef) or node.name == "_send_message":
            continue
        hands_over = any(
            isinstance(call, ast.Call)
            and isinstance(call.func, ast.Attribute)
            and call.func.attr == "_send_message"
            for call in ast.walk(node)
        )
        posts = any(text.endswith("/send") for text in _texts(node))
        if hands_over or posts:
            found.add(node.name)
    return found


def only_refuses(function: ast.AsyncFunctionDef) -> bool:
    """Whether a method's body is its docstring and one call to the refusal."""
    body = [
        statement
        for statement in function.body
        if not (
            isinstance(statement, ast.Expr)
            and isinstance(statement.value, ast.Constant)
            and isinstance(statement.value.value, str)
        )
    ]
    return (
        len(body) == 1
        and isinstance(body[0], ast.Expr)
        and isinstance(body[0].value, ast.Call)
        and isinstance(body[0].value.func, ast.Name)
        and body[0].value.func.id == "_refused"
    )


def _sources() -> dict[str, str]:
    return {
        path.relative_to(SRC).as_posix(): path.read_text(encoding="utf-8")
        for path in SRC.rglob("*.py")
    }


def _inherited_senders() -> set[str]:
    """Every sender LIA's client inherits from the Gmail client and its mixins."""
    found: set[str] = set()
    for base in GoogleLiaMailboxClient.__mro__[1:]:
        if base is object:
            continue
        module = inspect.getmodule(base)
        if module is None or not getattr(module, "__file__", None):
            continue
        found |= senders_in(Path(str(module.__file__)).read_text(encoding="utf-8"))
    return found


# --- the checks catch what they are for --------------------------------------------------


def test_a_second_caller_of_the_way_out_is_seen() -> None:
    sources = {
        THE_DOOR: "async def f(c, m):\n    return await c.send_owner_mail(m)\n",
        "domains/elsewhere/tool.py": "async def g(c, m):\n    await c.send_owner_mail(m)\n",
        "domains/elsewhere/reader.py": "async def h(c):\n    return await c.get_profile()\n",
    }

    assert callers_of(THE_WAY_OUT, sources) == {THE_DOOR, "domains/elsewhere/tool.py"}


def test_a_new_sender_of_the_gmail_client_is_seen() -> None:
    source = (
        "class Mixin:\n"
        "    async def send_template(self, to, template):\n"
        "        return await self._send_message(build(to, template), with_files=False)\n"
        "    async def send_scheduled(self, draft_id):\n"
        '        return await self._make_request("POST", f"{_DRAFTS}/{draft_id}/send")\n'
        "    async def list_drafts(self):\n"
        '        return await self._make_request("GET", "/users/me/drafts")\n'
        "    async def _send_message(self, message, *, with_files):\n"
        '        return await self._make_request("POST", _SEND_ENDPOINT)\n'
    )

    assert senders_in(source) == {"send_template", "send_scheduled"}


def test_an_override_that_sends_after_all_is_seen() -> None:
    refusing, sending = (
        node
        for node in ast.walk(
            ast.parse(
                "class C:\n"
                "    async def a(self, to):\n"
                '        """Refused."""\n'
                '        _refused("a")\n'
                "    async def b(self, to):\n"
                '        """Refused."""\n'
                "        if to == OWNER:\n"
                "            return await super().b(to)\n"
                '        _refused("b")\n'
            )
        )
        if isinstance(node, ast.AsyncFunctionDef)
    )

    assert only_refuses(refusing) and not only_refuses(sending)


# --- the code as it is ---------------------------------------------------------------------


def test_the_send_door_takes_no_recipient() -> None:
    parameters = set(inspect.signature(send_to_owner).parameters)

    assert not parameters & RECIPIENT_WORDS, (
        "send_to_owner reads the account's verified address itself: a parameter naming a "
        f"recipient lets a caller write to someone else ({sorted(parameters & RECIPIENT_WORDS)})."
    )
    assert "user_id" in parameters


def test_an_owner_mail_names_one_recipient_and_no_copy() -> None:
    assert {field.name for field in fields(OwnerMail)} & RECIPIENT_WORDS == {"to"}


def test_the_send_door_is_the_only_caller_of_the_mailbox_s_way_out() -> None:
    callers = callers_of(THE_WAY_OUT, _sources())

    assert callers == {THE_DOOR}, (
        f"{THE_WAY_OUT} puts a message on the wire to the address it is given: only "
        f"{THE_DOOR}, which reads the account's verified address, may call it — found "
        f"{sorted(callers)}."
    )


def test_every_sender_of_a_person_s_own_mailbox_is_refused_on_lia_s() -> None:
    inherited = _inherited_senders()
    tree = ast.parse(Path(str(google_lia_mailbox_client.__file__)).read_text(encoding="utf-8"))
    overrides = {
        node.name: node
        for cls in ast.walk(tree)
        if isinstance(cls, ast.ClassDef) and cls.name == "GoogleLiaMailboxClient"
        for node in cls.body
        if isinstance(node, ast.AsyncFunctionDef)
    }

    # The census found the senders known today: an empty one would prove nothing.
    assert {"send_email", "reply_email", "forward_email", "send_draft"} <= inherited
    missing = inherited - set(overrides)
    assert not missing, (
        f"{sorted(missing)} can send from a Gmail mailbox to whoever its caller names, and "
        "LIA's own mailbox inherits it: refuse it in GoogleLiaMailboxClient."
    )
    still_sending = sorted(name for name in inherited if not only_refuses(overrides[name]))
    assert not still_sending, f"{still_sending} must do nothing but refuse on LIA's mailbox."
