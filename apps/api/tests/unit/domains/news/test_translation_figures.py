"""A translation keeps the value of every figure, written as its own language writes it.

Measured in production on 2026-12-04: of 88 title translations paid for and then refused, every
one held a figure, and half an English thousands separator (« 10,000 »), against 0.2 % of the
accepted ones: the model wrote « 10 000 » and « 1,5 », as French does, and the rule compared
spellings. The rule now compares values.

Measured again on 2026-12-24: the first whole articles of a Japanese source were paid for three
times and refused three times. Their first batches replayed, 30 of the 193 blocks failed the
one-for-one pairing, and each of the 30 was a faithful translation: a language writes a small
number, a rank or a month in words where another writes a digit, and counts in other units
(« 3万 », « 70亿 », « 9 p.m. »). A figure is in doubt when its value seems to have changed, or
when a precise one vanished or appeared.
"""

from time import perf_counter

import pytest

from src.domains.news.translation.figures import FigureValue, figure_in_doubt, figures
from tests.support.cpu_growth import CEILING_SECONDS, measure_growth

pytestmark = pytest.mark.unit

#: The two spaces French typography puts in a figure, written by their code points.
NO_BREAK = chr(0x00A0)
NARROW = chr(0x202F)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("1.5", [{("1", "5")}]),
        ("1,5", [{("1", "5")}]),
        ("10,000", [{("10000", ""), ("10", "")}]),
        ("10 000", [{("10000", "")}]),
        ("10" + NARROW + "000", [{("10000", "")}]),
        ("10" + NO_BREAK + "000", [{("10000", "")}]),
        ("1'000'000", [{("1000000", "")}]),
        ("1.234.567", [{("1234567", "")}]),
        ("1.234,5", [{("1234", "5")}]),
        ("1,234.56", [{("1234", "56")}]),
        ("0.50", [{("0", "5")}]),
        ("04", [{("4", "")}]),
        ("１２", [{("12", "")}]),
        ("GPT-4.5", [{("4", "5")}]),
        ("2020-2021", [{("2020", "")}, {("2021", "")}]),
        ("12/04/2026", [{("12", "")}, {("4", "")}, {("2026", "")}]),
        ("10:30", [{("10", "")}, {("30", "")}]),
        ("2025, 2026", [{("2025", "")}, {("2026", "")}]),
        ("Top 10 2026", [{("10", "")}, {("2026", "")}]),
        # Spaces group thousands only after one to three digits, never after a decimal.
        ("2020 150", [{("2020", "")}, {("150", "")}]),
        ("99.5 100.5", [{("99", "5")}, {("100", "5")}]),
        ("1 2345", [{("1", "")}, {("2345", "")}]),
        ("10 000,5", [{("10000", "5")}]),
        ("no figure", []),
    ],
)
def test_a_figure_is_read_as_the_values_it_may_stand_for(
    text: str, expected: list[set[tuple[str, str]]]
) -> None:
    assert [figure.values for figure in figures(text)] == [
        frozenset(readings) for readings in expected
    ]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # A myriad unit is part of the figure: its value is the only thing it stands for.
        ("3万", [{("30000", "")}]),
        ("３萬", [{("30000", "")}]),
        ("1.5万", [{("15000", "")}]),
        ("0.5億", [{("50000000", "")}]),
        ("5.29亿", [{("529000000", "")}]),
        ("1兆", [{("1000000000000", "")}]),
        ("5千人", [{("5000", "")}]),
        ("3千万", [{("30000000", "")}]),
        ("3万亿", [{("3000000000000", "")}]),
        ("1,234百万", [{("1234000000", "")}]),
        ("1 200万", [{("12000000", "")}]),
        # Terms of one figure, largest unit first, then what is left under the last unit.
        ("1億2000万", [{("120000000", "")}]),
        ("1兆2000億", [{("1200000000000", "")}]),
        ("3万5千", [{("35000", "")}]),
        ("1万2000", [{("12000", "")}]),
        # A second number under no smaller unit is another figure.
        ("3万、2026", [{("30000", "")}, {("2026", "")}]),
        ("3万20000", [{("30000", "")}, {("20000", "")}]),
        ("3万5億", [{("30000", "")}, {("500000000", "")}]),
    ],
)
def test_a_figure_counted_in_myriads_is_read_as_its_value(
    text: str, expected: list[set[tuple[str, str]]]
) -> None:
    assert [figure.values for figure in figures(text)] == [
        frozenset(readings) for readings in expected
    ]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # A scale word may be kept, abbreviated or expanded by the other language: both readings.
        ("7 milliards", [{("7", ""), ("7000000000", "")}]),
        ("2,5 Millionen", [{("2", "5"), ("2500000", "")}]),
        ("8 million users", [{("8", ""), ("8000000", "")}]),
        ("3 Mrd. Euro", [{("3", ""), ("3000000000", "")}]),
        ("30 mil personas", [{("30", ""), ("30000", "")}]),
        ("3 mil millones", [{("3", ""), ("3000000000", "")}]),
        ("30mila persone", [{("30", ""), ("30000", "")}]),
        ("2 billones", [{("2", ""), ("2000000000000", "")}]),
        ("30 mille euros", [{("30", ""), ("30000", "")}]),
        ("100K users", [{("100", ""), ("100000", "")}]),
        ("10k用户", [{("10", ""), ("10000", "")}]),
        ("£20m", [{("20", ""), ("20000000", "")}]),
        ("3 Md€", [{("3", ""), ("3000000000", "")}]),
        ("$3T", [{("3", ""), ("3000000000000", "")}]),
        ("a 30-billion-parameter model", [{("30", ""), ("30000000000", "")}]),
        ("3割", [{("3", ""), ("30", "")}]),
        # An English billion is a thousand millions; the plural is the long scale's.
        ("5 billion", [{("5", ""), ("5000000000", "")}]),
        ("5 billions", [{("5", ""), ("5000000000000", "")}]),
        # A word that only begins like a scale is none.
        ("3 millimètres", [{("3", "")}]),
        ("5 miles", [{("5", "")}]),
        ("3 milieux", [{("3", "")}]),
        ("30 km", [{("30", "")}]),
    ],
)
def test_a_figure_before_a_scale_word_also_reads_as_the_scaled_value(
    text: str, expected: list[set[tuple[str, str]]]
) -> None:
    assert [figure.values for figure in figures(text)] == [
        frozenset(readings) for readings in expected
    ]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("9 p.m.", [{("9", ""), ("21", "")}]),
        ("9pm", [{("9", ""), ("21", "")}]),
        ("9 p. m.", [{("9", ""), ("21", "")}]),
        ("9:30 PM", [{("9", ""), ("21", "")}, {("30", "")}]),
        ("午後3時", [{("3", ""), ("15", "")}]),
        ("下午3点", [{("3", ""), ("15", "")}]),
        ("晚上8点", [{("8", ""), ("20", "")}]),
        # Noon is twelve on both clocks; a morning hour reads one way.
        ("12 p.m.", [{("12", "")}]),
        ("9 a.m.", [{("9", "")}]),
        ("9 pmol", [{("9", "")}]),
    ],
)
def test_an_afternoon_hour_also_reads_on_the_other_clock(
    text: str, expected: list[set[tuple[str, str]]]
) -> None:
    assert [figure.values for figure in figures(text)] == [
        frozenset(readings) for readings in expected
    ]


