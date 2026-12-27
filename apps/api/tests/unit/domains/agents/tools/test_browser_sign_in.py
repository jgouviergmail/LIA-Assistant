"""LIA signs in with a kept login: asked by the task, handed up as a card, typed by the server.

ADR-419 (A2). The tool asks only for a page whose site the person kept a login for, never
while another question waits, never in a run nobody watches; the task hands it up as ONE
draft that carries no password; the executor types nothing unless the page is still the site
and the login is still the one the card showed, and always lets the page go.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Iterator
from contextlib import asynccontextmanager, contextmanager
from dataclasses import replace
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from src.core.config import settings
from src.core.field_names import FIELD_STANDING_APPROVAL, FIELD_STANDING_APPROVALS
from src.core.i18n import resolve_language
from src.core.i18n_drafts import get_browser_sign_in_failed_message
from src.domains.agents.authority.acts import Act
from src.domains.agents.authority.standing import StandingApproval
from src.domains.agents.drafts.models import DraftType
from src.domains.agents.orchestration.step_results import drafts_of, pending_draft_infos
from src.domains.agents.prompts.prompt_loader import load_prompt
from src.domains.agents.tools import browser_sign_in, browser_tool_support, browser_tools
from src.domains.vault import sign_in as vault_sign_in
from src.domains.vault.authenticator import code_at
from src.domains.vault.crypto import VaultSealError
from src.infrastructure.browser.sign_in import (
    SignInAsked,
    SignInOutcome,
    SignInRefusal,
    SignInRefused,
)

pytestmark = pytest.mark.unit

OWNER = uuid4()
LOGIN_ID = str(uuid4())
ASKED = SignInAsked(site="shop.example", login_id=LOGIN_ID, identifier="p@example.org")
URL = "https://www.shop.example/login"


def _session(**overrides: Any) -> MagicMock:
    session = MagicMock(action_lock=asyncio.Lock(), task_lock=asyncio.Lock(), lost=False)
    session.scope = SimpleNamespace(owner_id=OWNER)
    session.page = SimpleNamespace(url=URL)
    session.commitments = []
    session.handed_over = None
    session.sign_in_asked = None
    session.grant_account = AsyncMock()
    session.sign_in_refusal = AsyncMock(return_value=None)
    for name, value in overrides.items():
        setattr(session, name, value)
    return session


@contextmanager
def _tool_runs_on(
    session: MagicMock,
    *,
    asked: Any = ASKED,
    nobody: bool = False,
    grant: Any = None,
    handover: bool = True,
) -> Iterator[AsyncMock]:
    config = SimpleNamespace(user_id=str(OWNER), session_id="thread-1")
    standing = AsyncMock(return_value=grant)
    with (
        patch.object(browser_tool_support, "validate_runtime_config", return_value=config),
        patch.object(
            browser_tool_support, "get_browser_session", AsyncMock(return_value=(None, session))
        ),
        patch.object(browser_sign_in, "_asked_for", AsyncMock(return_value=asked)),
        patch.object(browser_sign_in, "turn_has_nobody_to_ask", return_value=nobody),
        patch.object(browser_sign_in, "standing_approval", standing),
        # Whether a person can take the page in this run (``browser_handover_policy``).
        patch.object(
            browser_sign_in, "handover_refusal", return_value=None if handover else "nobody"
        ),
    ):
        yield standing


async def _call() -> Any:
    assert browser_sign_in.browser_sign_in_tool.coroutine is not None
    return await browser_sign_in.browser_sign_in_tool.coroutine()


class TestTheToolAsks:
    async def test_a_page_whose_site_has_a_kept_login_asks_for_the_sign_in(self) -> None:
        session = _session()
        with _tool_runs_on(session):
            result = await _call()

        assert result.success is True
        assert session.sign_in_asked == ASKED
        assert "shop.example" in result.message and "act on the page no more" in result.message

    async def test_asked_twice_it_asks_once(self) -> None:
        session = _session(sign_in_asked=ASKED)
        with _tool_runs_on(session):
            result = await _call()

        assert result.success is True and "Already asked" in result.message
        assert session.sign_in_asked == ASKED

    @pytest.mark.parametrize(
        "waiting", [{"commitments": [("e1", object())]}, {"handed_over": "takeover-1"}]
    )
    async def test_it_never_asks_while_another_question_waits(
        self, waiting: dict[str, Any]
    ) -> None:
        session = _session(**waiting)
        with _tool_runs_on(session):
            result = await _call()

        assert result.success is False and result.error_code == "CONFLICT"
        assert session.sign_in_asked is None

    async def test_with_no_login_kept_it_points_to_the_takeover(self) -> None:
        session = _session()
        with _tool_runs_on(session, asked=browser_sign_in._NO_LOGIN):
            result = await _call()

        assert result.success is False and result.error_code == "NOT_FOUND"
        assert "browser_request_takeover_tool" in result.message
        assert session.sign_in_asked is None

    @pytest.mark.parametrize(
        "asked", [browser_sign_in._NO_LOGIN, browser_sign_in._UNREADABLE], ids=["none", "sealed"]
    )
    async def test_where_nobody_can_take_the_page_it_never_points_to_the_takeover(
        self, asked: Any
    ) -> None:
        """Production, 2026-12-26: the takeover is not bound where no card reaches anyone, and
        the answer naming it sent the agent to a tool its run did not have (ADR-284)."""
        session = _session()
        with _tool_runs_on(session, asked=asked, handover=False):
            result = await _call()

        assert result.success is False and result.error_code == "NOT_FOUND"
        assert "browser_request_takeover_tool" not in result.message
        assert "hand the page" not in result.message.lower()
        assert "report that this step needs them" in result.message

    @pytest.mark.parametrize("refusal", [SignInRefusal.NO_FORM, SignInRefusal.ELSEWHERE])
    async def test_a_page_refusal_names_the_takeover_only_where_it_is_bound(
        self, refusal: SignInRefusal
    ) -> None:
        for handover in (True, False):
            session = _session(sign_in_refusal=AsyncMock(return_value=refusal))
            with _tool_runs_on(session, handover=handover):
                result = await _call()
            assert ("browser_request_takeover_tool" in result.message) is handover
            assert session.sign_in_asked is None

    async def test_in_the_chat_the_card_asks_and_no_grant_is_read_here(self) -> None:
        """The dispatch node reads the grants at the card's first showing (ADR-418)."""
        session = _session()
        with _tool_runs_on(session) as standing:
            await _call()

        assert session.sign_in_asked == ASKED and session.sign_in_asked.standing is None
        standing.assert_not_awaited()

    async def test_a_page_with_no_sign_in_form_asks_nothing_and_says_where_to_sign_in(
        self,
    ) -> None:
        """Measured on dev (2026-12-11): a booking grid offering only a link to sign in. A card
        raised there would have the person confirm a sign-in the act then refuses."""
        session = _session(sign_in_refusal=AsyncMock(return_value=SignInRefusal.NO_FORM))
        with _tool_runs_on(session):
            result = await _call()

        assert result.success is False and result.error_code == "NOT_FOUND"
        assert "Open the site's own sign-in" in result.message
        assert session.sign_in_asked is None

    async def test_a_form_that_is_not_the_kept_site_s_asks_nothing_and_points_to_the_takeover(
        self,
    ) -> None:
        session = _session(sign_in_refusal=AsyncMock(return_value=SignInRefusal.ELSEWHERE))
        with _tool_runs_on(session):
            result = await _call()

        assert result.success is False and result.error_code == "NOT_FOUND"
        assert "browser_request_takeover_tool" in result.message
        assert session.sign_in_asked is None

    async def test_the_page_is_read_against_the_site_the_login_was_kept_for(self) -> None:
        """The same judge as the act's (``vault/sign_in.page_is_site``), never « any page »."""
        reading = AsyncMock(return_value=None)
        session = _session(sign_in_refusal=reading)
        with _tool_runs_on(session):
            await _call()

        (belongs,) = reading.await_args.args
        assert belongs(URL) and belongs("https://shop.example/account")
        assert not belongs("https://other.example/login")


