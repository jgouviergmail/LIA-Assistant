"""An act commits the person through what it carries of them: on a real Chromium (ADR-059 (k)).

The pages reproduce what was measured on live sites (2026-12-09). A consultation posted — a
date in a plain field, a day changed by a script with no button — is sent without a question:
the rule it replaced held both as commitments. An e-mail address typed in a plain field is
held, read on the page or on the wire. Under the person's account an act asks unless what it
sends only reads. A payment card's number is never typed, whatever the field says of itself.
"""

from __future__ import annotations

from uuid import uuid4

import pytest

from src.core.browser_scope import BrowserScope
from src.infrastructure.browser.commitments import CommitmentHeld
from src.infrastructure.browser.errors import BrowserRefusal, BrowserRefusalReason
from src.infrastructure.browser.models import PageSnapshot
from src.infrastructure.browser.pool import BrowserPool
from src.infrastructure.browser.session import BrowserSession
from src.infrastructure.browser.stakes import address_key
from tests.helpers.browser_harness import CorpusServer, ref_for

pytestmark = pytest.mark.integration

_ADDRESS = "ada@example.org"


async def _on_the_page(pool: BrowserPool, corpus: CorpusServer) -> tuple[BrowserSession, str]:
    session = await pool.acquire_session(BrowserScope(uuid4(), uuid4()))
    view = await session.navigate(corpus.public_url("/stakes"))
    return session, view.content


async def _click(session: BrowserSession, ref: str) -> PageSnapshot:
    """A click as the page tools run it: the act read first, then performed."""
    assert await session.commitment(ref, enter=False) is None
    return await session.click(ref)


