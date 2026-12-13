"""What an action commits, read on a real page before it happens (ADR-059, owner decision Q1).

The corpus's forms (the audit's, 2026-12-06): a search and a query commit nothing; a contact
form carrying an e-mail address and a booking carrying a phone number commit, whatever their
method; Enter in a field commits as its form's button would, Enter in a message adds a line
and sends nothing. A control outside any form is read as nothing, whatever its words: what it
sends is judged on the wire (``test_stakes_real_browser.py``).
"""

from __future__ import annotations

import html
from uuid import uuid4

import pytest

from src.core.browser_scope import BrowserScope
from src.infrastructure.browser.commitments import Commitment
from src.infrastructure.browser.pool import BrowserPool
from src.infrastructure.browser.session import BrowserSession
from src.infrastructure.browser.stakes import Owner
from tests.helpers.browser_harness import CorpusServer, ref_for

pytestmark = pytest.mark.integration


async def _filled_forms(real_pool: BrowserPool, corpus: CorpusServer) -> tuple[BrowserSession, str]:
    session = await real_pool.acquire_session(BrowserScope(uuid4(), uuid4()))
    view = await session.navigate(corpus.public_url("/forms"))
    page = session.page
    assert page is not None
    for label, value in (
        ("Rechercher", "chaussures"),
        ("Nom", "Jean Martin"),
        ("E-mail", "jean@example.test"),
        ("Message", "Bonjour"),
        ("Convives", "2"),
        ("Téléphone", "0600000000"),
        ("Départ", "Paris"),
        ("Arrivée", "Rome"),
    ):
        await page.get_by_label(label, exact=True).fill(value)
    return session, view.content


async def _clicking(session: BrowserSession, view: str, label: str) -> Commitment | None:
    return await session.commitment(ref_for(view, label, "button"), enter=False)


async def _entering(session: BrowserSession, view: str, label: str) -> Commitment | None:
    return await session.commitment(ref_for(view, label, "textbox"), enter=True)


async def test_a_search_and_a_query_commit_nothing(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session, view = await _filled_forms(real_pool, corpus)

    assert await _clicking(session, view, "Rechercher") is None
    assert await _clicking(session, view, "Voir les vols") is None
    assert await _entering(session, view, "Départ") is None


async def test_a_posted_contact_form_commits_with_what_it_sends(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session, view = await _filled_forms(real_pool, corpus)

    sent = await _clicking(session, view, "Envoyer")

    assert sent is not None
    assert (sent.method, sent.label, sent.enter) == ("post", "Envoyer", False)
    assert sent.reasons == ("contact",)
    assert sent.action.endswith("/echo")
    assert dict(sent.fields) == {
        "Nom": "Jean Martin",
        "E-mail": "jean@example.test",
        "Message": "Bonjour",
    }


async def test_a_booking_carrying_a_phone_number_commits_though_it_is_not_posted(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session, view = await _filled_forms(real_pool, corpus)

    booked = await _clicking(session, view, "Réserver la table")

    assert booked is not None
    assert (booked.method, booked.reasons) == ("get", ("contact",))
    assert ("Téléphone", "0600000000") in booked.fields


async def test_enter_commits_as_its_form_would_and_never_in_a_message(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session, view = await _filled_forms(real_pool, corpus)

    entered = await _entering(session, view, "Nom")

    assert entered is not None and entered.enter and entered.label == "Nom"
    assert await _entering(session, view, "Message") is None


async def test_enter_on_the_focused_submit_control_is_read_as_its_click(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session, view = await _filled_forms(real_pool, corpus)
    page = session.page
    assert page is not None
    await page.get_by_role("button", name="Envoyer").focus()

    entered = await session.commitment(None, enter=True)

    assert entered is not None and entered.label == "Envoyer" and entered.method == "post"


@pytest.mark.parametrize(
    "label",
    ["Commander", "Passer la commande", "Payer 42 €", "Jetzt kaufen", "立即购买", "Voir le panier"],
)
async def test_a_control_outside_any_form_is_read_as_nothing_whatever_its_words(
    real_pool: BrowserPool, corpus: CorpusServer, label: str
) -> None:
    """No word arms or holds an act: only what it sends does, judged as it leaves."""
    session, _view = await _filled_forms(real_pool, corpus)
    page = session.page
    assert page is not None
    await page.set_content(f'<button type="button" id="probe">{html.escape(label)}</button>')
    view = await session.snapshot()

    assert await session.commitment(ref_for(view.content, label, "button"), enter=False) is None


async def test_the_fingerprint_follows_every_value_the_person_confirms(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session, view = await _filled_forms(real_pool, corpus)
    page = session.page
    assert page is not None
    before = await _clicking(session, view, "Envoyer")
    as_read = await session.form_fingerprint(ref_for(view, "Envoyer", "button"), enter=False)

    await page.get_by_label("E-mail", exact=True).fill("autre@example.test")
    after = await _clicking(session, view, "Envoyer")

    assert before is not None and after is not None
    assert before.fingerprint == as_read != after.fingerprint


async def test_a_secret_is_never_shown_wherever_its_field_declares_it(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    """``section-pay cc-number`` declares a card after another name: it stays off the card."""
    session, _view = await _filled_forms(real_pool, corpus)
    page = session.page
    assert page is not None
    await page.set_content(
        '<form method="post" action="/echo"><input name="mail" aria-label="Courriel" '
        'value="ada@example.org"><input name="pan" aria-label="Carte" '
        'autocomplete="section-pay cc-number" value="4242424242424242">'
        "<button>Régler</button></form>"
    )
    view = await session.snapshot()

    paying = await session.commitment(ref_for(view.content, "Régler", "button"), enter=False)

    assert paying is not None
    assert paying.fields == (("Courriel", "ada@example.org"),)
    assert paying.reasons == ("contact", "account")  # a filled secret is the account's


async def test_a_card_shows_each_groups_chosen_option_never_every_option(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    """Measured on a live pizza form: every radio and box was listed, chosen or not.

    The order carries the person's own name and nothing else that reaches them: it is theirs
    to confirm because the account says who they are.
    """
    session = await real_pool.acquire_session(BrowserScope(uuid4(), uuid4()))
    session.begin_task(4000, owner=Owner(names=("Ada Lovelace",)))
    view = await session.navigate(corpus.public_url("/pizza"))
    page = session.page
    assert page is not None
    await page.get_by_label("Client", exact=True).fill("Ada Lovelace")
    await page.get_by_label("Moyenne", exact=True).check()
    await page.get_by_label("Bacon", exact=True).check()
    await page.get_by_label("Oignon", exact=True).check()
    await page.locator("select[name=country]").select_option("fr")  # its label wraps it

    order = await _clicking(session, view.content, "Commander")

    assert order is not None
    assert order.fields == (
        ("Client", "Ada Lovelace"),
        ("Taille", "Moyenne"),
        ("Garnitures", "Bacon"),
        ("Garnitures", "Oignon"),
        ("Pays", "France"),
    )


async def test_the_same_order_under_a_strangers_name_is_nobodys_to_confirm(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    """The written limit: a name alone, not the person's, carries nothing of them."""
    session = await real_pool.acquire_session(BrowserScope(uuid4(), uuid4()))
    session.begin_task(4000, owner=Owner(names=("Ada Lovelace",)))
    view = await session.navigate(corpus.public_url("/pizza"))
    page = session.page
    assert page is not None
    await page.get_by_label("Client", exact=True).fill("Grace Hopper")

    assert await _clicking(session, view.content, "Commander") is None