class TestTheAgentGoesToTheSignIn:
    """Measured on dev (2026-12-11): a booking needing the person's account; the agent saw the
    site's link to sign in, never followed it, and reported it had no account to use, while the
    person kept a login for that very site. The tool only answered where a sign-in form was."""

    def test_the_prompt_sends_the_agent_to_the_site_s_own_sign_in(self) -> None:
        prompt = load_prompt("browser_agent_prompt", version="v1")
        assert "open the site's own sign-in" in prompt
        assert "knows whether the person kept a login" in prompt

    def test_the_tool_s_description_says_it_where_the_agent_reads_it(self) -> None:
        description = browser_sign_in.browser_sign_in_tool.description
        assert "open it first" in description
        assert "knows whether a login is kept" in description


class TestARunNobodyWatches:
    """ADR-419 A2-c: in a routine, only the person's standing grant stands in for them."""

    async def test_with_no_grant_for_the_site_it_types_nothing_and_asks_nothing(self) -> None:
        session = _session()
        with _tool_runs_on(session, nobody=True):
            result = await _call()

        assert result.success is False and result.error_code == "CAPABILITY_DISABLED"
        assert "standing authorization" in result.message
        assert session.sign_in_asked is None

    async def test_a_grant_read_on_the_drafts_own_content_lets_it_ask(self) -> None:
        session = _session()
        with _tool_runs_on(session, nobody=True, grant=StandingApproval(Act.SIGN_IN)) as standing:
            result = await _call()

        assert result.success is True and "standing authorization" in result.message
        assert session.sign_in_asked == replace(ASKED, standing=Act.SIGN_IN.value)
        standing.assert_awaited_once_with(
            OWNER,
            DraftType.BROWSER_SIGN_IN.value,
            {
                "site": "shop.example",
                "identifier": "p@example.org",
                "login_id": LOGIN_ID,
                "authenticator": False,
            },
        )

    def test_a_granted_sign_in_reaches_the_dispatch_stamped(self) -> None:
        """The stamp the dispatch node confirms without a card (``answer_by_standing``)."""
        granted = replace(ASKED, standing=Act.SIGN_IN.value)

        [entry] = drafts_of(_answered_with(granted), "browser_task_tool", None)

        assert entry["draft_type"] == DraftType.BROWSER_SIGN_IN.value
        assert entry[FIELD_STANDING_APPROVAL] == Act.SIGN_IN.value
        [info] = pending_draft_infos([entry])
        assert info.standing_approval == Act.SIGN_IN.value

    def test_a_sign_in_the_person_answers_reaches_the_dispatch_unstamped(self) -> None:
        output = _answered_with(ASKED)
        [entry] = drafts_of(output, "browser_task_tool", None)

        assert FIELD_STANDING_APPROVALS not in output.tool_metadata, "the output claims no grant"
        assert FIELD_STANDING_APPROVAL not in entry
        assert pending_draft_infos([entry])[0].standing_approval is None


