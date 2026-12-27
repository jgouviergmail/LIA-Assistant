"""No module lists a mailbox without saying whether it tells where a message stands (ADR-379).

The assistant offered to answer mail the person had already answered because every
surface listed mail on its own — the chat tool, the heartbeat, the briefing, the
relationship views, the Tools — and none of them asked the mailbox what happened next.
Found one surface at a time, the next one forgets again. So the family is enumerated,
the way ``direct_client_callers`` enumerates the modules that reach a provider: the
list this guard walks is the CALL graph, complete by construction — a module cannot
list a mailbox without calling its listing.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from src.domains.connectors.mail_listers import (
    MAIL_LISTERS,
    Authorship,
    CommandMail,
    MailLister,
    OwnMail,
    Standing,
)

pytestmark = pytest.mark.unit

_SRC = Path(__file__).resolve().parents[4] / "src"

#: The client layer implements the listing; everything else calls it.
_CLIENT_LAYER = "domains/connectors/clients/"
#: How a mailbox is listed: the search every client shares (``EmailClientProtocol``),
#: Gmail's own search under labels, and the listing of ids alone (``mail_refs``) — a
#: lister reading ids then their messages is a lister all the same.
_CLIENT_LISTINGS = frozenset({"search_emails", "search_in_labels", "list_message_refs"})
#: The door that reads on past what LIA exchanged with the person (``readable_mail``): a
#: search, which lists for its caller, or the messages somebody else named, which lists none.
_READABLE_MAIL = "domains/connectors/readable_mail.py"
_PAST_LIA = frozenset({"search_readable_mail", "latest_readable_mail"})
_LISTINGS = _CLIENT_LISTINGS | {"search_readable_mail", "search_shown_mail"}
#: The door (``domains/connectors/mail_reply_states``), by what each standing asks of
#: it: a conversation read, the mailbox's own mark alone, or nothing.
_DOOR = frozenset({"attach_reply_states", "reply_states_of"})
_MARK = frozenset({"answered_mark"})
_THROUGH = {
    Standing.SITUATED: _DOOR,
    Standing.MARKED: _MARK,
    Standing.NOT_SITUATED: frozenset[str](),
}


def _calls_in(tree: ast.AST) -> list[tuple[str, ast.Call]]:
    """Every call of a module, under the name it CALLS: a function, or a method's attribute."""
    return [
        (node.func.id if isinstance(node.func, ast.Name) else getattr(node.func, "attr", ""), node)
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
    ]


def _called(tree: ast.AST) -> set[str]:
    """Every name a module CALLS."""
    return {name for name, _call in _calls_in(tree)}


def _tree_of(relative: str) -> ast.AST:
    return ast.parse((_SRC / relative).read_text(encoding="utf-8"))


def _calls_of(relative: str) -> set[str]:
    return _called(_tree_of(relative))


def _listers() -> set[str]:
    """Every module that calls a mailbox's listing, the client layer and the door apart."""
    found: set[str] = set()
    for path in _SRC.rglob("*.py"):
        relative = path.relative_to(_SRC).as_posix()
        if relative.startswith(_CLIENT_LAYER) or relative == _READABLE_MAIL:
            continue
        source = path.read_text(encoding="utf-8", errors="ignore")
        if any(listing in source for listing in _LISTINGS) and _LISTINGS & _calls_of(relative):
            found.add(relative)
    return found


class TestEveryListerIsDeclared:
    def test_no_lister_is_undeclared(self) -> None:
        undeclared = sorted(_listers() - set(MAIL_LISTERS))
        assert not undeclared, (
            f"modules listing a mailbox with nothing said of reply states: {undeclared} — "
            "declare each in MAIL_LISTERS: SITUATED (it goes through "
            "mail_reply_states) or NOT_SITUATED with the reason a reply state says nothing there"
        )

    def test_no_declaration_outlives_its_module(self) -> None:
        stale = sorted(set(MAIL_LISTERS) - _listers())
        assert not stale, f"declared but no longer lists a mailbox: {stale}"

    def test_the_guard_walks_something(self) -> None:
        """A guard that runs for no case guards nothing."""
        assert "domains/agents/tools/emails_tools.py" in _listers()


