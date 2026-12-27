"""An answer's Markdown as the two bodies of an e-mail: simple HTML on an allowlist, and text."""

from __future__ import annotations

import re
from html.parser import HTMLParser

import pytest

from src.infrastructure.email import markdown_email
from src.infrastructure.email.markdown_email import EMAIL_MARKS, email_bodies
from tests.support.cpu_growth import measure_growth

pytestmark = pytest.mark.unit

ANSWER = """## Courses

Voici la **liste** mise à jour, avec *deux* ajouts :

- lait
- pain

1. ouvrir l'application
2. valider

| Produit | Prix |
|---|---:|
| Lait | 1,20 € |

```python
print("bonjour")
```

Le détail est sur [la page du magasin](https://example.com/liste?id=1&x=2) et `inline`.

> une citation
"""


class _Marks(HTMLParser):
    """Every mark and attribute an HTML body holds."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tags: list[str] = []
        self.attributes: list[tuple[str, str, str | None]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tags.append(tag)
        self.attributes.extend((tag, name, value) for name, value in attrs)


def _marks(html: str) -> _Marks:
    seen = _Marks()
    seen.feed(html)
    seen.close()
    return seen


def test_an_answers_markdown_becomes_simple_html() -> None:
    html, _ = email_bodies(ANSWER, footer=None)

    for mark in (
        "<h2>Courses</h2>",
        "<strong>liste</strong>",
        "<em>deux</em>",
        "<li>lait</li>",
        "<ol>",
        "<th",
        ">Lait</td>",
        "<pre",
        "<code>inline</code>",
        "<blockquote",
        '<a href="https://example.com/liste?id=1&amp;x=2">la page du magasin</a>',
    ):
        assert mark in html, mark
    assert 'print("bonjour")' in html.replace("&quot;", '"')


def test_only_the_allowlist_leaves_and_no_attribute_of_the_answers() -> None:
    seen = _marks(email_bodies(ANSWER, footer="12 jetons")[0])

    assert set(seen.tags) <= EMAIL_MARKS
    for tag, name, value in seen.attributes:
        # A link's address, a list's first number, and the fixed style of a mark: nothing
        # a model or a page it read could have written.
        assert (tag, name) in {("a", "href"), ("ol", "start")} or name == "style", (tag, name)
        if name == "style":
            # The mark's own constant, or the footer's under its rule.
            assert value in {
                markdown_email.EMAIL_STYLES.get(tag),
                markdown_email.FOOTER_STYLE,
            }
    assert "class=" not in email_bodies(ANSWER, footer=None)[0]


@pytest.mark.parametrize(
    "hostile",
    [
        "<script>alert(1)</script>",
        '<img src="x" onerror="alert(1)">',
        '<iframe src="https://example.com"></iframe>',
        '<a href="https://example.com" onclick="x()">ici</a>',
        "<style>body{display:none}</style>",
        "texte <b onmouseover=x()>gras</b>",
    ],
)
def test_markup_written_in_an_answer_is_shown_as_text_never_run(hostile: str) -> None:
    html, text = email_bodies(f"Avant\n\n{hostile}\n\nAprès", footer=None)

    seen = _marks(html)
    assert set(seen.tags) <= {"p"}
    assert not seen.attributes
    assert "Avant" in html and "Après" in html and "&lt;" in html
    assert "Avant" in text and "Après" in text


@pytest.mark.parametrize(
    "target", ["javascript:alert(1)", "data:text/html,x", "vbscript:x", "file:///etc/passwd"]
)
def test_a_link_nobody_should_follow_keeps_only_its_words(target: str) -> None:
    html, _ = email_bodies(f"[cliquer ici]({target})", footer=None)

    assert "cliquer ici" in html and "href" not in html


def test_an_image_is_its_words_never_a_remote_picture() -> None:
    html, _ = email_bodies("![le graphique des ventes](https://example.com/c.png)", footer=None)

    assert "<img" not in html and "le graphique des ventes" in html


def test_a_list_keeps_the_number_it_starts_at() -> None:
    html, _ = email_bodies("3. trois\n4. quatre", footer=None)

    assert '<ol start="3">' in html


def test_the_plain_alternative_reads_without_marks_and_keeps_its_links() -> None:
    _, text = email_bodies(ANSWER, footer=None)

    assert "**" not in text and "##" not in text and "```" not in text
    assert "la page du magasin (https://example.com/liste?id=1&x=2)" in text
    assert "• lait" in text and "Lait" in text


def _visible(html: str) -> str:
    """What an HTML body shows: its text, a line break as a newline."""

    class _Text(HTMLParser):
        def __init__(self) -> None:
            super().__init__(convert_charrefs=True)
            self.said: list[str] = []

        def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
            if tag == "br":
                self.said.append("\n")

        def handle_data(self, data: str) -> None:
            self.said.append(data.replace("\n", ""))

    reader = _Text()
    reader.feed(html)
    reader.close()
    return "".join(reader.said)


def test_the_lines_of_an_answer_stay_lines_in_both_bodies() -> None:
    html, text = email_bodies("Objet : rendez-vous\nDate : lundi\nLieu : Lyon", footer=None)

    # A mail body is read line by line: a line the model ended is ended in the HTML too,
    # so the two bodies say the same lines.
    assert _visible(html) == "Objet : rendez-vous\nDate : lundi\nLieu : Lyon"
    assert text == "Objet : rendez-vous\nDate : lundi\nLieu : Lyon"


@pytest.mark.parametrize("tag", ["<br>", "<br/>", "<br />", "<BR/>"])
def test_a_line_break_written_as_a_tag_breaks_the_line(tag: str) -> None:
    # The engine ends the lines of a question it asks with this tag.
    html, text = email_bodies(f"Envoyer ce message ?{tag}\nÀ : Paul{tag}Objet : RDV", footer=None)

    assert "&lt;" not in html
    assert _visible(html) == "Envoyer ce message ?\nÀ : Paul\nObjet : RDV"
    assert text.splitlines() == ["Envoyer ce message ?", "À : Paul", "Objet : RDV"]


def test_a_line_break_tag_breaks_the_line_inside_a_table_cell() -> None:
    html, _ = email_bodies("| Jour | Menu |\n|---|---|\n| Lundi | soupe<br>pain |", footer=None)

    cell = html[html.index("soupe") - 40 : html.index("pain") + 4]
    assert "soupe<br>pain" in cell.replace("<br />", "<br>").replace("\n", "")
    assert "<table" in html and "&lt;br" not in html


def test_a_line_break_tag_shown_as_code_stays_code() -> None:
    html, _ = email_bodies("Écris `<br>` ou :\n\n```\na<br/>b\n```", footer=None)

    # Code is shown as typed: nothing in it is read as a mark.
    assert "<code>&lt;br&gt;</code>" in html and "a&lt;br/&gt;b" in html


def test_a_confirmation_card_of_a_plain_surface_reads_field_by_field() -> None:
    from src.domains.agents.drafts.card_html import CardSurface
    from src.domains.agents.drafts.models import Draft, DraftType
    from src.domains.agents.drafts.preview_renderer import render_confirmation_card

    draft = Draft(
        type=DraftType.EMAIL,
        content={
            "to": "paul@example.com",
            "subject": "Réunion <lundi> *urgent*",
            "body": "Bonjour Paul,\nOn se voit lundi ?\n\nÀ bientôt",
        },
    )
    card = render_confirmation_card(draft, "fr", "Europe/Paris", surface=CardSurface.PLAIN)

    html, text = email_bodies(f"{card}\n\n---\n\nEnvoyer ce message ?", footer=None)

    shown = _visible(html)
    # What will be sent is shown as itself: no mark of a value is drawn or lost.
    assert "paul@example.com" in shown and "Réunion <lundi> *urgent*" in shown
    assert "Réunion <lundi> *urgent*" in text
    # A field is an entry of the card's list, and the body keeps the lines it will be sent with.
    assert re.search(r"<li>[^<]*<strong>[^<]+</strong>[^<]*paul@example\.com</li>", html)
    assert "Bonjour Paul,\nOn se voit lundi ?" in shown
    assert shown.rstrip().endswith("Envoyer ce message ?") and "<hr" in html


def test_the_footer_closes_both_bodies_as_text() -> None:
    footer = "Coût : 0,01 € <b>non</b>"

    html, text = email_bodies("Bonjour.", footer=footer)

    assert html.index("Bonjour.") < html.index("<hr") < html.index("Coût")
    # LIA's own sentence, written as text: never as markup.
    assert "&lt;b&gt;non&lt;/b&gt;" in html
    assert text.endswith(footer) and text.index("Bonjour.") < text.index(footer)


def test_the_text_footer_stands_under_the_signature_separator() -> None:
    from src.domains.connectors.clients.normalizers.reply_trimming import without_signature

    _, text = email_bodies("Le lait est ajouté.\n\nAutre chose ?", footer="Coût : 0,01 €")

    # RFC 3676 §4.3: two dashes and a space, alone on their line.
    assert text == "Le lait est ajouté.\n\nAutre chose ?\n\n-- \nCoût : 0,01 €"
    # Whoever quotes LIA's own e-mail quotes its words, never its bookkeeping.
    assert without_signature(text) == "Le lait est ajouté.\n\nAutre chose ?"


def test_a_footer_alone_is_still_a_footer() -> None:
    assert email_bodies("", footer="Coût : 0,01 €")[1] == "-- \nCoût : 0,01 €"


def _render(markdown: str) -> tuple[str, str]:
    return email_bodies(markdown, footer=None)


def _costs_its_length(mark: str, repeats: int) -> None:
    """Refuse a rendering whose cost grows faster than the hostile run it reads.

    Judged on the RATIO between a run and four times it (``tests.support.cpu_growth``),
    never on seconds: under the parallel suite a second of budget was passed by a render
    that takes a sixth of it (measured 2026-12-24), and a ratio meets the same load on
    both sizes. With the bound on what is rendered at all, a linear cost is a bounded one.
    """
    growth = measure_growth(_render, mark * repeats, mark * (4 * repeats))

    assert growth.linear, f"{mark!r}: {growth.describe()}"


def test_a_long_run_of_unclosed_break_tags_costs_its_length() -> None:
    # Both sizes under the bound on what is rendered: the rule that reads the tags runs.
    assert len("<br   ") * 4 * 3_000 < markdown_email._RENDER_MAX_CHARS
    _costs_its_length("<br   ", 3_000)

    html, _ = _render("<br   " * 3_000)
    assert "&lt;br" in html


def test_without_a_footer_nothing_is_added() -> None:
    html, text = email_bodies("Bonjour.", footer=None)

    assert "<hr" not in html
    assert text == "Bonjour."


def test_an_answer_the_renderer_fails_on_leaves_as_its_words(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broken(_: str) -> str:
        raise RuntimeError("renderer")

    monkeypatch.setattr(markdown_email, "_rendered", broken)

    html, text = email_bodies("Un **mot** <b>", footer="pied")

    # The answer is never lost to its layout: its words leave, escaped.
    assert "Un **mot** &lt;b&gt;" in html and "<strong>" not in html
    assert "pied" in html and text.endswith("pied")


@pytest.mark.parametrize("opener", ["&", "<", "~", "*", "[", "`", "|", "> "])
def test_a_long_run_of_one_opening_mark_costs_its_length(opener: str) -> None:
    _costs_its_length(opener, 6_000)


def test_an_answer_past_the_bound_leaves_as_its_words() -> None:
    html, _ = _render("[" * (markdown_email._RENDER_MAX_CHARS + 1))

    assert "[[[" in html and set(_marks(html).tags) <= {"pre"}


def test_past_the_bound_the_cost_is_its_length_whatever_the_text(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Nothing is parsed past the bound; a small one keeps the measurement short.
    monkeypatch.setattr(markdown_email, "_RENDER_MAX_CHARS", 5_000)

    _costs_its_length("[", 5_001)


def test_an_empty_answer_is_an_empty_message() -> None:
    assert email_bodies("", footer=None) == ("", "")
