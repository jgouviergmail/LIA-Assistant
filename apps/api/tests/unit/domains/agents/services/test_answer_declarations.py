"""Every declaration an answer appends is read and removed, whatever its envelope.

Measured 2026-12-11 and 2026-12-13 (dev, exchange history and Loki): the response
model wrote its psyche self-report three times in an envelope no cleaner knew —
``psyche_eval valence="…" …/>`` with its « < » lost, twice, then a JSON object
``{"valence":0.0,"arousal":0.3,…}`` — and the person read it under the answer, in
the stored message and in the exchange history. Replaying the real cleaners found
three more: a « / » in a value left the tag in the stored answer while the stream
removed it, a self-report missing its « / » swallowed the tone tag after it, and
``<psyche_eval>{…}</psyche_eval>`` leaked on both sides.

ADR-253 already said it: a malformed marker is cleaned anyway — the annotation is
lost, never the answer. These tests hold it whatever part of the marker the model
garbled, for every declaration, and they hold the other half just as hard: a line
is read as a declaration only when it is NOTHING else, so a JSON a person asked
for, a sentence about valence or a code block is never touched.
"""

from __future__ import annotations

import random

import pytest

from src.core.constants import ANSWER_DECLARATION_LINE_MAX_CHARS
from src.domains.agents.expressivity.annotation import TONE_TAG_NAME
from src.domains.agents.services.answer_declarations import (
    ANSWER_DECLARATIONS,
    LineProbe,
    LineVerdict,
    declared_attributes,
    read_declaration_line,
    split_declarations,
    suspected_declarations,
)
from src.domains.agents.services.nothing_new import NOTHING_NEW_TAG_NAME
from src.domains.psyche.constants import PSYCHE_EVAL_TAG_NAME

pytestmark = pytest.mark.unit

ANSWER = '<div class="lia-response">\n<p>Deux diffusions tardives.</p>\n</div>'
TONE = '<lia_tone register="careful" intensity="0.3" accent="none"/>'

#: The three self-reports the person read, as the model wrote them.
MEASURED_NO_OPENING_1 = (
    'psyche_eval valence="0.7" arousal="0.4" dominance="0.0" '
    'emotions="enthusiasm:0.5,amusement:0.3" quality="0.9"/>'
)
MEASURED_NO_OPENING_2 = (
    'psyche_eval valence="0.0" arousal="0.3" dominance="-0.4" '
    'emotions="resolve:0.3,concern:0.2" quality="0.6"/>'
)
MEASURED_JSON = '{"valence":0.0,"arousal":0.3,"dominance":-0.4,"emotions":"serenity:0.3"}'


def _psyche(content: str) -> dict[str, str] | None:
    _, readings = split_declarations(content)
    attributes = declared_attributes(readings, PSYCHE_EVAL_TAG_NAME)
    return None if attributes is None else dict(attributes)


def _tone(content: str) -> dict[str, str] | None:
    _, readings = split_declarations(content)
    attributes = declared_attributes(readings, TONE_TAG_NAME)
    return None if attributes is None else dict(attributes)


def _cleaned(content: str) -> str:
    return split_declarations(content)[0]


class TestTheEnvelopesThePersonRead:
    """The three measured self-reports leave the answer, and their values are read."""

    @pytest.mark.parametrize(
        ("declaration", "valence"),
        [(MEASURED_NO_OPENING_1, "0.7"), (MEASURED_NO_OPENING_2, "0.0"), (MEASURED_JSON, "0.0")],
        ids=["2026-12-11-12h47", "2026-12-11-21h25", "2026-12-13-18h59"],
    )
    def test_the_self_report_leaves_and_is_read(self, declaration: str, valence: str) -> None:
        content = f"{ANSWER}\n\n{declaration}\n{TONE}"

        assert _cleaned(content) == ANSWER
        psyche = _psyche(content)
        assert psyche is not None and psyche["valence"] == valence
        tone = _tone(content)
        assert tone is not None and tone["register"] == "careful"

    def test_the_json_values_are_read_as_attributes(self) -> None:
        psyche = _psyche(f"{ANSWER}\n{MEASURED_JSON}")

        assert psyche == {
            "valence": "0.0",
            "arousal": "0.3",
            "dominance": "-0.4",
            "emotions": "serenity:0.3",
        }

    def test_the_repair_is_named(self) -> None:
        _, readings = split_declarations(f"{ANSWER}\n{MEASURED_JSON}\n{TONE}")

        forms = {reading.name: reading.form for reading in readings}
        assert forms == {PSYCHE_EVAL_TAG_NAME: "object", TONE_TAG_NAME: "canonical"}


