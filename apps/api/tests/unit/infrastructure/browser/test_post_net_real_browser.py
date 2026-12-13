"""Nothing is sent in the person's name without a decision: the post net on a real Chromium.

A form a script posts behind a link escapes the reading made before the act; the net judges
it as it leaves (ADR-059 (g), (k)). With nothing of the person in it, it leaves. Under their
account it is held: the page stays where it stood, the act becomes the same card and,
confirmed, is sent once — only with the exact body the card was built from. What another
frame posts is never charged to the act.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest

from src.core.browser_scope import BrowserScope
from src.domains.agents.tools.browser_commitments import (
    drafts_for,
    execute_browser_commitment_draft,
)
from src.domains.agents.tools.browser_tool_support import held
from src.infrastructure.browser.commitments import CommitmentHeld
from src.infrastructure.browser.errors import BrowserRefusal, BrowserRefusalReason
from src.infrastructure.browser.pool import BrowserPool
from src.infrastructure.browser.session import BrowserSession
from tests.helpers.browser_harness import CorpusServer, ref_for
from tests.helpers.runtime_context import installed_runtime_context, make_runtime_context

pytestmark = pytest.mark.integration


async def _signed_in(
    pool: BrowserPool, corpus: CorpusServer, path: str
) -> tuple[BrowserScope, BrowserSession, str]:
    """A page of a site the context acts on under the person's account."""
    scope = BrowserScope(uuid4(), uuid4())
    session = await pool.acquire_session(scope)
    await session.grant_account(corpus.public_url("/"))
    view = await session.navigate(corpus.public_url(path))
    return scope, session, view.content


async def _act(session: BrowserSession, ref: str) -> None:
    """A click as the page tools run it: the act read first, then performed."""
    assert await session.commitment(ref, enter=False) is None
    await session.click(ref)


async def _ordered(
    pool: BrowserPool, corpus: CorpusServer
) -> tuple[BrowserScope, BrowserSession, CommitmentHeld]:
    """The order form filled, then its link clicked: the net holds what the script posts."""
    scope, session, view = await _signed_in(pool, corpus, "/posting")
    await session.fill(ref_for(view, "Article", "textbox"), "Livre")
    with pytest.raises(CommitmentHeld) as hold:
        await _act(session, ref_for(view, "Commander par lien", "link"))  # no submit control
    return scope, session, hold.value


async def _confirm(pool: BrowserPool, scope: BrowserScope, hold: CommitmentHeld) -> dict[str, Any]:
    """The held act drafted as the task drafts it, then executed as the confirmation does."""
    (draft,), _items = drafts_for([(hold.ref, hold.commitment)], "fr")
    context = make_runtime_context(
        user_id=scope.owner_id, thread_id=str(scope.runtime_id), runtime_id=scope.runtime_id
    )
    with (
        installed_runtime_context(context),
        patch("src.infrastructure.browser.pool.get_browser_pool", AsyncMock(return_value=pool)),
    ):
        return await execute_browser_commitment_draft(draft["draft_content"], scope.owner_id, None)


