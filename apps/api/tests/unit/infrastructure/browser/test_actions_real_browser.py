"""Actions and waits on a real Chromium (lot 3 of the 2026-12-06 plan).

Each test names the audit finding it closes. ``window.__lia_events`` (``recorder.js``) records
which element an action really reached.
"""

from __future__ import annotations

import time

import pytest

from src.core.config import settings
from src.infrastructure.browser.errors import BrowserRefusal, BrowserRefusalReason
from src.infrastructure.browser.pool import BrowserPool
from src.infrastructure.browser.session import BrowserSession
from tests.fixtures.browser_scope import browser_scope
from tests.helpers.browser_harness import CorpusServer, recorded_events, ref_for, refs_on

pytestmark = pytest.mark.integration


async def _session(pool: BrowserPool) -> BrowserSession:
    return await pool.acquire_session(browser_scope(), "fr", "Europe/Paris")


async def test_an_action_s_result_is_read_once_it_arrived(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    """F6: a click that fetches (800 ms) is read with its result, not before it."""
    session = await _session(real_pool)
    view = await session.navigate(corpus.public_url("/spa"))

    after = await session.click(ref_for(view.content, "Lancer la recherche", "button"))

    assert "Résultats chargés : 12 offres" in after.content


async def test_a_page_that_never_goes_quiet_is_read_within_its_bound(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    """F7: a long poll and a beacon every 400 ms never let the network go quiet."""
    session = await _session(real_pool)

    started = time.monotonic()
    view = await session.navigate(corpus.public_url("/busy-network"))

    assert "Résultats en direct" in view.content
    assert time.monotonic() - started < settings.browser_networkidle_wait_seconds + 4


async def test_a_click_that_navigates_reads_the_page_it_opened(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session = await _session(real_pool)
    view = await session.navigate(corpus.public_url("/catalogue"))

    after = await session.click(ref_for(view.content, "Sale", "link"))

    assert after.url.endswith("/catalogue?rayon=soldes")
    assert "Ajouter au panier" in after.content


async def test_the_browser_presents_itself_as_the_engine_it_runs(
    real_pool: BrowserPool, corpus: CorpusServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    """S7: the User-Agent and the client hints name the same version; webdriver reads false."""
    # Hermetic: the deployment's own setting is the operator's; the default derives it.
    monkeypatch.setattr("src.infrastructure.browser.pool.settings.browser_user_agent", "")
    session = await _session(real_pool)
    await session.navigate(corpus.public_url("/catalogue"))
    assert session.page is not None and real_pool._browser is not None
    major = real_pool._browser.version.split(".")[0]

    user_agent = await session.page.evaluate("navigator.userAgent")
    brands = await session.page.evaluate(
        "navigator.userAgentData.brands.map((brand) => brand.version)"
    )
    webdriver = await session.page.evaluate("navigator.webdriver")

    assert f"Chrome/{major}.0.0.0" in user_agent
    assert "Headless" not in user_agent
    assert major in brands
    assert webdriver is False


async def test_a_consent_banner_is_refused_never_accepted(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    """F8 + Q2: inside the consent container, the exact refusal is the one clicked."""
    session = await _session(real_pool)

    view = await session.navigate(corpus.public_url("/consent"))

    assert await recorded_events(session) == ["click:consent-reject"]
    assert "Vos choix sur les cookies" not in view.content


async def test_a_page_without_a_banner_is_left_untouched(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    """F8: « Book now » is no consent button; nothing on the page is clicked."""
    session = await _session(real_pool)

    await session.navigate(corpus.public_url("/no-banner"))

    assert await recorded_events(session) == []


async def _body_mark(session: BrowserSession, key: str) -> str | None:
    assert session.page is not None
    mark = await session.page.evaluate("(key) => document.body.dataset[key] ?? null", key)
    return None if mark is None else str(mark)


async def test_a_confirm_waits_for_the_agent_s_answer(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    """F10: a confirm is held and shown, never dismissed in silence; nothing else runs first."""
    session = await _session(real_pool)
    view = await session.navigate(corpus.public_url("/dialogs"))

    held = await session.click(ref_for(view.content, "Vider le panier", "button"))

    assert (held.dialog_kind, held.dialog_message) == ("confirm", "Vider le panier ?")
    with pytest.raises(BrowserRefusal) as refused:
        await session.snapshot()
    assert refused.value.reason is BrowserRefusalReason.DIALOG_PENDING

    answered = await session.handle_dialog(accept=True)

    assert answered.dialog_kind is None
    assert await _body_mark(session, "cart") == "emptied"


async def test_a_dismissed_confirm_keeps_what_it_guarded(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session = await _session(real_pool)
    view = await session.navigate(corpus.public_url("/dialogs"))
    await session.click(ref_for(view.content, "Vider le panier", "button"))

    await session.handle_dialog(accept=False)

    assert await _body_mark(session, "cart") == "kept"


async def test_an_alert_lets_the_page_go_on_once_read(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session = await _session(real_pool)
    view = await session.navigate(corpus.public_url("/dialogs"))

    held = await session.click(ref_for(view.content, "Prévenir", "button"))
    await session.handle_dialog(accept=True)

    assert (held.dialog_kind, held.dialog_message) == ("alert", "Stock épuisé")
    assert await _body_mark(session, "noticed") == "yes"


async def test_answering_when_no_dialog_waits_is_refused(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session = await _session(real_pool)
    await session.navigate(corpus.public_url("/dialogs"))

    with pytest.raises(BrowserRefusal) as refused:
        await session.handle_dialog(accept=True)

    assert refused.value.reason is BrowserRefusalReason.NO_DIALOG


async def test_a_link_opening_a_new_tab_continues_in_it(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    """F9: the tab a click opens is kept and becomes current; the agent can go back."""
    session = await _session(real_pool)
    view = await session.navigate(corpus.public_url("/dialogs"))

    opened = await session.click(ref_for(view.content, "Ouvrir le comparateur", "link"))

    assert opened.url.endswith("/popup-target")
    assert (opened.tab_index, opened.tab_count) == (1, 2)
    back = await session.select_tab(0)
    assert back.url.endswith("/dialogs")
    assert [tab.current for tab in await session.list_tabs()] == [True, False]


async def test_a_tab_opened_on_an_internal_address_is_refused_and_closed(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    """S2: the new tab's first document is refused, the agent told, the tab closed."""
    session = await _session(real_pool)
    view = await session.navigate(corpus.public_url("/dialogs"))

    with pytest.raises(BrowserRefusal) as refused:
        await session.click(ref_for(view.content, "Ouvrir l'outil interne", "button"))

    assert refused.value.reason is BrowserRefusalReason.BLOCKED_URL
    assert len(await session.list_tabs()) == 1
    assert corpus.internal_hits == []


async def test_closing_the_current_tab_returns_to_the_last_one_left(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session = await _session(real_pool)
    view = await session.navigate(corpus.public_url("/dialogs"))
    await session.click(ref_for(view.content, "Ouvrir le comparateur", "link"))

    left = await session.close_tab(1)

    assert left.url.endswith("/dialogs")
    assert left.tab_count == 1


async def _value(session: BrowserSession, data_id: str) -> str:
    assert session.page is not None
    return await session.page.locator(f"[data-id={data_id}]").input_value()


async def test_a_native_list_is_chosen_by_the_label_of_its_option(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    """F5: a <select> is chosen by an option's label, case aside."""
    session = await _session(real_pool)
    view = await session.navigate(corpus.public_url("/forms"))

    await session.select_option(ref_for(view.content, "Classe", "combobox"), ["affaires"])

    assert await _value(session, "class") == "Affaires"


async def test_an_option_the_list_lacks_is_refused_at_once(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session = await _session(real_pool)
    view = await session.navigate(corpus.public_url("/forms"))

    started = time.monotonic()
    with pytest.raises(BrowserRefusal) as refused:
        await session.select_option(ref_for(view.content, "Classe", "combobox"), ["Première"])

    assert refused.value.reason is BrowserRefusalReason.NO_SUCH_OPTION
    assert time.monotonic() - started < 2


async def test_suggestions_that_follow_each_key_appear_when_typed_slowly(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    """A field that suggests on each key press shows its suggestions to a slow typing."""
    session = await _session(real_pool)
    view = await session.navigate(corpus.public_url("/forms"))

    after = await session.fill(ref_for(view.content, "Ville", "textbox"), "Par", slowly=True)

    assert 'option "Par (Centre)"' in after.content


async def test_a_search_submitted_with_enter_loads_its_results(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session = await _session(real_pool)
    view = await session.navigate(corpus.public_url("/forms"))

    await session.fill(ref_for(view.content, "Rechercher", "searchbox"), "chaussures")
    after = await session.press_key("Enter")

    assert after.url.endswith("/forms?q=chaussures")


async def test_a_form_is_filled_in_one_action(real_pool: BrowserPool, corpus: CorpusServer) -> None:
    session = await _session(real_pool)
    view = await session.navigate(corpus.public_url("/forms"))
    fields = [
        (ref_for(view.content, "Nom", "textbox"), "Ada"),
        (ref_for(view.content, "E-mail", "textbox"), "ada@example.org"),
        (ref_for(view.content, "Message", "textbox"), "Bonjour"),
        (ref_for(view.content, "Classe", "combobox"), "Affaires"),
    ]

    await session.fill_form(fields)

    values = [await _value(session, key) for key in ("name", "email", "message", "class")]
    assert values == ["Ada", "ada@example.org", "Bonjour", "Affaires"]


async def test_a_secret_field_is_never_typed(real_pool: BrowserPool, corpus: CorpusServer) -> None:
    """Passwords and card numbers are the person's to type; a form holding one is refused whole."""
    session = await _session(real_pool)
    view = await session.navigate(corpus.public_url("/forms"))
    name = ref_for(view.content, "Nom", "textbox")
    card = ref_for(view.content, "Numéro de carte", "textbox")

    for secret in (ref_for(view.content, "Mot de passe", "textbox"), card):
        with pytest.raises(BrowserRefusal) as refused:
            await session.fill(secret, "4111111111111111")
        assert refused.value.reason is BrowserRefusalReason.SECRET_FIELD
    with pytest.raises(BrowserRefusal):
        await session.fill_form([(name, "Ada"), (card, "4111111111111111")])

    assert await recorded_events(session) == []


async def test_a_covered_button_is_refused_at_once_then_reached_uncovered(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session = await _session(real_pool)
    view = await session.navigate(corpus.public_url("/covered"))
    reserve = ref_for(view.content, "Réserver", "button")

    started = time.monotonic()
    with pytest.raises(BrowserRefusal) as refused:
        await session.click(reserve)
    assert refused.value.reason is BrowserRefusalReason.COVERED
    assert time.monotonic() - started < 2

    await session.click(ref_for(view.content, "Fermer la publicité", "button"))
    await session.click(reserve)

    assert await recorded_events(session) == ["click:close-ad", "click:reserve"]


async def test_a_menu_that_opens_on_hover_shows_its_items(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session = await _session(real_pool)
    view = await session.navigate(corpus.public_url("/interactions"))
    assert 'link "Chaussures de course"' not in view.content

    after = await session.hover(ref_for(view.content, "Produits", "button"))

    assert 'link "Chaussures de course"' in after.content


async def test_an_element_is_dragged_onto_another(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session = await _session(real_pool)
    view = await session.navigate(corpus.public_url("/interactions"))

    await session.drag(
        ref_for(view.content, "Article", "button"), ref_for(view.content, "Panier", "region")
    )

    assert await _body_mark(session, "dropped") == "yes"


async def test_a_wait_reads_a_result_that_comes_late(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session = await _session(real_pool)
    view = await session.navigate(corpus.public_url("/interactions"))
    clicked = await session.click(ref_for(view.content, "Calculer", "button"))
    assert "Calcul terminé" not in clicked.content

    shown = await session.wait_for(text="Calcul terminé")
    gone = await session.wait_for(text_gone="Calcul en cours")

    assert shown.waited_for_met is True and "Calcul terminé" in shown.content
    assert gone.waited_for_met is True


async def test_a_wait_that_is_not_met_says_so_within_its_bound(
    real_pool: BrowserPool, corpus: CorpusServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "src.infrastructure.browser.session.settings.browser_page_load_timeout_seconds", 5
    )
    session = await _session(real_pool)
    await session.navigate(corpus.public_url("/interactions"))

    started = time.monotonic()
    waited = await session.wait_for(text="Jamais affiché")

    assert waited.waited_for_met is False
    assert time.monotonic() - started < 9


async def test_going_back_returns_to_the_previous_page(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session = await _session(real_pool)
    await session.navigate(corpus.public_url("/catalogue"))
    await session.navigate(corpus.public_url("/forms"))

    back = await session.go_back()

    assert back.url.endswith("/catalogue")
    assert "Ajouter au panier" in back.content


async def test_going_back_with_no_previous_page_is_refused(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session = await _session(real_pool)
    await session.navigate(corpus.public_url("/catalogue"))

    with pytest.raises(BrowserRefusal) as refused:
        await session.go_back()

    assert refused.value.reason is BrowserRefusalReason.NO_HISTORY


async def test_a_styled_checkbox_drawn_inside_its_label_is_no_cover(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    """A box drawn over a transparent checkbox, inside its label, passes the click on."""
    session = await _session(real_pool)
    view = await session.navigate(corpus.public_url("/custom-controls"))

    await session.click(ref_for(view.content, "J'accepte les conditions", "checkbox"))

    assert session.page is not None
    assert await session.page.locator("[data-id=terms]").is_checked()


async def test_a_styled_checkbox_is_checked_by_a_form_fill_too(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session = await _session(real_pool)
    view = await session.navigate(corpus.public_url("/custom-controls"))

    await session.fill_form(
        [(ref_for(view.content, "J'accepte les conditions", "checkbox"), "true")]
    )

    assert session.page is not None
    assert await session.page.locator("[data-id=terms]").is_checked()


async def test_an_input_shows_only_the_lines_it_changed(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    """E1: after an action the agent reads what changed on the page it already sees."""
    session = await _session(real_pool)
    view = await session.navigate(corpus.public_url("/catalogue"))
    _, second = refs_on(view.content, "textbox [ref=")

    after = await session.fill(second, "3")

    changed = after.content.splitlines()
    assert after.changes_only is True
    assert changed and all(f"[ref={second}]" in line for line in changed)
    assert any(line.startswith("+") and "3" in line for line in changed)


async def test_a_new_task_and_a_new_document_read_the_page_whole(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session = await _session(real_pool)
    view = await session.navigate(corpus.public_url("/catalogue"))
    first, second = refs_on(view.content, "textbox [ref=")
    await session.fill(first, "1")

    session.begin_task(view_budget_tokens=settings.browser_ax_tree_max_tokens)
    after_new_task = await session.fill(second, "2")
    opened = await session.click(ref_for(view.content, "Sale", "link"))

    assert after_new_task.changes_only is False
    assert 'heading "Chaussures"' in after_new_task.content
    assert opened.changes_only is False
