"""What the agent sees and acts on, on a real Chromium (lot 2 of the 2026-12-06 plan).

Each test names the audit finding it closes. ``window.__lia_events`` (``recorder.js``) records
which element an action really reached: an action is judged by its effect on the page, never by
the absence of an error.
"""

from __future__ import annotations

import time

import pytest
from playwright.async_api import TimeoutError as PlaywrightTimeoutError

from src.infrastructure.browser.errors import BrowserRefusal, BrowserRefusalReason
from src.infrastructure.browser.pool import BrowserPool
from src.infrastructure.browser.session import BrowserSession
from tests.fixtures.browser_scope import browser_scope
from tests.helpers.browser_harness import CorpusServer, recorded_events, ref_for, refs_on

pytestmark = pytest.mark.integration


async def _session(pool: BrowserPool) -> BrowserSession:
    return await pool.acquire_session(browser_scope(), "fr", "Europe/Paris")


async def test_navigate_shows_every_control_and_field_it_can_act_on(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    """F3 + F11: header search, filters, select, both unlabeled fields, with references."""
    session = await _session(real_pool)

    view = await session.navigate(corpus.public_url("/catalogue"))

    for element in (
        'searchbox "Rechercher un produit"',
        'checkbox "Marque A"',
        'combobox "Trier par"',
        'link "Sale"',
        'link "Contact"',
    ):
        assert refs_on(view.content, element), element
    assert len(refs_on(view.content, "textbox [ref=")) == 2
    assert view.interactive_count >= 15


async def test_the_third_of_three_identical_buttons_is_the_one_clicked(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    """F1: same role, same name — the reference names the element, never the first match."""
    session = await _session(real_pool)
    view = await session.navigate(corpus.public_url("/catalogue"))
    carts = refs_on(view.content, 'button "Ajouter au panier"')
    assert len(carts) == 3

    await session.click(carts[2])

    assert await recorded_events(session) == ["click:cart-C"]


async def test_the_second_unlabeled_field_is_the_one_filled(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    """F1 + F3: two fields with no name at all are told apart by their references."""
    session = await _session(real_pool)
    view = await session.navigate(corpus.public_url("/catalogue"))
    first, second = refs_on(view.content, "textbox [ref=")

    await session.fill(second, "3")

    assert session.page is not None
    assert await session.page.locator("[data-id=qty-2]").input_value() == "3"
    assert await session.page.locator("[data-id=qty-1]").input_value() == ""
    assert first != second


async def test_an_element_inside_a_frame_is_seen_and_acted_on(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    """F4: the payment frame's field and button are in the view and answer their references."""
    session = await _session(real_pool)
    view = await session.navigate(corpus.public_url("/iframe"))
    holder = ref_for(view.content, "Titulaire", "textbox")
    pay = ref_for(view.content, "Payer", "button")

    await session.fill(holder, "Ada Lovelace")
    await session.click(pay)

    # Leaving the field for the button commits it: the browser fires its change.
    assert await recorded_events(session, frame=1) == ["input:holder", "change:holder", "click:pay"]


async def test_a_reference_is_understood_however_the_model_copied_it(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    """F13: ``[E12]`` is ``e12``."""
    session = await _session(real_pool)
    view = await session.navigate(corpus.public_url("/catalogue"))
    sale = ref_for(view.content, "Sale", "link")

    await session.click(f"[{sale.upper()}]")

    assert "click:sale" in await recorded_events(session) or "rayon=soldes" in (
        session.page.url if session.page else ""
    )


async def test_a_reference_from_a_page_left_behind_is_refused_at_once(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    """F2: a new document never lends an old reference to another element, and says so fast."""
    session = await _session(real_pool)
    view = await session.navigate(corpus.public_url("/catalogue"))
    old = ref_for(view.content, "Contact", "link")
    await session.navigate(corpus.public_url("/forms"))
    await session.navigate(corpus.public_url("/dialogs"))

    started = time.monotonic()
    with pytest.raises(BrowserRefusal) as refused:
        await session.click(old)

    assert refused.value.reason is BrowserRefusalReason.MISSING_ELEMENT
    assert time.monotonic() - started < 2


async def test_something_that_is_no_reference_is_refused(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session = await _session(real_pool)
    await session.navigate(corpus.public_url("/catalogue"))

    with pytest.raises(BrowserRefusal) as refused:
        await session.click("Ajouter au panier")

    assert refused.value.reason is BrowserRefusalReason.MALFORMED_REF


async def test_a_long_list_folds_and_unfolds_by_its_reference(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    """F12: the view says what it folded, and the reference it names shows the rest whole."""
    session = await _session(real_pool)
    view = await session.navigate(corpus.public_url("/long-list"))
    assert 'link "Offre 12"' in view.content
    assert 'link "Offre 13"' not in view.content
    fold = next(line for line in view.content.splitlines() if "more items" in line)
    list_ref = fold.split("ref=")[1].rstrip(")")

    unfolded = await session.snapshot(target=list_ref)

    assert 'link "Offre 30"' in unfolded.content
    assert '/url: "#offre-30"' in unfolded.content


async def test_find_reaches_an_element_the_view_folded(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    """F12: an element out of the view is found by its words and acted on by its reference."""
    session = await _session(real_pool)
    await session.navigate(corpus.public_url("/long-list"))

    found = await session.find("Offre 27", max_results=5)
    assert found.total == 1
    match = found.matches[0]
    assert match.endswith("→ #offre-27")

    await session.click(ref_for(match, "Offre 27", "link"))

    assert await recorded_events(session) == ["click:offre-27"]


async def test_read_text_reads_the_page_whole(real_pool: BrowserPool, corpus: CorpusServer) -> None:
    session = await _session(real_pool)
    await session.navigate(corpus.public_url("/long-list"))

    page_text = await session.read_text()

    assert "Offre 30 — 130 €" in page_text.content


async def test_a_page_that_answers_an_error_status_says_it(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session = await _session(real_pool)

    view = await session.navigate(corpus.public_url("/no-such-page"))

    assert view.status == 404


async def test_a_frozen_page_gives_the_turn_back_within_its_bound(
    real_pool: BrowserPool, corpus: CorpusServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R5: a renderer stuck in a loop fails the step in bounded time; it never holds the turn."""
    monkeypatch.setattr(
        "src.infrastructure.browser.session.settings.browser_action_timeout_seconds", 3
    )
    session = await _session(real_pool)

    started = time.monotonic()
    with pytest.raises((TimeoutError, PlaywrightTimeoutError)):
        await session.navigate(corpus.public_url("/frozen"))

    assert time.monotonic() - started < 25