@pytest.mark.parametrize(
    ("source", "translation"),
    [
        # What the rule of 2026-12-05 already admitted: a value written as another language does.
        ("10,000 units, up 1.5%", "10 000 unités, en hausse de 1,5 %"),
        ("10,000 units, up 1.5%", f"10{NARROW}000 unités, en hausse de 1,5{NARROW}%"),
        ("10,000 units, up 1.5%", "10.000 Einheiten, ein Plus von 1,5 %"),
        ("1,500 jobs", "1500 emplois"),
        ("$2.5bn", "2,5 milliards de dollars"),
        ("on 12/04/2026", "le 04/12/2026"),
        ("from 2020-2021", "de 2020 à 2021"),
        ("GPT-4.5", "GPT-4,5"),
        ("0.50%", "0,5 %"),
        ("1 234,5", "1,234.5"),
        # A small whole number, a rank or a month, written in words by one side.
        (
            "3次元の画像を2週間で処理した",
            "Les images tridimensionnelles ont été traitées en deux semaines.",
        ),
        ("2026年11月29日から開催される", "Il se tiendra à partir du 29 novembre 2026."),
        ("Le 3 octobre 1980", "1980年10月3日"),
        ("ほぼ1対1に対応する", "Cela correspond presque un pour un."),
        ("1から作る", "partir de zéro"),
        ("第3位に入った", "Il a pris la troisième place."),
        ("au terme de six mois", "after 6 months"),
        ("12か月で完了した", "Terminé en douze mois."),
        # Counted in another unit.
        ("7 milliards d'euros", "70亿欧元"),
        ("529 millions de clients", "5.29亿客户"),
        ("8 million users", "800万用户"),
        ("1万2000円", "12 000 yens"),
        ("3億円", "300 millions de yens"),
        ("1億2000万人", "120 millions de personnes"),
        ("売上高は1,234百万円", "un chiffre d'affaires de 1 234 millions de yens"),
        ("3万亿元", "3 000 milliards de yuans"),
        ("3 mil millones de euros", "30亿欧元"),
        ("売上は3割減", "des ventes en baisse de 30 %"),
        ("100K users", "100 000 utilisateurs"),
        ("between 2 and 3 million people", "entre 2 et 3 millions de personnes"),
        ("0 million", "0 million"),
        ("$20M in funding", "20 millions de dollars de financement"),
        ("$20M in funding", "2000万美元融资"),
        ("a 30-billion-parameter model", "300亿参数的模型"),
        # The letter after a figure may be a unit: the number as written still meets it.
        ("a 5K run", "une course de 5 km"),
        ("the 100 m sprint", "le 100 mètres"),
        ("a 4K screen", "un écran 4K"),
        # A small count of thousands, millions or billions, written in words by one side.
        # The first is a title production still refused on 2026-12-24.
        (
            "an open 30-billion-parameter model trained on nearly 1 million coding tasks",
            "un modèle ouvert de 30 milliards de paramètres entraîné sur près d'un million de tâches",
        ),
        ("2 million people", "deux millions de personnes"),
        ("one million users", "1 million d'utilisateurs"),
        ("a billion users", "10亿用户"),
        ("100万人が参加した", "Un million de personnes ont participé."),
        ("1万人が参加した", "Dix mille personnes ont participé."),
        ("3千人が参加した", "Trois mille personnes ont participé."),
        # Read on the other clock.
        ("from 9 p.m. to 4 a.m.", "de 21 h à 4 h"),
        ("午後3時に開始", "début à 15 h"),
        ("à 21 h", "at 9 p.m."),
        # An afternoon hour stays the small number it was written as: words may say it.
        ("The doors open at 9 p.m. on Friday.", "Les portes ouvrent vendredi dans la soirée."),
    ],
)
def test_a_value_written_as_another_language_writes_it_leaves_no_doubt(
    source: str, translation: str
) -> None:
    assert not figure_in_doubt(source, translation)