def _mismatch(standing: Standing, called: set[str]) -> str | None:
    """Why what a module calls of the door is not what its standing declares, if so."""
    asked = _THROUGH[standing]
    if asked and not asked & called:
        return f"declared {standing.name} but never calls {sorted(asked)}"
    beyond = sorted(((_DOOR | _MARK) - asked) & called)
    return f"declared {standing.name} but calls {beyond}" if beyond else None


class TestADeclarationIsWhatTheModuleDoes:
    def test_every_standing_says_what_it_asks_of_the_door(self) -> None:
        assert set(_THROUGH) == set(Standing)

    def test_a_lister_goes_through_the_part_of_the_door_it_declares_and_no_other(self) -> None:
        wrong = {
            module: reason
            for module, lister in MAIL_LISTERS.items()
            if (reason := _mismatch(lister.standing, _calls_of(module))) is not None
        }
        assert not wrong, f"a declaration that is not what its module does: {wrong}"

    @pytest.mark.parametrize(
        ("standing", "called"),
        [
            (Standing.SITUATED, {"search_emails"}),  # lists, and asks the door nothing
            (Standing.MARKED, {"search_emails", "reply_states_of"}),  # reads conversations
            (Standing.MARKED, {"search_emails", "answered_mark", "attach_reply_states"}),
            (Standing.NOT_SITUATED, {"search_emails", "answered_mark"}),
            (Standing.NOT_SITUATED, {"search_emails", "attach_reply_states"}),
        ],
    )
    def test_a_false_declaration_is_refused(self, standing: Standing, called: set[str]) -> None:
        """A guard that runs for no failing case guards nothing."""
        assert _mismatch(standing, called) is not None

    def test_every_declaration_gives_a_reason_one_can_check(self) -> None:
        """A one-word reason is a box ticked, not a decision made."""
        thin = sorted(
            module for module, lister in MAIL_LISTERS.items() if len(lister.reason.split()) < 5
        )
        assert not thin, f"reasons too thin to be checked: {thin}"


def test_the_reason_the_discussion_source_reads_no_conversation_still_holds() -> None:
    """A written reason is checked while it stands.

    A proactive discussion's evidence is versioned and re-read at its version, so a
    conversation would be read strictly on every page: one listing, one read per hit and
    one conversation read per hit on a mailbox that reads one thread per call. The day
    a read's allowance holds that, the source must be situated, not told the mark alone.
    """
    from src.core.config import settings

    strict_page_calls = 1 + 2 * settings.discussion_research_item_limit
    assert strict_page_calls > settings.discussion_read_call_limit, (
        "a discussion read now affords a strict conversation read: situate "
        "domains/connectors/discussion_sources.py (its version must then carry the state)"
    )


#: Who lists the drafts folder without the door (``readable_mail.search_mailbox_drafts``), and
#: why no draft is lost there: a page the mailbox checked after its search comes back thin.
_DRAFT_PAGES = {
    "domains/workbench/mail_drafts.py": "the person turns the pages of their own drafts, with "
    "no search: nothing is checked on a page, and each goes on below the last draft of the one "
    "before",
    "domains/workbench/mail_compose_router.py": "the route of that page: it asks the service "
    "above, never a mailbox",
}


def test_the_drafts_a_reader_asks_for_come_through_the_door() -> None:
    """« My last 3 drafts to Paul from before October » answered one on Outlook, and a
    deletion trashed one: each tool listed a page of its own."""
    listing = {
        path.relative_to(_SRC).as_posix()
        for path in _SRC.rglob("*.py")
        if "list_drafts" in (source := path.read_text(encoding="utf-8", errors="ignore"))
        and "list_drafts" in _called(ast.parse(source))
    }
    beside = {name for name in listing if not name.startswith(_CLIENT_LAYER)}
    assert beside == {_READABLE_MAIL, *_DRAFT_PAGES}


