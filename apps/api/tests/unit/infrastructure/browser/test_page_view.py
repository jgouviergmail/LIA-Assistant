"""The lean, budgeted view of a page built from Playwright's AI snapshot (lot 2, 2026-12-06).

The snapshot below is the one Chromium 156 produced for the corpus catalogue; the real-browser
suites hold the same rules against live pages.
"""

from __future__ import annotations

import pytest

from src.core.constants import BROWSER_VIEW_LIST_KEEP, BROWSER_VIEW_TEXT_CHARS
from src.infrastructure.browser.page_view import (
    document_key,
    find_matches,
    lean_view,
    normalize_ref,
    render_view,
    view_changes,
)

pytestmark = pytest.mark.unit

CATALOGUE = """\
- generic [ref=e4]:
  - banner [ref=e5]:
    - link "Accueil de la boutique" [ref=e6] [cursor=pointer]:
      - /url: /catalogue
      - text: Boutique
    - search [ref=e7]:
      - searchbox "Rechercher un produit" [ref=e8]
      - button "Rechercher" [ref=e9]
  - generic [ref=e15]:
    - complementary "Filtres" [ref=e16]:
      - heading "Filtres" [level=2] [ref=e17]
      - generic [ref=e18]:
        - checkbox "Marque A" [ref=e19]
        - text: Marque A
      - generic [ref=e22]:
        - combobox "Trier par" [ref=e23]:
          - option "Pertinence" [selected]
          - option "Prix croissant"
    - main [ref=e24]:
      - heading "Chaussures" [level=1] [ref=e25]
      - list "Résultats" [ref=e38]:
        - listitem [ref=e39]:
          - link [ref=e40] [cursor=pointer]:
            - /url: /produit?id=A
            - heading "Modèle A" [level=3] [ref=e41]
          - text: 49,99 €
          - button "Ajouter au panier" [ref=e42]
      - paragraph [ref=e51]: Quantités
      - textbox [ref=e52]
      - textbox [ref=e53]
  - contentinfo [ref=e55]:
    - link "Contact" [ref=e57] [cursor=pointer]:
      - /url: /contact"""


def _long_list(items: int) -> str:
    lines = ["- main [ref=e1]:", '  - list "Résultats" [ref=e2]:']
    for n in range(items):
        lines += [
            f"    - listitem [ref=e{10 + 2 * n}]:",
            f'      - link "Offre {n + 1}" [ref=e{11 + 2 * n}]',
        ]
    lines.append('  - button "Page suivante" [ref=e900]')
    return "\n".join(lines)


class TestReferences:
    @pytest.mark.parametrize(
        ("raw", "ref"),
        [
            ("e12", "e12"),
            ("E12", "e12"),
            ("[E12]", "e12"),
            ("[ref=e12]", "e12"),
            ("ref=f1e3", "f1e3"),
            ("  f12e340 ", "f12e340"),
        ],
    )
    def test_a_reference_is_read_however_the_model_copied_it(self, raw: str, ref: str) -> None:
        assert normalize_ref(raw) == ref

    @pytest.mark.parametrize(
        "raw", ["", "12", "Ajouter au panier", "e", "f1", "e12x", "e 12", "#e12"]
    )
    def test_anything_else_names_no_reference(self, raw: str) -> None:
        assert normalize_ref(raw) is None


class TestLeanView:
    def test_every_control_heading_landmark_and_field_is_kept(self) -> None:
        view = lean_view(CATALOGUE)

        for kept in (
            "banner [ref=e5]",
            'searchbox "Rechercher un produit" [ref=e8]',
            'checkbox "Marque A" [ref=e19]',
            'combobox "Trier par" [ref=e23]',
            'heading "Chaussures" [level=1] [ref=e25]',
            "link [ref=e40]",
            'heading "Modèle A" [level=3] [ref=e41]',
            'button "Ajouter au panier" [ref=e42]',
            "textbox [ref=e52]",
            "textbox [ref=e53]",
            "contentinfo [ref=e55]",
        ):
            assert kept in view, kept

    def test_containers_and_addresses_are_left_out_text_is_read(self) -> None:
        view = lean_view(CATALOGUE)

        assert "generic [ref=e4]" not in view
        assert "/url:" not in view
        assert "- text: 49,99 €" in view
        assert "- paragraph [ref=e51]: Quantités" in view

    def test_nesting_is_kept_as_written(self) -> None:
        lines = lean_view(CATALOGUE).splitlines()

        assert '      - searchbox "Rechercher un produit" [ref=e8]' in lines
        assert '        - checkbox "Marque A" [ref=e19]' in lines

    def test_a_long_text_is_cut_and_says_so(self) -> None:
        long_text = "x" * (BROWSER_VIEW_TEXT_CHARS * 3)
        view = lean_view(f"- main [ref=e1]:\n  - text: {long_text}")

        text_line = view.splitlines()[1]
        assert text_line.endswith("…")
        assert len(text_line.strip()) <= BROWSER_VIEW_TEXT_CHARS + 1

    def test_a_long_list_folds_behind_the_reference_that_unfolds_it(self) -> None:
        hidden = 9
        view = lean_view(_long_list(BROWSER_VIEW_LIST_KEEP + hidden))

        assert f'link "Offre {BROWSER_VIEW_LIST_KEEP}"' in view
        assert f'link "Offre {BROWSER_VIEW_LIST_KEEP + 1}"' not in view
        assert f"- … {hidden} more items (expand with ref=e2)" in view
        assert 'button "Page suivante" [ref=e900]' in view

    def test_a_short_list_is_shown_whole(self) -> None:
        view = lean_view(_long_list(BROWSER_VIEW_LIST_KEEP))

        assert f'link "Offre {BROWSER_VIEW_LIST_KEEP}"' in view
        assert "more items" not in view


