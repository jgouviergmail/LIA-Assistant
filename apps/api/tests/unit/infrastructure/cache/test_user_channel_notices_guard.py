"""What travels on the person's channel is named by its vocabulary, on both sides.

The channel carries two kinds of events. A NOTICE is shown: the page validates its type
against a closed list of its own, and a type it does not know is refused whole.
``ChannelNotice`` is the server's side of that list (``test_web_closed_lists_guard.py``
holds the page's to it); a publisher that types a member by hand keeps a second spelling
of it, free to drift from the one the page is held to.

A SIGNAL is routed by the page itself before any notice is read (the thread's sync, the
news, the banner, the companion's weather, the inbox analysis, a received SMS), each by
a constant of its own module. ``ChannelSignal`` declares them all: every spelling the
server keeps beside it is held equal to it, and the page routes every member under its
exact value. A signal spelled differently on one side reaches the notice reader and is
refused there: said, but no longer routed.
"""

from __future__ import annotations

import ast
import importlib
import json
import typing
from collections.abc import Mapping

import pytest
from pydantic import BaseModel

from src.infrastructure.cache.user_channel import ChannelNotice, ChannelSignal
from tests._repo_paths import find_apps_api_root
from tests.unit._web_source import comments_blanked, const_strings, web_modules

pytestmark = pytest.mark.unit

#: Where the server spells a signal apart from the vocabulary. A signal published
#: as its member (``ChannelSignal.SMS_RECEIVED``) needs no entry.
SIGNAL_SPELLINGS: Mapping[ChannelSignal, str] = {
    ChannelSignal.CONVERSATION_UPDATED: "src.domains.conversations.sync_signal:CONVERSATION_UPDATED",
    ChannelSignal.CONVERSATION_RESET: "src.domains.conversations.sync_signal:CONVERSATION_RESET",
    ChannelSignal.CONVERSATION_METADATA: (
        "src.domains.conversations.sync_signal:CONVERSATION_METADATA"
    ),
    ChannelSignal.NEWS_CHANGED: "src.domains.news.events:NewsChanged.type",
    ChannelSignal.NOTICES_CHANGED: "src.domains.notifications.notice_signal:NOTICES_CHANGED",
    ChannelSignal.COMPANION_WEATHER: (
        "src.domains.connectors.companion_weather:COMPANION_WEATHER_SIGNAL"
    ),
    ChannelSignal.MAIL_ANALYSIS: "src.infrastructure.scheduler.mail_analysis_runs:MAIL_ANALYSIS_SIGNAL",
}

#: The page's constant that routes each signal, by its module under ``apps/web/src``.
WEB_SIGNAL_ROUTES: Mapping[ChannelSignal, str] = {
    ChannelSignal.CONVERSATION_UPDATED: "hooks/useNotifications.ts:CONVERSATION_SIGNALS",
    ChannelSignal.CONVERSATION_RESET: "hooks/useNotifications.ts:CONVERSATION_SIGNALS",
    ChannelSignal.CONVERSATION_METADATA: "hooks/useNotifications.ts:CONVERSATION_SIGNALS",
    ChannelSignal.NEWS_CHANGED: "lib/news/notification.ts:NEWS_CHANGED",
    ChannelSignal.NOTICES_CHANGED: "stores/noticeStore.ts:NOTICES_CHANGED",
    ChannelSignal.COMPANION_WEATHER: "stores/companionEnvironmentStore.ts:COMPANION_WEATHER_SIGNAL",
    ChannelSignal.MAIL_ANALYSIS: "stores/mailAnalysisStore.ts:MAIL_ANALYSIS_SIGNAL",
    ChannelSignal.SMS_RECEIVED: "lib/sms/notification.ts:SMS_RECEIVED",
    ChannelSignal.LIVE_SESSION_ENDED: "lib/live/ended-elsewhere.ts:LIVE_SESSION_ENDED",
}


def _typed_in_place(node: ast.expr) -> bool:
    return isinstance(node, ast.Constant) and node.value in {m.value for m in ChannelNotice}


def _names_type(node: ast.expr | None) -> bool:
    return isinstance(node, ast.Constant) and node.value == "type"


