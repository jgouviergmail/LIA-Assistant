"""LIA signs in with a kept login, on a real Chromium (ADR-419, A2).

The server types the login into the kept site's sign-in form and sends it as the act the
person confirmed. What the site received is read back from the corpus's echo, never assumed;
where nothing may be typed, the corpus says nothing was posted.
"""

from __future__ import annotations

from dataclasses import replace
from urllib.parse import urlsplit

import pytest

from src.infrastructure.browser.pool import BrowserPool
from src.infrastructure.browser.session import BrowserSession
from src.infrastructure.browser.sign_in import (
    Credentials,
    SignInOutcome,
    SignInRefusal,
    SignInRefused,
)
from tests.fixtures.browser_scope import browser_scope
from tests.helpers.browser_harness import PUBLIC_HOST, CorpusServer

pytestmark = pytest.mark.integration

LOGIN = Credentials(username="p@example.org", password=" s3cret pass ")
#: The password as a form posts it (urlencoded: spaces become « + »).
POSTED_PASSWORD = "password=+s3cret+pass+"


def _the_public_site(url: str) -> bool:
    return urlsplit(url).hostname == PUBLIC_HOST


async def _on(pool: BrowserPool, corpus: CorpusServer, path: str) -> BrowserSession:
    session = await pool.acquire_session(browser_scope(), "fr", "Europe/Paris")
    await session.navigate(corpus.public_url(path))
    return session


def _posted(corpus: CorpusServer) -> list[str]:
    return [hit for hit in corpus.public_hits + corpus.widget_hits if hit.startswith("POST")]


async def test_a_one_step_form_is_sent_with_the_login_exactly_as_kept(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session = await _on(real_pool, corpus, "/login")

    outcome = await session.sign_in_with(LOGIN, _the_public_site)

    page = await session.read_text()
    assert outcome is SignInOutcome.SUBMITTED
    assert "user=p%40example.org" in page.content
    assert POSTED_PASSWORD in page.content


async def test_a_two_step_form_takes_the_identifier_then_the_password(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session = await _on(real_pool, corpus, "/login-identifier")

    outcome = await session.sign_in_with(LOGIN, _the_public_site)

    page = await session.read_text()
    assert outcome is SignInOutcome.SUBMITTED
    assert "POST /login-password" in corpus.public_hits
    assert POSTED_PASSWORD in page.content


async def test_a_sign_up_form_is_never_typed_into(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    """A new password names a sign-up, and an e-mail field declaring no username names no step."""
    session = await _on(real_pool, corpus, "/signup")

    with pytest.raises(SignInRefused) as refused:
        await session.sign_in_with(LOGIN, _the_public_site)

    assert refused.value.reason is SignInRefusal.NO_FORM
    assert _posted(corpus) == []


async def test_a_sign_up_in_steps_is_never_taken_for_an_identifier_step(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    """A username asked first, beside a new password the form keeps hidden: still a sign-up."""
    session = await _on(real_pool, corpus, "/signup-steps")

    with pytest.raises(SignInRefused) as refused:
        await session.sign_in_with(LOGIN, _the_public_site)

    assert refused.value.reason is SignInRefusal.NO_FORM
    assert _posted(corpus) == []


async def test_a_form_sending_to_another_site_is_never_typed_into(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session = await _on(real_pool, corpus, "/login-elsewhere")

    with pytest.raises(SignInRefused) as refused:
        await session.sign_in_with(LOGIN, _the_public_site)

    assert refused.value.reason is SignInRefusal.ELSEWHERE
    assert _posted(corpus) == []


async def test_a_page_that_is_not_the_kept_site_is_never_typed_into(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session = await _on(real_pool, corpus, "/login")

    with pytest.raises(SignInRefused) as refused:
        await session.sign_in_with(LOGIN, lambda _url: False)

    assert refused.value.reason is SignInRefusal.ELSEWHERE
    assert _posted(corpus) == []


@pytest.mark.parametrize(
    ("path", "refusal"),
    [
        ("/login", None),
        ("/login-identifier", None),
        ("/login-action-field", None),
        ("/booking-grid", SignInRefusal.NO_FORM),
        ("/signup", SignInRefusal.NO_FORM),
        ("/login-elsewhere", SignInRefusal.ELSEWHERE),
    ],
    ids=[
        "one-step-form",
        "identifier-step",
        "control-named-action",
        "link-to-sign-in-only",
        "sign-up",
        "form-elsewhere",
    ],
)
async def test_a_page_is_read_before_any_card_with_the_act_s_own_reading(
    real_pool: BrowserPool, corpus: CorpusServer, path: str, refusal: SignInRefusal | None
) -> None:
    """The person is asked only where the act could type. Measured on dev (2026-12-11): a
    booking grid offering only a link to sign in. The reading types nothing and sends nothing."""
    session = await _on(real_pool, corpus, path)

    assert await session.sign_in_refusal(_the_public_site) is refusal
    assert _posted(corpus) == []


async def test_a_form_whose_control_is_named_action_is_sent_to_its_own_site(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    """Measured on dev (2026-12-11): a hidden control named « action » stood in the DOM in place
    of the form's own property, and the sign-in was refused as « sent elsewhere »."""
    session = await _on(real_pool, corpus, "/login-action-field")

    outcome = await session.sign_in_with(LOGIN, _the_public_site)

    page = await session.read_text()
    assert outcome is SignInOutcome.SUBMITTED
    assert _posted(corpus) == ["POST /echo?login"]
    assert "p@example.org" in page.content and "s3cret pass" in page.content


async def test_a_page_that_is_not_the_kept_site_is_said_elsewhere_before_any_card(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session = await _on(real_pool, corpus, "/login")

    assert await session.sign_in_refusal(lambda _url: False) is SignInRefusal.ELSEWHERE
    assert _posted(corpus) == []


async def test_a_site_answering_with_its_form_again_leaves_the_sign_in_uncertain(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session = await _on(real_pool, corpus, "/login-again")

    outcome = await session.sign_in_with(LOGIN, _the_public_site)

    assert outcome is SignInOutcome.UNCERTAIN
    assert _posted(corpus) == ["POST /login-again"]


async def _code() -> str:
    return "123456"


async def test_the_code_a_kept_key_gives_is_typed_where_the_site_declares_one(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    """A3: after the password, the field the page declares as a one-time code takes the code."""
    session = await _on(real_pool, corpus, "/login-code")

    outcome = await session.sign_in_with(replace(LOGIN, code=_code), _the_public_site)

    page = await session.read_text()
    assert outcome is SignInOutcome.SUBMITTED
    assert _posted(corpus) == ["POST /login-code-step", "POST /echo?code"]
    assert "otp=123456" in page.content


async def test_with_no_key_kept_a_code_step_leaves_the_sign_in_uncertain(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session = await _on(real_pool, corpus, "/login-code")

    outcome = await session.sign_in_with(LOGIN, _the_public_site)

    assert outcome is SignInOutcome.UNCERTAIN
    assert _posted(corpus) == ["POST /login-code-step"]


async def test_a_code_field_sending_elsewhere_is_never_typed_into(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session = await _on(real_pool, corpus, "/login-code-elsewhere")

    outcome = await session.sign_in_with(replace(LOGIN, code=_code), _the_public_site)

    assert outcome is SignInOutcome.UNCERTAIN
    assert _posted(corpus) == ["POST /login-code-elsewhere-step"]