#: The listings a page token continues on every provider. Gmail's own search under labels is
#: not one: its token names the message where the page before it stopped.
_CONTINUED = frozenset({"search_emails", "list_message_refs", "list_drafts"})
#: Who continues one without the door, its reasons in ``own_pages`` apart, and why nothing is
#: hidden there.
_CONTINUED_ALONE = {
    **_DRAFT_PAGES,
    "domains/lia_mailbox/mailbox.py": "LIA's own mailbox is a Gmail one, whose token names a "
    "message and never a place",
}


def _continues_by_itself(tree: ast.AST) -> bool:
    """Whether a module hands a client the token of an earlier page itself."""
    return any(
        name in _CONTINUED and any(word.arg in {"page_token", None} for word in call.keywords)
        for name, call in _calls_in(tree)
    )


def test_a_later_reading_goes_on_through_the_door() -> None:
    """« Archive these, then the next ones »: a token may count places, so what left the list
    hid as many messages from the next page. The door alone knows it (2026-12-25)."""
    alone = {
        path.relative_to(_SRC).as_posix()
        for path in _SRC.rglob("*.py")
        if "page_token" in (source := path.read_text(encoding="utf-8", errors="ignore"))
        and any(listing in source for listing in _CONTINUED)
        and _continues_by_itself(ast.parse(source))
    }
    beside = {name for name in alone if not name.startswith(_CLIENT_LAYER)} - {_READABLE_MAIL}
    said = {module for module, lister in MAIL_LISTERS.items() if lister.own_pages}

    assert beside == {*said, *_CONTINUED_ALONE}, (
        "ask connectors/readable_mail for the page that follows (search_shown_mail for a view "
        "of the person's own), or say in own_pages why this module pages the mailbox itself"
    )


@pytest.mark.parametrize(
    ("source", "alone"),
    [
        ("client.search_emails(q, page_token=token)", True),
        ("client.list_drafts(max_results=5, page_token=token)", True),
        ("client.search_emails(q, **asked)", True),
        ("client.search_emails(q, max_results=5)", False),
        ("search_shown_mail(client, q, count=5, page_token=token)", False),
        ("gmail.search_in_labels(ids, q, page_token=token)", False),
    ],
)
def test_a_token_handed_to_a_client_is_seen(source: str, alone: bool) -> None:
    """A guard that runs for no failing case guards nothing."""
    assert _continues_by_itself(ast.parse(source)) is alone


class TestTheDetectorsReadCallsNotWords:
    """A docstring saying a module lists or situates is not a module that does."""

    def test_a_listing_call_is_seen(self) -> None:
        tree = ast.parse("async def f(client):\n    return await client.search_emails('in:inbox')")
        assert _LISTINGS & _called(tree)

    def test_a_mention_is_not_a_call(self) -> None:
        tree = ast.parse('"""This module uses search_emails and attach_reply_states."""\nX = 1')
        assert not (_LISTINGS | _DOOR) & _called(tree)

    def test_a_door_call_is_seen_whichever_way_it_is_imported(self) -> None:
        direct = ast.parse(
            "async def f(c, m):\n    await attach_reply_states(c, m, user_timezone=None)"
        )
        qualified = ast.parse(
            "async def f(c, m):\n    return await door.reply_states_of(c, m, user_timezone=None)"
        )
        assert _DOOR & _called(direct) and _DOOR & _called(qualified)


#: How a module leaves unread what LIA exchanged with the person by e-mail (spec 2026-12-23,
#: § 10): the one rule of ``shared/lia_own_mail``, which sets the SMS command e-mails aside
#: too, or the door that applies it page after page.
_OWN_MAIL_FILTERS = frozenset({"without_lia_traffic", "is_lia_traffic"})
#: What a reader hands the door to leave out the SMS command e-mails and nothing else.
_COMMANDS_ALONE = "COMMANDS_ALONE"
#: How a module leaves LIA's SMS command e-mails unread (spec 2026-11-18, § 5.5): their own
#: predicate, or either of the two above.
_COMMAND_FILTERS = (
    frozenset({"without_sms_commands", "is_sms_command_message"}) | _OWN_MAIL_FILTERS | _PAST_LIA
)
#: Readers BY ID whose message reaches a model: none lists, each must still leave a command
#: e-mail unread — the chat's mail tool by ids, the Tools' assists, the push delta's wake
#: (``wake_context.fetch_mail_metadata`` reads the delta's headers for the verdict and the
#: mail watches).
_MODEL_READERS_BY_ID = (
    "domains/agents/tools/emails_tools.py",
    "domains/tool_assists/mail.py",
    "domains/heartbeat/wake_context.py",
)