async def test_a_posted_consultation_is_sent_without_a_question(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    """One plain field, a date, posted: what production held as a commitment on 2026-12-09."""
    session, view = await _on_the_page(real_pool, corpus)
    await session.fill(ref_for(view, "Jour", "textbox"), "13/12/2026")

    after = await _click(session, ref_for(view, "Afficher", "button"))

    assert corpus.public_hits.count("POST /echo?slots") == 1
    assert "body=d=13%2F12%2F2026" in after.content


async def test_enter_in_its_field_sends_it_the_same(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session, view = await _on_the_page(real_pool, corpus)
    day = ref_for(view, "Jour", "textbox")
    await session.fill(day, "13/12/2026")

    assert await session.commitment(day, enter=True) is None
    await session.press_key("Enter")

    assert corpus.public_hits.count("POST /echo?slots") == 1


async def test_a_day_changed_by_a_script_with_no_button_passes(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session, view = await _on_the_page(real_pool, corpus)

    after = await _click(session, ref_for(view, "Jour suivant", "link"))

    assert corpus.public_hits.count("POST /echo?day") == 1
    assert "dc=14%2F12%2F2026" in after.content


async def test_an_address_typed_in_a_plain_field_is_held_before_the_act(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session, view = await _on_the_page(real_pool, corpus)
    await session.fill(ref_for(view, "Courriel", "textbox"), _ADDRESS)

    pending = await session.commitment(ref_for(view, "Valider", "button"), enter=False)

    assert pending is not None
    assert pending.reasons == ("contact",)
    assert pending.fields == (("Courriel", _ADDRESS),)
    assert "POST /echo?join" not in corpus.public_hits


async def test_a_field_that_declares_a_name_is_held_whoever_it_names(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session, view = await _on_the_page(real_pool, corpus)
    await session.fill(ref_for(view, "Signature", "textbox"), "Grace")

    pending = await session.commitment(ref_for(view, "Signer", "button"), enter=False)

    assert pending is not None and pending.reasons == ("contact",)


async def test_what_a_script_sends_of_a_typed_address_is_held_on_the_wire(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    """No form at all: a plain button, a JSON payload. The card shows what it carried."""
    session, view = await _on_the_page(real_pool, corpus)
    await session.fill(ref_for(view, "Adresse de rappel", "textbox"), _ADDRESS)

    with pytest.raises(CommitmentHeld) as hold:
        await _click(session, ref_for(view, "Continuer", "button"))

    held = hold.value.commitment
    assert (held.kind, held.label, held.reasons) == ("send", "Continuer", ("contact",))
    assert held.fields == (("Adresse de rappel", _ADDRESS),)
    assert "POST /echo?lead" not in corpus.public_hits


async def test_the_same_script_sends_what_reaches_nobody(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session, view = await _on_the_page(real_pool, corpus)
    await session.fill(ref_for(view, "Adresse de rappel", "textbox"), "demain vers 14 h")

    after = await _click(session, ref_for(view, "Continuer", "button"))

    assert corpus.public_hits.count("POST /echo?lead") == 1
    assert "Demande transmise" in after.content


async def test_without_an_account_a_write_carries_nothing_of_anyone(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session, view = await _on_the_page(real_pool, corpus)

    after = await _click(session, ref_for(view, "Court n° 4", "button"))

    assert corpus.public_hits.count("POST /echo?book") == 1
    assert "Court retenu" in after.content


async def test_under_the_persons_account_a_write_is_held(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session, view = await _on_the_page(real_pool, corpus)
    await session.grant_account(corpus.public_url("/"))

    with pytest.raises(CommitmentHeld) as hold:
        await _click(session, ref_for(view, "Court n° 4", "button"))

    assert hold.value.commitment.reasons == ("account",)
    assert "POST /echo?book" not in corpus.public_hits


async def test_under_account_a_declared_read_and_a_beacon_pass(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session, view = await _on_the_page(real_pool, corpus)
    await session.grant_account(corpus.public_url("/"))

    listed = await _click(session, ref_for(view, "Tous les courts", "button"))
    counted = await _click(session, ref_for(view, "Plan du club", "button"))

    assert "Courts listés" in listed.content and "Plan affiché" in counted.content
    assert corpus.public_hits.count("POST /echo?graphql") == 1
    assert corpus.public_hits.count("POST /beacon") == 1


async def test_under_account_a_posted_form_asks_before_it_is_sent(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    """A form posted there may book as well as search: the page cannot say, the person can."""
    session, view = await _on_the_page(real_pool, corpus)
    await session.grant_account(corpus.public_url("/"))
    await session.fill(ref_for(view, "Jour", "textbox"), "13/12/2026")

    pending = await session.commitment(ref_for(view, "Afficher", "button"), enter=False)

    assert pending is not None and pending.reasons == ("account",)


async def test_what_the_next_page_sends_as_it_loads_is_not_the_clicks(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session, view = await _on_the_page(real_pool, corpus)
    await session.grant_account(corpus.public_url("/"))

    after = await _click(session, ref_for(view, "Autre page", "link"))

    assert after.url == corpus.public_url("/loads-by-post")
    assert corpus.public_hits.count("POST /echo?results") == 1


async def test_a_dialog_answered_goes_on_with_the_act_that_opened_it(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    """« Leave the club? » — OK: what the page sends then is the click's, and it asks."""
    session, view = await _on_the_page(real_pool, corpus)
    await session.grant_account(corpus.public_url("/"))
    asked = await _click(session, ref_for(view, "Mon adhésion", "button"))
    assert asked.dialog_kind == "confirm"

    with pytest.raises(BrowserRefusal) as refused:
        await session.handle_dialog(accept=True)

    assert refused.value.reason is BrowserRefusalReason.FORM_POST_REFUSED
    assert "POST /echo?leave" not in corpus.public_hits


async def _on_a_page_whose_forms_name_a_control_action(
    pool: BrowserPool, corpus: CorpusServer
) -> tuple[BrowserSession, str]:
    """Every form posts a hidden control named « action » (measured on a live booking site,
    2026-12-11): in the DOM it stands in place of the form's own property."""
    session = await pool.acquire_session(BrowserScope(uuid4(), uuid4()))
    view = await session.navigate(corpus.public_url("/booking-action-field"))
    await session.grant_account(corpus.public_url("/"))
    return session, view.content


async def test_a_form_whose_control_is_named_action_is_read_for_where_it_really_sends(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session, view = await _on_a_page_whose_forms_name_a_control_action(real_pool, corpus)
    await session.fill(ref_for(view, "Nom", "textbox"), "Grace Hopper")

    search = await session.commitment(ref_for(view, "Afficher", "button"), enter=False)
    booking = await session.commitment(ref_for(view, "Réserver", "button"), enter=False)

    assert search is not None and search.action == corpus.public_url("/echo?slots")
    assert search.reasons == ("account",)
    assert booking is not None and booking.action == corpus.public_url("/echo?book")
    assert set(booking.reasons) == {"contact", "account"}


async def test_a_send_held_on_the_wire_is_carded_beside_such_forms(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    """The card of a held send reads the page's forms: none may break that reading."""
    session, view = await _on_a_page_whose_forms_name_a_control_action(real_pool, corpus)

    with pytest.raises(CommitmentHeld) as hold:
        await _click(session, ref_for(view, "Court n° 2", "button"))

    held = hold.value.commitment
    assert (held.kind, held.label, held.reasons) == ("send", "Court n° 2", ("account",))
    assert "POST /echo?quick" not in corpus.public_hits


async def test_a_card_number_is_never_typed_whatever_the_field_says(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session, view = await _on_the_page(real_pool, corpus)
    card = ref_for(view, "Moyen de règlement", "textbox")

    with pytest.raises(BrowserRefusal) as typed:
        await session.fill(card, "4242 4242 4242 4242")
    with pytest.raises(BrowserRefusal) as planned:
        await session.fill_form(
            [(ref_for(view, "Jour", "textbox"), "13/12/2026"), (card, "4242424242424242")]
        )

    assert typed.value.reason is BrowserRefusalReason.SECRET_VALUE
    assert planned.value.reason is BrowserRefusalReason.SECRET_VALUE
    page = session.page
    assert page is not None
    assert await page.get_by_label("Moyen de règlement").input_value() == ""
    assert await page.get_by_label("Jour", exact=True).input_value() == ""  # never half a form


async def test_an_address_the_persons_records_gave_puts_where_it_leads_under_account(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    """A link from their mail may carry their authority: the page it opens asks before it posts."""
    session = await real_pool.acquire_session(BrowserScope(uuid4(), uuid4()))
    link = corpus.public_url("/redirect?to=/stakes")
    session.begin_task(4000, private_addresses=[address_key(link)])

    view = await session.navigate(link)
    await session.fill(ref_for(view.content, "Jour", "textbox"), "13/12/2026")
    pending = await session.commitment(ref_for(view.content, "Afficher", "button"), enter=False)

    assert view.url == corpus.public_url("/stakes")
    assert pending is not None and pending.reasons == ("account",)