class TestBudget:
    def test_a_view_within_its_budget_is_whole(self) -> None:
        view = render_view(CATALOGUE, lean=True, budget_tokens=10_000)

        assert view.hidden_lines == 0
        assert view.text == lean_view(CATALOGUE)

    def test_a_view_over_its_budget_is_cut_at_a_line_and_counts_what_it_hid(self) -> None:
        whole = lean_view(_long_list(BROWSER_VIEW_LIST_KEEP))

        view = render_view(_long_list(BROWSER_VIEW_LIST_KEEP), lean=True, budget_tokens=60)

        kept = view.text.splitlines()
        assert 0 < len(kept) < len(whole.splitlines())
        assert kept == whole.splitlines()[: len(kept)]
        assert view.hidden_lines == len(whole.splitlines()) - len(kept)
        assert 0 < view.tokens <= 60

    def test_a_target_view_keeps_addresses_and_every_item(self) -> None:
        view = render_view(_long_list(BROWSER_VIEW_LIST_KEEP + 5), lean=False, budget_tokens=10_000)

        assert f'link "Offre {BROWSER_VIEW_LIST_KEEP + 5}"' in view.text
        assert "more items" not in view.text

    def test_the_counts_are_of_actionable_references(self) -> None:
        view = render_view(CATALOGUE, lean=True, budget_tokens=10_000)

        # searchbox, button, checkbox, combobox, 3 links, button, 2 textboxes
        assert view.actionable == 10
        assert view.total_refs == CATALOGUE.count("[ref=")


class TestFind:
    def test_a_match_carries_its_reference_and_a_link_its_address(self) -> None:
        matches = find_matches(CATALOGUE, "accueil")

        assert matches == ['link "Accueil de la boutique" [ref=e6] [cursor=pointer] → /catalogue']

    def test_a_text_match_names_the_nearest_element_to_act_on(self) -> None:
        matches = find_matches(CATALOGUE, "49,99")

        assert matches == ["text: 49,99 € (in listitem [ref=e39])"]

    def test_an_address_matches_too(self) -> None:
        assert find_matches(CATALOGUE, "id=A") == [
            "link [ref=e40] [cursor=pointer] → /produit?id=A"
        ]

    def test_an_address_yaml_quoted_reads_without_its_quotes(self) -> None:
        snapshot = '- link "Offre 3" [ref=e8] [cursor=pointer]:\n  - /url: "#offre-3"'

        assert find_matches(snapshot, "offre 3") == [
            'link "Offre 3" [ref=e8] [cursor=pointer] → #offre-3'
        ]

    def test_a_match_deep_in_a_long_text_stays_in_sight(self) -> None:
        paragraph = "Histoire " * 60 + "inaugurée en 1889 pour l'Exposition" + " suite" * 40
        snapshot = f"- main [ref=e1]:\n  - paragraph [ref=e2]: {paragraph}"

        [match] = find_matches(snapshot, "1889")

        assert match.startswith("paragraph [ref=e2]: Histoire")
        assert "inaugurée en 1889" in match

    def test_words_are_matched_literally(self) -> None:
        assert find_matches(CATALOGUE, "(.*)+$") == []

    def test_nothing_found_is_an_empty_answer(self) -> None:
        assert find_matches(CATALOGUE, "introuvable") == []


class TestChanges:
    """After an action, the agent reads what changed on the page it already sees."""

    def test_a_small_change_shows_only_its_lines(self) -> None:
        after = CATALOGUE.replace("      - textbox [ref=e53]", "      - textbox [ref=e53]: 3")

        changes = view_changes(CATALOGUE, after, 0.5)

        assert changes is not None
        assert changes.splitlines() == [
            "-       - textbox [ref=e53]",
            "+       - textbox [ref=e53]: 3",
        ]

    def test_a_page_that_did_not_change_says_so(self) -> None:
        assert view_changes(CATALOGUE, CATALOGUE, 0.5) == ""

    def test_a_page_mostly_rewritten_is_shown_whole(self) -> None:
        assert view_changes(CATALOGUE, _long_list(30), 0.5) is None

    @pytest.mark.parametrize(
        ("view", "key"),
        [
            ('- main [ref=e4]:\n  - button "OK" [ref=e5]', ""),
            ("- main [ref=f3e2]:", "f3"),
            ("", ""),
        ],
    )
    def test_a_document_is_known_by_its_reference_prefix(self, view: str, key: str) -> None:
        assert document_key(view) == key