class TestLiaNeverReadsItsOwnCommandMail:
    """The code a command e-mail carries never reaches a model, a style or a wake (§ 5.5)."""

    def test_every_lister_says_what_it_does_with_them(self) -> None:
        assert {lister.command_mail for lister in MAIL_LISTERS.values()} <= set(CommandMail)

    def test_a_lister_that_drops_them_calls_the_predicate_and_one_that_shows_them_does_not(
        self,
    ) -> None:
        wrong = {
            module: lister.command_mail.value
            for module, lister in MAIL_LISTERS.items()
            if bool(_COMMAND_FILTERS & _calls_of(module))
            != (lister.command_mail is CommandMail.DROPPED)
        }
        assert not wrong, f"a command-mail declaration that is not what the module does: {wrong}"

    def test_only_the_person_s_own_mail_client_shows_them(self) -> None:
        shown = {
            m for m, lister in MAIL_LISTERS.items() if lister.command_mail is CommandMail.SHOWN
        }
        # Beside it, the sweep of LIA's OWN mailbox: another mailbox than the person's, where
        # no command e-mail arrives, and whose listing reads ids alone (spec 2026-12-23).
        assert shown == {"domains/workbench/mail_reading.py", "domains/lia_mailbox/mailbox.py"}
        assert all(len(MAIL_LISTERS[module].command_mail_reason.split()) >= 5 for module in shown)

    @pytest.mark.parametrize("module", _MODEL_READERS_BY_ID)
    def test_a_reader_by_id_for_a_model_leaves_them_unread(self, module: str) -> None:
        assert _COMMAND_FILTERS & _calls_of(module), f"{module} reads command e-mails"


#: The surfaces that show the person's mailbox as it is, LIA's own e-mails with the others:
#: the Tools' two views, which no model reads, and the sweep of LIA's OWN mailbox, which is
#: another mailbox altogether.
_OWN_MAIL_SHOWN = {
    "domains/workbench/mail_reading.py",
    "domains/workbench/contacts_history.py",
    "domains/lia_mailbox/mailbox.py",
}
#: Readers BY ID that hand a message to a model nobody asked about that very message: the
#: chat's mail tool by ids (the turn's model picked the id) and the push delta's wake. The
#: Tools' assists read the one message the person opened and asked about: theirs to read.
_OWN_MAIL_READERS_BY_ID = (
    "domains/agents/tools/emails_tools.py",
    "domains/heartbeat/wake_context.py",
)


def _leaves_own_mail_out(tree: ast.AST) -> bool:
    """Whether a module leaves out what LIA exchanged with the person by e-mail."""
    called = _called(tree)
    named = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
    return bool(_OWN_MAIL_FILTERS & called) or (
        bool(_PAST_LIA & called) and _COMMANDS_ALONE not in named
    )


def _own_mail_mismatch(own_mail: OwnMail, tree: ast.AST) -> bool:
    """Whether what a module does contradicts what it declares of LIA's own e-mails."""
    return _leaves_own_mail_out(tree) != (own_mail is OwnMail.DROPPED)