class TestACanonicalTagIsTheSpanTheStreamRemoves:
    """From its opening to its first « > », or to the end when none comes."""

    def test_a_well_formed_tag_of_each_declaration_leaves_and_is_read(self) -> None:
        content = (
            f'{ANSWER}\n<psyche_eval valence="0.1" quality="0.8"/>\n{TONE}\n<lia_nothing_new/>'
        )
        cleaned, readings = split_declarations(content)

        assert cleaned == ANSWER
        assert [reading.name for reading in readings] == [
            PSYCHE_EVAL_TAG_NAME,
            TONE_TAG_NAME,
            NOTHING_NEW_TAG_NAME,
        ]
        assert all(reading.form == "canonical" and reading.closed for reading in readings)

    def test_a_slash_inside_a_value_no_longer_keeps_the_tag(self) -> None:
        """Measured on the real cleaners: the stream removed it, the stored answer kept it."""
        content = f'{ANSWER}\n<psyche_eval valence="0.2" quality="0.8/1"/>\n{TONE}'

        assert _cleaned(content) == ANSWER
        assert _psyche(content) == {"valence": "0.2", "quality": "0.8/1"}

    def test_a_tag_missing_its_slash_never_swallows_the_next_one(self) -> None:
        """Measured on the real cleaners: the tone tag went with it, and the face with it."""
        content = f'{ANSWER}\n<psyche_eval valence="0.2" quality="0.8">\n{TONE}'

        assert _cleaned(content) == ANSWER
        assert _psyche(content) == {"valence": "0.2", "quality": "0.8"}
        assert _tone(content) == {"register": "careful", "intensity": "0.3", "accent": "none"}

    def test_a_tag_never_closed_is_swept_to_the_end_and_read_by_nobody(self) -> None:
        content = 'Fin.\n<lia_tone register="warm'

        cleaned, readings = split_declarations(content)

        assert cleaned == "Fin."
        assert [reading.closed for reading in readings] == [False]
        assert declared_attributes(readings, TONE_TAG_NAME) is None

    def test_the_last_tag_is_the_declaration_and_every_one_leaves(self) -> None:
        content = (
            'Le marqueur ressemble à ceci : <lia_tone register="celebratory"/> voilà.\n'
            '<lia_tone register="factual" intensity="0.3"/>'
        )

        assert _tone(content) == {"register": "factual", "intensity": "0.3"}
        assert "lia_tone" not in _cleaned(content)
        assert "voilà." in _cleaned(content)

    def test_a_tag_is_recognised_in_any_case(self) -> None:
        assert _tone('Ok.\n<LIA_TONE register="weary"/>') == {"register": "weary"}

    def test_a_tag_without_attributes_is_read_empty(self) -> None:
        assert _psyche("Réponse.\n<psyche_eval />") == {}