@pytest.mark.parametrize(
    ("source", "translation"),
    [
        # A value that changed: something is left unpaired on both sides.
        ("up 1.5%", "en hausse de 15 %"),
        ("0.5 point", "5 points"),
        ("10,000 units", "100 000 unités"),
        ("in 2026", "en 2025"),
        ("5 and 7", "5 et 5"),
        ("3 morts", "5 morts"),
        # The classic slip between myriads and thousands.
        ("3万人", "3 millions de personnes"),
        ("3万人", "3 000 personnes"),
        ("3億円", "30 millions de yens"),
        ("8 million users", "80万用户"),
        # The same digits under another scale, the false friends first.
        ("a $5 billion deal", "un contrat de 5 billions de dollars"),
        ("a $5 billion deal", "un acuerdo de 5 billones de dólares"),
        ("a $7 billion deal", "un contrat de 7 millions de dollars"),
        ("7 milliards d'euros", "7 Millionen Euro"),
        ("300 million people", "300 milliards de personnes"),
        # A precise figure that vanished, or that the source never stated in figures.
        ("10,000 units", "des milliers d'unités"),
        ("30 billion parameters", "des milliards de paramètres"),
        ("2.5 million people", "plusieurs millions de personnes"),
        ("3万人が参加した", "Des dizaines de milliers de personnes ont participé."),
        ("48 heures de grève", "une longue grève"),
        ("une longue grève", "48小时罢工"),
        ("13か月で完了した", "Terminé en treize mois."),
        ("1.5倍になった", "Cela a augmenté de moitié."),
    ],
)
def test_a_figure_whose_value_changed_or_a_precise_one_that_vanished_is_in_doubt(
    source: str, translation: str
) -> None:
    assert figure_in_doubt(source, translation)