def notices_typed_by_hand(source: str) -> list[int]:
    """The lines where a payload names a notice's type as a string typed in place.

    Three spellings write the same entry: a dict literal, a ``dict(type=...)`` call
    and an assignment to the ``"type"`` key.

    Args:
        source: A module's text.

    Returns:
        The line of each ``type`` entry whose value is a ``ChannelNotice`` value typed
        as a string, in source order.
    """
    lines: list[int] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Dict):
            lines += [
                value.lineno
                for key, value in zip(node.keys, node.values, strict=True)
                if _names_type(key) and _typed_in_place(value)
            ]
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "dict"
        ):
            lines += [
                keyword.value.lineno
                for keyword in node.keywords
                if keyword.arg == "type" and _typed_in_place(keyword.value)
            ]
        elif isinstance(node, ast.Assign) and _typed_in_place(node.value):
            lines += [
                node.lineno
                for target in node.targets
                if isinstance(target, ast.Subscript) and _names_type(target.slice)
            ]
    return sorted(lines)


def test_no_module_types_a_notice_by_hand() -> None:
    root = find_apps_api_root() / "src"
    problems = [
        f"{path.relative_to(root).as_posix()}:{line}"
        for path in sorted(root.rglob("*.py"))
        for line in notices_typed_by_hand(path.read_text(encoding="utf-8"))
    ]

    assert not problems, "name the notice by its ChannelNotice member: " + ", ".join(problems)


def test_the_guard_sees_a_notice_typed_by_hand_and_nothing_else() -> None:
    source = (
        'first = {"type": "reminder", "content": words}\n'
        'second = {"type": ChannelNotice.REMINDER}\n'
        'third = {"type": "message"}\n'
        'fourth = json.dumps({"kind": "reminder", "type": "admin_broadcast"})\n'
        'fifth = dict(type="scheduled_action", kind="reminder")\n'
        'event["type"] = "oauth_health_critical"\n'
        'event["kind"] = "reminder"\n'
        'task_type = "reminder"\n'
        'billed = record(task_type="reminder", resource_type="scheduled_action")\n'
    )

    assert notices_typed_by_hand(source) == [1, 4, 5, 6]


def test_a_member_travels_as_the_plain_value_the_page_reads() -> None:
    assert json.dumps({"type": ChannelNotice.REMINDER}) == '{"type": "reminder"}'
    assert isinstance(ChannelNotice.OAUTH_HEALTH_CRITICAL, str)
    assert f"{ChannelNotice.SCHEDULED_ACTION}" == "scheduled_action"
    assert json.dumps({"type": ChannelSignal.SMS_RECEIVED}) == '{"type": "sms_received"}'


def server_spelling(source: str) -> str:
    """The string one declared server spelling of a signal holds.

    Args:
        source: ``module:NAME`` (a string constant) or ``module:Model.field`` (a field
            typed as one literal).

    Returns:
        The string.
    """
    module_name, _, path = source.partition(":")
    owner_name, _, field = path.partition(".")
    owner = getattr(importlib.import_module(module_name), owner_name)
    if not field:
        assert isinstance(owner, str), f"{source} is no string"
        return owner
    assert isinstance(owner, type) and issubclass(owner, BaseModel), f"{source}: no model"
    held = typing.get_args(owner.model_fields[field].annotation)
    assert len(held) == 1 and isinstance(held[0], str), f"{source} holds no single literal"
    return held[0]


def published_members(root_sources: Mapping[str, str]) -> set[ChannelSignal]:
    """The members some server module publishes as themselves (``ChannelSignal.X``).

    Args:
        root_sources: Each server module's text, by its path under ``src``.

    Returns:
        The members referenced outside the module that declares them.
    """
    names = {member.name: member for member in ChannelSignal}
    found: set[ChannelSignal] = set()
    for path, source in root_sources.items():
        if path == "infrastructure/cache/user_channel.py":
            continue
        for node in ast.walk(ast.parse(source)):
            if (
                isinstance(node, ast.Attribute)
                and isinstance(node.value, ast.Name)
                and node.value.id == "ChannelSignal"
                and node.attr in names
            ):
                found.add(names[node.attr])
    return found