class TestLiaNeverReadsBackWhatItExchangedByMail:
    """LIA's e-mails land in the mailbox it reads for the person (spec 2026-12-23, § 10)."""

    def test_a_lister_that_drops_them_goes_through_the_door_and_one_that_shows_them_does_not(
        self,
    ) -> None:
        wrong = {
            module: lister.own_mail.value
            for module, lister in MAIL_LISTERS.items()
            if _own_mail_mismatch(lister.own_mail, _tree_of(module))
        }
        assert not wrong, f"an own-mail declaration that is not what the module does: {wrong}"

    def test_only_the_person_s_own_views_show_them(self) -> None:
        shown = {m for m, lister in MAIL_LISTERS.items() if lister.own_mail is OwnMail.SHOWN}

        assert shown == _OWN_MAIL_SHOWN
        assert all(len(MAIL_LISTERS[module].own_mail_reason.split()) >= 5 for module in shown)

    @pytest.mark.parametrize("module", _OWN_MAIL_READERS_BY_ID)
    def test_a_reader_by_id_nobody_pointed_at_leaves_them_unread(self, module: str) -> None:
        assert _leaves_own_mail_out(_tree_of(module)), f"{module} reads LIA's own e-mails back"

    @pytest.mark.parametrize(
        ("own_mail", "source"),
        [
            (OwnMail.DROPPED, "client.search_emails(q)"),  # lists, and sets nothing aside
            (OwnMail.DROPPED, "without_sms_commands(client.search_emails(q))"),  # commands alone
            (OwnMail.DROPPED, "search_readable_mail(client, q, lia_addresses=COMMANDS_ALONE)"),
            (OwnMail.SHOWN, "without_lia_traffic(client.search_emails(q), lia)"),
            (OwnMail.SHOWN, "is_lia_traffic(hit, lia)"),
            (OwnMail.SHOWN, "search_readable_mail(client, q, lia_addresses=lia)"),
        ],
    )
    def test_a_false_declaration_is_refused(self, own_mail: OwnMail, source: str) -> None:
        """A guard that runs for no failing case guards nothing."""
        assert _own_mail_mismatch(own_mail, ast.parse(source))

    def test_the_door_sets_the_sms_commands_aside_too(self) -> None:
        """Why a lister that went to the door no longer calls the commands' own predicate."""
        from src.domains.shared.lia_own_mail import without_lia_traffic
        from src.domains.shared.sms_command_mail import mint_code

        command = {"from": "a@example.com", "to": "a@example.com", "subject": mint_code()}

        assert without_lia_traffic([command], frozenset()) == ([], 1)


def _paging_mismatch(lister: MailLister, called: set[str]) -> str | None:
    """Why the way a module pages the mailbox is not the one it may, if so."""
    sets_aside = lister.command_mail is CommandMail.DROPPED or lister.own_mail is OwnMail.DROPPED
    by_hand = sorted(_CLIENT_LISTINGS & called) if sets_aside else []
    if by_hand and not lister.own_pages:
        return f"sets mail aside after a page it asked the client for ({by_hand})"
    if lister.own_pages and not by_hand:
        return "says it pages the mailbox itself, and does not"
    return None


class TestWhatIsSetAsideTakesNobodysPlace:
    """« My last 3 e-mails » answered one (2026-12-25): a page filtered once it is listed holds
    fewer messages than its reader asked, and nothing says that others follow."""

    def test_a_lister_that_sets_mail_aside_goes_through_the_door_that_reads_past_it(self) -> None:
        wrong = {
            module: why
            for module, lister in MAIL_LISTERS.items()
            if (why := _paging_mismatch(lister, _calls_of(module))) is not None
        }
        assert not wrong, (
            f"{wrong} — ask connectors/readable_mail.search_readable_mail for the number the "
            "reader wants, or say in own_pages why this module pages the mailbox itself"
        )

    def test_a_module_that_pages_the_mailbox_itself_gives_a_reason_one_can_check(self) -> None:
        reasons = {m: lister.own_pages for m, lister in MAIL_LISTERS.items() if lister.own_pages}

        assert set(reasons) == {
            "domains/connectors/discussion_sources.py",
            "domains/mail_analysis/inbox.py",
        }
        assert all(len(reason.split()) >= 5 for reason in reasons.values())

    @pytest.mark.parametrize(
        ("own_mail", "own_pages", "called"),
        [
            (OwnMail.DROPPED, "", {"search_emails", "without_lia_traffic"}),
            (OwnMail.DROPPED, "", {"search_readable_mail", "list_message_refs"}),
            (OwnMail.SHOWN, "", {"search_emails", "without_sms_commands"}),  # the commands
            (OwnMail.DROPPED, "its own reason, in a few words", {"search_readable_mail"}),
        ],
    )
    def test_a_page_filtered_by_hand_or_a_stale_reason_is_refused(
        self, own_mail: OwnMail, own_pages: str, called: set[str]
    ) -> None:
        """A guard that runs for no failing case guards nothing."""
        lister = MailLister(Standing.SITUATED, "-", own_mail=own_mail, own_pages=own_pages)

        assert _paging_mismatch(lister, called) is not None

    def test_the_reason_the_discussion_source_pages_the_mailbox_itself_still_holds(self) -> None:
        """A second page would list and read again past the calls one read may make."""
        from src.core.config import settings

        items = settings.discussion_research_item_limit
        two_pages = 2 * (1 + items)
        assert two_pages > settings.discussion_read_call_limit, (
            "a discussion read now affords a second page: read it through "
            "connectors/readable_mail (domains/connectors/discussion_sources.py)"
        )