def _answered_with(asked: SignInAsked) -> Any:
    """The task's output when it ends having asked this sign-in."""
    return browser_tools._answered(
        "Sign in and read the orders",
        "The sign-in page.",
        (URL, "Sign in"),
        {},
        [],
        sign_in=asked,
        report="Reached the sign-in page.",
        closing="",
    )


class TestTheTaskHandsItUp:
    async def test_an_answered_task_hands_the_sign_in_up_and_keeps_the_page(self) -> None:
        session = _session(sign_in_asked=ASKED)

        held, request, sign_in = await browser_tools._asked(session, True, "run-1")

        assert (held, request, sign_in) == ([], None, ASKED)
        assert session.sign_in_asked is None
        session.await_person.assert_called_once()
        assert session.await_person.call_args.kwargs == {"asked_by": "run-1"}
        assert session.await_person.call_args.args[0] > 0

    async def test_a_task_with_no_answer_drops_it_and_keeps_no_page(self) -> None:
        session = _session(sign_in_asked=ASKED)

        _held, _request, sign_in = await browser_tools._asked(session, False, "run-1")

        assert sign_in is None and session.sign_in_asked is None
        session.await_person.assert_called_once_with(0, asked_by="run-1")

    def test_its_draft_shows_the_site_and_the_identifier_and_holds_no_password(self) -> None:
        drafts, _items = browser_sign_in.drafts_for_sign_in(ASKED, "fr")

        [draft] = drafts
        assert draft["draft_type"] == DraftType.BROWSER_SIGN_IN.value
        assert draft["draft_content"] == {
            "site": "shop.example",
            "identifier": "p@example.org",
            "login_id": LOGIN_ID,
            "authenticator": False,
        }

    def test_a_login_keeping_its_key_announces_the_code_on_its_card(self) -> None:
        """A3: the card says LIA types the code too; only then is one typed."""
        drafts, _items = browser_sign_in.drafts_for_sign_in(
            replace(ASKED, authenticator=True), "fr"
        )

        assert drafts[0]["draft_content"]["authenticator"] is True