@pytest.mark.parametrize(
    ("source", "translation", "doubt"),
    [
        # Two figures compete for one: the precise one is the one that went missing.
        ("10 jours pour 10,000 unités", "10 jours pour des milliers d'unités", True),
        ("10,000 unités en 10 jours", "des milliers d'unités en 10 jours", True),
        # A scaled figure is paired with its like before a bare number takes its place.
        ("7 milliards d'euros pour 7 pays", "7 milliards d'euros pour sept pays", False),
        ("7 pays reçoivent 7 milliards d'euros", "Sept pays reçoivent 7 milliards d'euros", False),
        ("7 pays reçoivent 7 milliards d'euros", "七个国家获得70亿欧元", False),
        ("70亿欧元分给7个国家", "7 milliards d'euros pour sept pays", False),
        # A precise value finds its like before a small number that also reads that way.
        ("9 personnes arrivent à 21 h", "Nine people arrive at 9 p.m.", False),
        (
            "7 pays reçoivent 7 000 000 000 d'euros",
            "Sept pays reçoivent 7 milliards d'euros",
            False,
        ),
    ],
)
def test_the_verdict_does_not_depend_on_the_order_of_the_figures(
    source: str, translation: str, doubt: bool
) -> None:
    assert figure_in_doubt(source, translation) is doubt


@pytest.mark.parametrize(
    ("source", "translation", "doubt"),
    [
        # « 1,500 » reads 1500 or 1.5: whichever it was paired on, it gives it up when needed.
        ("1,500; 1,500; 1500; 1.5", "1500; 1500; 1,5; 1,5", False),
        # What it gave up is no longer its own to give: a 1500 and a 1.5 stay alone. Said both
        # ways round, because which reading is tried first changes with the interpreter's seed.
        ("1,500; 1500; 1500", "1500; 1,5; 1,5", True),
        ("1,500; 1.5; 1.5", "1,5; 1500; 1500", True),
    ],
)
def test_a_figure_that_reads_two_ways_leaves_the_reading_another_one_needs(
    source: str, translation: str, doubt: bool
) -> None:
    assert figure_in_doubt(source, translation) is doubt


def test_a_long_text_full_of_figures_pairs_them_without_recursion_or_delay() -> None:
    """A whole article's chunk may hold hundreds of figures, reordered by the translation.

    The pairing is breadth first, without recursion: a recursive one could exceed the
    interpreter's depth on such a chunk, and the translation would never be published.
    """
    count = 1_000
    source = "; ".join(f"{index}.5" for index in range(count))
    translation = "; ".join(f"{index},5" for index in reversed(range(count)))

    started = perf_counter()
    assert not figure_in_doubt(source, translation)
    assert figure_in_doubt(source, translation.replace("999,5", "999,6"))
    assert perf_counter() - started < 2.0


@pytest.mark.parametrize(
    ("source", "translation"),
    [
        ("1 ", "1 1 "),
        ("7 milliards ", "70亿 70亿 "),
        ("1,500 ", "1.500 1.500 "),
        ("10,000 10 ", "10k 10k 10k "),
        ("3万 ", "30 000; 30 000; "),
    ],
)
def test_a_figure_repeated_without_end_costs_no_more_than_its_length(
    source: str, translation: str
) -> None:
    """A model that loops writes one figure over and over, and a table repeats its zeros.

    Measured on 2026-12-25: 400 figures against twice as many took 4.7 s, eight times more at
    each doubling, on the loop that also serves the conversations: each figure left without a
    pair searched every pair again.
    """
    small, large = ((source * size, translation * size) for size in (100, 400))

    growth = measure_growth(lambda texts: figure_in_doubt(*texts), small, large)

    assert growth.elapsed < CEILING_SECONDS, growth.describe()
    assert growth.linear, growth.describe()


@pytest.mark.parametrize(
    ("text", "value"),
    [
        # The longest unit a language writes: a thousand billion billions, said of computers.
        ("每秒10万亿亿次", ("1" + "0" * 21, "")),
        # A run of units is noise, never a power of ten as long as the text.
        ("3" + "兆" * 5_000, ("3" + "0" * 36, "")),
    ],
)
def test_a_myriad_unit_is_as_long_as_a_language_writes_it(text: str, value: FigureValue) -> None:
    assert [figure.values for figure in figures(text)] == [frozenset({value})]