class TestAGarbledEnvelopeIsRepairedForEveryDeclaration:
    """The generic half: a line made of one declaration's name or vocabulary alone."""

    @pytest.mark.parametrize(
        ("declaration", "expected"),
        [
            (
                'lia_tone register="careful" intensity="0.3" accent="none"/>',
                {"register": "careful"},
            ),
            ('<lia-tone register="warm"/>', {"register": "warm"}),
            ('[lia_tone register="warm" accent="nod"]', {"register": "warm", "accent": "nod"}),
            ('{"register": "warm", "intensity": 0.4}', {"register": "warm", "intensity": "0.4"}),
        ],
        ids=["no-opening", "hyphenated-name", "brackets", "json"],
    )
    def test_a_tone_declaration_in_any_envelope(
        self, declaration: str, expected: dict[str, str]
    ) -> None:
        content = f"{ANSWER}\n{declaration}"
        tone = _tone(content)

        assert _cleaned(content) == ANSWER
        assert tone is not None and expected.items() <= tone.items()

    @pytest.mark.parametrize(
        ("declaration", "expected"),
        [
            ('<psyche_eval>{"valence":0.0,"arousal":0.3}</psyche_eval>', {"valence": "0.0"}),
            ('{"psyche_eval": {"valence": 0.1, "arousal": 0.2}}', {"valence": "0.1"}),
            ("valence: 0.2, arousal: 0.1, dominance: -0.3", {"dominance": "-0.3"}),
            ("{'valence': 0.2, 'arousal': 0.1}", {"arousal": "0.1"}),
            (
                '{"valence":0.1,"arousal":0.2,"emotions":{"serenity":0.3,"relief":0.2}}',
                {"emotions": "serenity:0.3,relief:0.2"},
            ),
            (
                '{"valence":0.1,"arousal":0.2,"emotions":[["serenity",0.3]]}',
                {"emotions": "serenity:0.3"},
            ),
            ("psyche_eval: valence=0.4 quality=0.7", {"quality": "0.7"}),
        ],
        ids=[
            "paired-around-json",
            "wrapped-json",
            "colon-pairs",
            "single-quoted",
            "emotions-object",
            "emotions-pairs",
            "named-bare-pairs",
        ],
    )
    def test_a_self_report_in_any_envelope(
        self, declaration: str, expected: dict[str, str]
    ) -> None:
        content = f"{ANSWER}\n{declaration}\n{TONE}"
        psyche = _psyche(content)

        assert _cleaned(content) == ANSWER
        assert psyche is not None and expected.items() <= psyche.items()

    def test_a_declaration_glued_to_the_closing_container_keeps_the_container(self) -> None:
        content = f'<div class="lia-response">\n<p>Ok.</p>\n</div>{MEASURED_JSON}\n{TONE}'

        assert _cleaned(content) == '<div class="lia-response">\n<p>Ok.</p>\n</div>'
        assert _psyche(content) is not None

    def test_the_order_of_the_declarations_is_free(self) -> None:
        content = f"{ANSWER}\n{TONE}\n\n{MEASURED_JSON}"

        assert _cleaned(content) == ANSWER
        assert _psyche(content) is not None and _tone(content) is not None

    def test_a_name_alone_on_the_last_line_leaves(self) -> None:
        """« nothing new » has no attribute: its name is the whole declaration."""
        content = "Rien de neuf ce matin.\nlia_nothing_new"
        cleaned, readings = split_declarations(content)

        assert cleaned == "Rien de neuf ce matin."
        assert [(reading.name, reading.form) for reading in readings] == [
            (NOTHING_NEW_TAG_NAME, "bare")
        ]

    def test_garbled_and_canonical_readings_keep_their_order(self) -> None:
        """A quoted canonical tag above, a garbled declaration at the end: the
        declaration the model meant is the LAST one, whatever its envelope."""
        content = (
            'Exemple : <lia_tone register="celebratory"/> fin de l\'exemple.\n'
            'lia_tone register="factual"/>'
        )

        assert _tone(content) == {"register": "factual"}


class TestProseIsNeverTouched:
    """A sweep that eats prose is worse than one that misses a tag."""

    @pytest.mark.parametrize(
        "content",
        [
            'Voici le JSON demandé :\n```json\n{"valence": 0.6, "arousal": 0.4}\n```',
            '<pre><code>{"valence": 0.6, "arousal": 0.4}</code></pre>',
            f"{ANSWER}\n{MEASURED_JSON}\nBonne soirée !",
            f"{ANSWER}\nRegister: your account is ready.",
            f"{ANSWER}\nvalence: la valeur émotionnelle d'un mot, arousal: son énergie",
            f"{ANSWER}\nAccent : grave",
            f"{ANSWER}\nIntensity matters.",
            f'{ANSWER}\n{{"valence": 0.2}}',
            f'{ANSWER}\n{{"valence": 0.2, "colour": "blue"}}',
            f'{ANSWER}\n{{"valence": 0.2, "register": "warm"}}',
            f"{ANSWER}\nLe marqueur psyche_eval décrit l'état du moment.",
            f"{ANSWER}\nlia_tone est le marqueur du ton.",
            f"{ANSWER}\n<p>Une valence de 0,2 et un arousal de 0,1.</p>",
            "  Une réponse ordinaire, avec ses espaces.  ",
            "",
        ],
        ids=[
            "markdown-code-block",
            "html-code-block",
            "followed-by-prose",
            "register-prose",
            "valence-prose",
            "accent-prose",
            "intensity-prose",
            "a-single-key",
            "an-unknown-key",
            "two-vocabularies",
            "the-name-in-a-sentence",
            "the-name-opening-a-sentence",
            "a-paragraph",
            "untouched-whitespace",
            "empty",
        ],
    )
    def test_the_text_is_left_as_written(self, content: str) -> None:
        cleaned, readings = split_declarations(content)

        assert cleaned == content
        assert readings == ()

    def test_a_line_longer_than_the_bound_is_prose(self) -> None:
        long_value = "x" * ANSWER_DECLARATION_LINE_MAX_CHARS
        content = f'{ANSWER}\n{{"valence": 0.1, "emotions": "{long_value}"}}'

        assert _cleaned(content) == content

    def test_any_text_is_read_without_raising_and_never_grows(self) -> None:
        """The cleaner sits on every answer: no input may make it raise."""
        alphabet = "<>/{}[]\"':=,. \n\tvalencearousalpsyche_evallia_tone0123456789-é"
        generator = random.Random(20261213)
        for _ in range(2000):
            text = "".join(generator.choice(alphabet) for _ in range(generator.randint(0, 120)))
            cleaned, _ = split_declarations(text)
            assert len(cleaned) <= len(text)