@asynccontextmanager
async def _no_db() -> Any:
    yield None


@contextmanager
def _executor_with(
    session: MagicMock,
    *,
    row: Any,
    opened: Any = None,
    keep: AsyncMock | None = None,
    vault_on: bool = True,
) -> Iterator[AsyncMock]:
    context = SimpleNamespace(user_id=str(OWNER), runtime_id="rt-1", timezone="Europe/Paris")
    pool = MagicMock(acquire_session=AsyncMock(return_value=session))
    repository = MagicMock(login_of=AsyncMock(return_value=row))
    keeper = keep or AsyncMock(return_value=True)
    with (
        patch.object(browser_sign_in, "runtime_context_if_running", return_value=context),
        patch("src.infrastructure.browser.pool.get_browser_pool", AsyncMock(return_value=pool)),
        patch.object(browser_sign_in, "get_db_context", _no_db),
        # The vault's own door runs: only the row it reads is the test's.
        patch.object(vault_sign_in, "VaultLoginRepository", return_value=repository),
        patch.object(settings, "vault_enabled", vault_on),
        patch.object(browser_sign_in, "opened", opened or MagicMock(return_value=_KEPT)),
        patch.object(browser_sign_in.site_sessions, "keep", keeper),
    ):
        yield keeper


_KEPT = SimpleNamespace(
    username="p@example.org",
    password=SimpleNamespace(get_secret_value=lambda: "s3cret"),
    authenticator=None,
)
#: RFC 6238's test key, as a site would show it (A3).
KEY = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"  # gitleaks:allow — the RFC 6238 test seed
_KEPT_WITH_KEY = SimpleNamespace(
    username="p@example.org",
    password=SimpleNamespace(get_secret_value=lambda: "s3cret"),
    authenticator=SimpleNamespace(get_secret_value=lambda: KEY),
)
_ROW = SimpleNamespace(site="shop.example")
_CONTENT = {
    "site": "shop.example",
    "identifier": "p@example.org",
    "login_id": LOGIN_ID,
    "authenticator": False,
}


async def _execute(content: dict[str, Any] | None = None) -> dict[str, Any]:
    return await browser_sign_in.execute_browser_sign_in_draft(content or _CONTENT, OWNER, None)