class TestAQueryIsTrustedOnlyWhereNoMessageIsRead:
    """« Its query leaves them out » is believed of a lister of ids alone, and of no other."""

    def test_a_lister_that_leaves_them_out_by_its_query_reads_ids_alone(self) -> None:
        declared = {
            module: lister
            for module, lister in MAIL_LISTERS.items()
            if CommandMail.BY_QUERY is lister.command_mail or OwnMail.BY_QUERY is lister.own_mail
        }

        assert set(declared) == {"infrastructure/scheduler/heartbeat_wake_sweep.py"}
        for module, lister in declared.items():
            assert _LISTINGS & _calls_of(module) == {
                "list_message_refs"
            }, f"{module} reads messages"
            assert len(lister.command_mail_reason.split()) >= 5
            assert len(lister.own_mail_reason.split()) >= 5


#: The one door that tells which message the person wrote (ADR-412).
_AUTHORSHIP_DOOR = frozenset({"attach_mail_authorship"})
#: Readers BY ID whose message reaches a model: the chat's mail tool by ids and the Tools'
#: assists. (The push delta's wake reads headers for rules and watches: no model reads it.)
_MODEL_AUTHORSHIP_READERS_BY_ID = (
    "domains/agents/tools/emails_tools.py",
    "domains/tool_assists/mail.py",
)


def _authorship_mismatch(authorship: Authorship, called: set[str]) -> bool:
    """Whether a module's calls contradict its authorship declaration."""
    return bool(_AUTHORSHIP_DOOR & called) != (authorship is Authorship.ANNOTATED)


class TestEveryListerTellsWhoWroteEachMessage:
    """A mailbox holds both sides: a model is told which one is the person's (ADR-412)."""

    def test_an_annotated_lister_goes_through_the_door_and_no_other_does(self) -> None:
        wrong = {
            module: lister.authorship.value
            for module, lister in MAIL_LISTERS.items()
            if _authorship_mismatch(lister.authorship, _calls_of(module))
        }
        assert not wrong, f"an authorship declaration that is not what the module does: {wrong}"

    def test_a_lister_that_does_not_annotate_says_why(self) -> None:
        thin = sorted(
            module
            for module, lister in MAIL_LISTERS.items()
            if lister.authorship is not Authorship.ANNOTATED
            and len(lister.authorship_reason.split()) < 5
        )
        assert not thin, f"authorship reasons too thin to be checked: {thin}"

    @pytest.mark.parametrize("module", _MODEL_AUTHORSHIP_READERS_BY_ID)
    def test_a_reader_by_id_for_a_model_tells_it_too(self, module: str) -> None:
        assert _AUTHORSHIP_DOOR & _calls_of(module), f"{module} hands a model mail unannotated"

    @pytest.mark.parametrize(
        ("authorship", "called"),
        [
            (Authorship.ANNOTATED, {"search_emails"}),
            (Authorship.SENT_ONLY, {"search_emails", "attach_mail_authorship"}),
            (Authorship.SHOWN, {"search_emails", "attach_mail_authorship"}),
        ],
    )
    def test_a_false_declaration_is_refused(self, authorship: Authorship, called: set[str]) -> None:
        """A guard that runs for no failing case guards nothing."""
        assert _authorship_mismatch(authorship, called)