class TestTheStreamAndTheStoredAnswerReadALineAlike:
    """The token stream decides from a line's start; the stored answer from the
    whole line. A line the stored answer removes must never have been released by
    the stream: no prefix of it may read as prose."""

    ACCEPTED = [
        MEASURED_NO_OPENING_1,
        MEASURED_JSON,
        'lia_tone register="careful"/>',
        '<lia-tone register="warm"/>',
        '[lia_tone register="warm"]',
        '{"psyche_eval": {"valence": 0.1, "arousal": 0.2}}',
        "valence: 0.2, arousal: 0.1",
        "psyche_eval: valence=0.4 quality=0.7",
        "lia_nothing_new",
        f"</ul></div>{MEASURED_JSON}",
        f"   {MEASURED_JSON}",
    ]

    @pytest.mark.parametrize("line", ACCEPTED)
    def test_every_prefix_of_an_accepted_line_holds(self, line: str) -> None:
        assert read_declaration_line(line) is not None
        for end in range(len(line) + 1):
            probe = LineProbe()
            assert probe.feed(line[:end]) is not LineVerdict.PROSE, (line, end)

    @pytest.mark.parametrize(
        "line",
        ["Bonjour à tous.", "a < b", "<p>Texte</p>", "Register your account", "- valence: 0.2"],
    )
    def test_prose_is_released_as_soon_as_its_first_word_is_read(self, line: str) -> None:
        probe = LineProbe()
        verdict = probe.feed(line)

        assert verdict is LineVerdict.PROSE or probe.finish() is LineVerdict.PROSE
        assert read_declaration_line(line) is None

    def test_a_line_fed_in_pieces_reads_as_the_whole(self) -> None:
        for line in self.ACCEPTED:
            probe = LineProbe()
            verdicts = [probe.feed(character) for character in line]
            assert LineVerdict.CANDIDATE in verdicts or probe.finish() is LineVerdict.CANDIDATE


class TestALeftoverIsSaid:
    """What the reader would still read is logged, never removed."""

    @pytest.mark.parametrize(
        "content",
        [
            '<div class="lia-response">\n<p>Ok.</p>\n{"valence":0.1,"arousal":0.2}\n</div>',
            f'<div class="lia-response"><p>Ok.</p></div>{MEASURED_JSON}',
        ],
        ids=["inside-the-container", "end-of-a-line-the-answer-opens"],
    )
    def test_a_self_report_left_in_place_is_suspected(self, content: str) -> None:
        """A line that opens with the answer's own markup is the answer's: its end is
        never removed — that would risk a person's text — and it is said instead."""
        assert _cleaned(content) == content
        assert suspected_declarations(content) == (PSYCHE_EVAL_TAG_NAME,)

    def test_an_ordinary_answer_is_not_suspected(self) -> None:
        assert suspected_declarations(ANSWER) == ()


def test_every_declaration_has_a_distinct_name_and_its_own_opening() -> None:
    names = [declaration.name for declaration in ANSWER_DECLARATIONS]

    assert len(set(names)) == len(names)
    assert all(declaration.marker == f"<{declaration.name}" for declaration in ANSWER_DECLARATIONS)