async def test_a_form_a_script_posts_with_nothing_of_the_person_leaves(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session = await real_pool.acquire_session(BrowserScope(uuid4(), uuid4()))
    view = await session.navigate(corpus.public_url("/posting"))
    await session.fill(ref_for(view.content, "Article", "textbox"), "Livre")

    await _act(session, ref_for(view.content, "Commander par lien", "link"))

    assert corpus.public_hits.count("POST /echo") == 1
    page = session.page
    assert page is not None
    assert "body=article=Livre&jeton=t-123" in await page.inner_text("body")


async def test_under_account_a_form_a_script_posts_is_held_and_the_page_stays(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    _scope, session, hold = await _ordered(real_pool, corpus)

    assert "POST /echo" not in corpus.public_hits
    assert (hold.commitment.kind, hold.commitment.reasons) == ("document", ("account",))
    assert hold.commitment.method == "post"
    assert hold.commitment.action == corpus.public_url("/echo")
    assert hold.commitment.label == "Commander par lien"
    assert hold.commitment.fields == (("Article", "Livre"),)
    assert hold.commitment.body_digest is not None
    page = session.page
    assert page is not None
    assert page.url == corpus.public_url("/posting")  # ERR_ABORTED drew no error page
    assert await page.get_by_label("Article", exact=True).input_value() == "Livre"


async def test_once_an_act_is_held_the_page_is_acted_on_no_more(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    _scope, session, hold = await _ordered(real_pool, corpus)
    held(session, hold.ref, hold.commitment)  # as the page tool answers it

    with pytest.raises(BrowserRefusal) as refused:
        await session.navigate(corpus.public_url("/forms"))

    assert refused.value.reason is BrowserRefusalReason.COMMITMENT_PENDING
    assert (await session.snapshot()).url == corpus.public_url("/posting")  # reading stays


async def test_a_held_post_is_sent_once_when_confirmed(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    scope, session, hold = await _ordered(real_pool, corpus)

    result = await _confirm(real_pool, scope, hold)

    assert result["success"] is True
    assert corpus.public_hits.count("POST /echo") == 1
    page = session.page
    assert page is not None
    assert "body=article=Livre&jeton=t-123" in await page.inner_text("body")


async def test_a_held_post_whose_value_changed_sends_nothing(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    scope, session, hold = await _ordered(real_pool, corpus)
    page = session.page
    assert page is not None
    await page.get_by_label("Article", exact=True).fill("Disque")

    result = await _confirm(real_pool, scope, hold)

    assert result["success"] is False
    assert "POST /echo" not in corpus.public_hits
    assert page.url == corpus.public_url("/posting")  # the other body was held, not sent


async def test_a_multipart_form_is_replayed_whatever_its_new_boundary(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    scope, session, view = await _signed_in(real_pool, corpus, "/posting")
    await session.fill(ref_for(view, "Objet", "textbox"), "Bonjour")
    with pytest.raises(CommitmentHeld) as hold:
        await _act(session, ref_for(view, "Envoyer la lettre par lien", "link"))

    result = await _confirm(real_pool, scope, hold.value)

    assert result["success"] is True
    assert corpus.public_hits.count("POST /echo?multipart") == 1


async def test_a_form_the_browser_will_not_send_commits_nothing(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    _scope, session, view = await _signed_in(real_pool, corpus, "/posting")
    register = ref_for(view, "Inscrire", "button")

    assert await session.commitment(register, enter=False) is None  # a required field is empty
    await session.click(register)  # the browser refuses to send it
    assert "POST /echo?required" not in corpus.public_hits

    await session.fill(ref_for(view, "Pseudo", "textbox"), "Ada")
    assert await session.commitment(register, enter=False) is not None  # now it would leave


async def test_under_account_what_a_plain_button_sends_is_held_then_sent_once_confirmed(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    scope, session, view = await _signed_in(real_pool, corpus, "/posting")

    with pytest.raises(CommitmentHeld) as hold:
        await _act(session, ref_for(view, "Payer", "button"))

    assert (hold.value.commitment.kind, hold.value.commitment.label) == ("send", "Payer")
    assert "POST /echo?pay" not in corpus.public_hits

    result = await _confirm(real_pool, scope, hold.value)

    assert result["success"] is True
    assert corpus.public_hits.count("POST /echo?pay") == 1


async def test_a_button_that_sends_nothing_goes_on_even_under_account(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    _scope, session, view = await _signed_in(real_pool, corpus, "/posting")

    await _act(session, ref_for(view, "Réserver", "button"))

    page = session.page
    assert page is not None
    assert await page.get_by_role("dialog", name="Fenêtre de réservation").is_visible()


async def test_under_account_a_form_its_own_script_sends_is_held_with_its_fields(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    _scope, session, view = await _signed_in(real_pool, corpus, "/posting")
    await session.fill(ref_for(view, "Note", "textbox"), "5")

    with pytest.raises(CommitmentHeld) as hold:
        await _act(session, ref_for(view, "Noter", "button"))

    assert hold.value.commitment.fields == (("Note", "5"),)
    assert "POST /echo?scripted" not in corpus.public_hits


async def test_a_consultation_posted_passes_the_net_by_a_form_or_by_a_script(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session = await real_pool.acquire_session(BrowserScope(uuid4(), uuid4()))
    view = await session.navigate(corpus.public_url("/posting"))
    await session.fill(ref_for(view.content, "Terme", "textbox"), "chaussures")
    await session.fill(ref_for(view.content, "Produit", "textbox"), "chaussures")

    await _act(session, ref_for(view.content, "Trouver", "button"))
    search = ref_for(view.content, "Chercher", "button")
    assert await session.commitment(search, enter=False) is None
    after = await session.click(search)

    assert corpus.public_hits.count("POST /echo?find") == 1
    assert corpus.public_hits.count("POST /echo?search") == 1
    assert "body=q=chaussures" in after.content


async def test_what_a_trackers_frame_posts_on_its_own_is_its_own_business(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    """An audience count carries nothing of the person: it leaves, and the page reads on."""
    session = await real_pool.acquire_session(BrowserScope(uuid4(), uuid4()))

    view = await session.navigate(corpus.public_url("/tracked"))

    assert "Page suivie" in view.content
    assert "POST /beacon" in corpus.public_hits


async def test_under_account_another_frames_post_is_refused_and_never_charged_to_the_act(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    """A hidden frame posting to the person's site: nothing leaves, on load or on the click."""
    _scope, session, view = await _signed_in(real_pool, corpus, "/tracked")
    assert "POST /beacon" not in corpus.public_hits  # on load: refused in silence
    details = ref_for(view, "Afficher les détails", "button")
    assert await session.commitment(details, enter=False) is None

    after = await session.click(details)  # neither held nor refused: the frame's, not its own

    assert "Détails affichés" in after.content
    assert "POST /beacon" not in corpus.public_hits


async def test_what_the_acts_own_frame_posts_is_held_then_sent_once_confirmed(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    scope, session, view = await _signed_in(real_pool, corpus, "/framed-order")
    await session.fill(ref_for(view, "Article", "textbox"), "Livre")
    with pytest.raises(CommitmentHeld) as hold:
        await _act(session, ref_for(view, "Commander par lien", "link"))
    assert hold.value.commitment.action == corpus.public_url("/echo")
    assert "POST /echo" not in corpus.public_hits

    result = await _confirm(real_pool, scope, hold.value)

    assert result["success"] is True
    assert corpus.public_hits.count("POST /echo") == 1


async def test_enter_in_a_framed_field_is_read_in_its_frame(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    """The focus is followed into the frame that holds it: a widget's form is the widget's."""
    session = await real_pool.acquire_session(BrowserScope(uuid4(), uuid4()))
    view = await session.navigate(corpus.public_url("/framed-order"))
    await session.fill(ref_for(view.content, "E-mail", "textbox"), "ada@example.org")

    pending = await session.commitment(None, enter=True)

    assert pending is not None
    assert (pending.label, pending.reasons) == ("E-mail", ("contact",))
    assert pending.action == corpus.public_url("/echo")


async def test_a_widget_of_another_site_holds_what_its_act_sends_under_that_sites_account(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    """The act's own documents are its page's and its FRAME's: a booking widget pays from its own."""
    scope = BrowserScope(uuid4(), uuid4())
    session = await real_pool.acquire_session(scope)
    await session.grant_account(corpus.widget_base)
    view = await session.navigate(corpus.public_url("/widget-host"))
    with pytest.raises(CommitmentHeld) as hold:
        await _act(session, ref_for(view.content, "Payer la réservation", "button"))
    assert "POST /echo?booking" not in corpus.widget_hits

    result = await _confirm(real_pool, scope, hold.value)

    assert result["success"] is True
    assert corpus.widget_hits.count("POST /echo?booking") == 1