def signal_drifts(
    spellings: Mapping[ChannelSignal, str],
    routes: Mapping[ChannelSignal, str],
    server: typing.Callable[[str], str],
    page: typing.Callable[[str], tuple[str, ...] | None],
    published: set[ChannelSignal],
) -> list[str]:
    """Everything that separates the server's signals from the page's routes.

    Args:
        spellings: Where the server spells a signal apart from the vocabulary.
        routes: The page constant that routes each signal.
        server: Reads one server spelling.
        page: Reads the strings one page constant holds, None when it does not exist.
        published: The members some module publishes as themselves.

    Returns:
        One sentence per drifted spelling, unpublished member, unrouted member, page
        constant routing another value, and page value no member names.
    """
    problems: list[str] = []
    for member, source in spellings.items():
        held = server(source)
        if held != member.value:
            problems.append(f"{source} spells {member.name} {held!r}, not {member.value!r}")
    for member in ChannelSignal:
        if member not in spellings and member not in published:
            problems.append(f"{member.name}: no server module publishes it")
        route = routes.get(member)
        if route is None:
            problems.append(f"{member.name}: the page routes it nowhere")
            continue
        held_by_page = page(route)
        if held_by_page is None:
            problems.append(f"{route}: the page declares no such constant")
        elif member.value not in held_by_page:
            problems.append(f"{route} routes {list(held_by_page)}, not {member.value!r}")
    vocabulary = {member.value for member in ChannelSignal}
    for route in sorted(set(routes.values())):
        problems.extend(
            f"{route}: {value!r} is no signal of the vocabulary"
            for value in page(route) or ()
            if value not in vocabulary
        )
    return problems


def _page_reader(modules: Mapping[str, str]) -> typing.Callable[[str], tuple[str, ...] | None]:
    def read(route: str) -> tuple[str, ...] | None:
        module, _, name = route.partition(":")
        text = modules.get(module)
        return None if text is None else const_strings(comments_blanked(text), name)

    return read


def test_every_signal_is_spelled_alike_and_routed_by_the_page() -> None:
    root = find_apps_api_root() / "src"
    sources = {
        path.relative_to(root).as_posix(): path.read_text(encoding="utf-8")
        for path in sorted(root.rglob("*.py"))
    }

    problems = signal_drifts(
        SIGNAL_SPELLINGS,
        WEB_SIGNAL_ROUTES,
        server_spelling,
        _page_reader(web_modules()),
        published_members(sources),
    )

    assert not problems, "\n".join(problems)


def test_a_notice_is_never_a_signal() -> None:
    notices = {member.value for member in ChannelNotice}
    signals = {member.value for member in ChannelSignal}

    assert not notices & signals
    assert not any(value.startswith("proactive_") for value in notices | signals)


class TestEveryDriftIsNamed:
    PAGE = {
        "a.ts": "export const NEWS = 'news_changed';\n"
        "const SYNC = new Set<Kind>(['conversation_updated', 'conversation_reset']);\n",
    }

    def test_a_server_spelling_that_moved(self) -> None:
        problems = signal_drifts(
            {ChannelSignal.NEWS_CHANGED: "m:NEWS"},
            {},
            lambda source: "news_updated",
            _page_reader(self.PAGE),
            set(ChannelSignal),
        )

        assert problems[0] == "m:NEWS spells NEWS_CHANGED 'news_updated', not 'news_changed'"

    def test_a_member_nobody_publishes_or_routes(self) -> None:
        problems = signal_drifts({}, {}, server_spelling, _page_reader(self.PAGE), set())

        assert "SMS_RECEIVED: no server module publishes it" in problems
        assert "SMS_RECEIVED: the page routes it nowhere" in problems

    def test_a_page_constant_that_moved_or_holds_a_stranger(self) -> None:
        routes = {
            ChannelSignal.NEWS_CHANGED: "a.ts:NEWS",
            ChannelSignal.CONVERSATION_METADATA: "a.ts:SYNC",
            ChannelSignal.SMS_RECEIVED: "a.ts:GONE",
        }
        page = {"a.ts": self.PAGE["a.ts"].replace("'conversation_reset'", "'conversation_lost'")}

        problems = signal_drifts(
            {}, routes, server_spelling, _page_reader(page), set(ChannelSignal)
        )

        assert "a.ts:SYNC routes ['conversation_updated', 'conversation_lost'], not " in "\n".join(
            problems
        )
        assert "a.ts:GONE: the page declares no such constant" in problems
        assert "a.ts:SYNC: 'conversation_lost' is no signal of the vocabulary" in problems
        assert not any(problem.startswith("a.ts:NEWS") for problem in problems)

    def test_the_page_reader_reads_a_string_a_list_and_a_set(self) -> None:
        text = comments_blanked(
            "export const ONE = 'one' as const; // a comment with 'quotes'\n"
            "const MANY: readonly string[] = ['a', \"b\"];\n"
            "const SET: ReadonlySet<string> = new Set<Kind>([\n  'x', // the first\n  'y',\n]);\n"
        )

        assert const_strings(text, "ONE") == ("one",)
        assert const_strings(text, "MANY") == ("a", "b")
        assert const_strings(text, "SET") == ("x", "y")
        assert const_strings(text, "MISSING") is None