class TestTheExecutorSignsIn:
    async def test_it_signs_in_keeps_the_sign_in_and_puts_the_site_under_the_account(self) -> None:
        session = _session(sign_in_with=AsyncMock(return_value=SignInOutcome.SUBMITTED))
        with _executor_with(session, row=_ROW) as keep:
            result = await _execute()

        assert result == {"success": True, "site": "shop.example", "outcome": "submitted"}
        credentials, belongs = session.sign_in_with.await_args.args
        assert (credentials.username, credentials.password) == ("p@example.org", "s3cret")
        assert belongs("https://shop.example/x") and not belongs("https://evil.example/x")
        session.grant_account.assert_awaited_once_with(URL)
        keep.assert_awaited_once()
        session.await_person.assert_called_with(0)

    async def test_a_sign_in_not_kept_for_later_still_stands(self) -> None:
        session = _session(sign_in_with=AsyncMock(return_value=SignInOutcome.UNCERTAIN))
        failing = AsyncMock(side_effect=RuntimeError("store down"))
        with _executor_with(session, row=_ROW, keep=failing):
            result = await _execute()

        assert result == {"success": True, "site": "shop.example", "outcome": "uncertain"}

    @pytest.mark.parametrize(
        ("page_url", "row", "vault_on", "reason"),
        [
            ("https://evil.example/login", _ROW, True, "stale"),  # the page left the site
            (URL, None, True, "stale"),  # the login was deleted
            (URL, SimpleNamespace(site="other.example"), True, "stale"),  # replaced elsewhere
            (URL, _ROW, False, "disabled"),  # the operator switched the vault off meanwhile
        ],
        ids=["page-left", "login-deleted", "login-replaced", "vault-off"],
    )
    async def test_nothing_is_typed_when_the_card_no_longer_holds(
        self, page_url: str, row: Any, vault_on: bool, reason: str
    ) -> None:
        session = _session(page=SimpleNamespace(url=page_url), sign_in_with=AsyncMock())
        with _executor_with(session, row=row, vault_on=vault_on):
            result = await _execute()

        assert result == {
            "success": False,
            "error": get_browser_sign_in_failed_message(reason, resolve_language()),
        }
        session.sign_in_with.assert_not_awaited()
        session.grant_account.assert_not_awaited()
        session.await_person.assert_called_with(0)

    async def test_an_unreadable_login_types_nothing(self) -> None:
        session = _session(sign_in_with=AsyncMock())
        with _executor_with(session, row=_ROW, opened=MagicMock(side_effect=VaultSealError())):
            result = await _execute()

        assert result["success"] is False
        session.sign_in_with.assert_not_awaited()

    async def test_a_refused_sign_in_says_why_and_puts_nothing_under_the_account(self) -> None:
        refused = SignInRefused(SignInRefusal.NO_FORM)
        session = _session(sign_in_with=AsyncMock(side_effect=refused))
        with _executor_with(session, row=_ROW) as keep:
            result = await _execute()

        assert result["success"] is False and result["error"]
        session.grant_account.assert_not_awaited()
        keep.assert_not_awaited()

    async def test_a_run_gone_types_nothing(self) -> None:
        with patch.object(browser_sign_in, "runtime_context_if_running", return_value=None):
            result = await _execute()

        assert result["success"] is False and result["error"]

    async def test_a_declined_card_lets_the_page_go(self) -> None:
        with patch.object(browser_sign_in, "page_waits_no_more") as released:
            await browser_sign_in.release_browser_sign_in_draft(_CONTENT)

        released.assert_called_once_with()


class TestTheCodeIsTypedOnlyWhereTheCardSaidSo:
    """A3: a code is computed at the act, when the card announced it and the key still opens."""

    @pytest.mark.parametrize(
        ("announced", "kept", "typed"),
        [
            (True, _KEPT_WITH_KEY, True),
            (False, _KEPT_WITH_KEY, False),  # a key added after the card was drawn
            (True, _KEPT, False),  # a key forgotten after the card was drawn
        ],
        ids=["announced-and-kept", "kept-not-announced", "announced-not-kept"],
    )
    async def test_the_code(self, announced: bool, kept: Any, typed: bool) -> None:
        session = _session(sign_in_with=AsyncMock(return_value=SignInOutcome.SUBMITTED))
        with _executor_with(session, row=_ROW, opened=MagicMock(return_value=kept)):
            result = await _execute({**_CONTENT, "authenticator": announced})

        assert result["success"] is True
        credentials, _belongs = session.sign_in_with.await_args.args
        assert (credentials.code is not None) is typed
        if typed:
            assert await credentials.code() == code_at(KEY, time.time())
