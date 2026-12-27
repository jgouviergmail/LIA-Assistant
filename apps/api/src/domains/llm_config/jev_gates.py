"""Every JEV threshold, declared once with its default, bounds and what it judges (ADR-374).

A gate is where a consumer turns a native answer into a decision. Its threshold used to
be a constant in seven modules, invisible from the screen and from the statistics; it is
now declared here and resolved per operation (``jev_settings.resolve_thresholds``), so an
administrator can move it within its bounds and read the distribution it cuts.

What a gate judges is declared too: the question keys it reads and the choices that can
conclude through it. An abstention (« none », « other », « uncertain ») concludes nothing
at any threshold, so it is no judgement of that gate. The scores are compared exactly:
``p >= 1 - margin`` in floating point refused p = 0.82 against a 0.18 margin.

No default changes here without a paid requalification, and a threshold holds for the
model version it was read on. Every gate was read again on jev-1.16.0 on 2026-12-18 —
its shipped question, its own corpora, five draws, beside the same states on jev-1.14.0
(``scripts/jev_practices/requalify.py``): seven moved, each comment saying why; the
others kept their value, none concluding wrongly at it but the news categories, whose
comment says what no margin removes. Read on jev-1.14.0 on the same corpora, the seven
moved values take no wrong decision either — a slot left on that version concludes less,
never wrongly — but for the pin, said in its comment.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal
from enum import StrEnum
from types import MappingProxyType

from src.domains.llm_config.jev_registry import JevUsage
from src.infrastructure.llm.typesafe_client import (
    ChoiceAnswer,
    NoulAnswer,
    ScoreAnswer,
    choice_confidence,
)


class GateKind(StrEnum):
    """What a gate's score is."""

    #: The provider's confidence of the chosen option (a concentration, not a truth).
    CHOICE_CONFIDENCE = "choice_confidence"
    #: The provider's confidence bounded by the recomputed concentration (classification).
    CHOICE_CONCENTRATION = "choice_concentration"
    #: A Noul decided when its probability is within the margin of 0 or of 1.
    MARGIN = "margin"
    #: A Noul whose condition holds once its probability reaches the threshold: the one
    #: kind that moves from « always » (0) to « only when certain » (1).
    PROBABILITY = "probability"


class GateScope(StrEnum):
    """Whether one answer decides alone, or every answer of the call must pass."""

    EACH = "each"
    ALL = "all"


@dataclass(frozen=True)
class JevGate:
    """One threshold of one usage.

    Attributes:
        key: The gate's name within its usage (``settings`` JSON key).
        kind: What the score is.
        default: The shipped, qualified value.
        minimum: Lowest value the screen accepts.
        maximum: Highest value the screen accepts.
        scope: ``EACH`` answer alone, or ``ALL`` answers of the call.
        questions: Regular expression of the question keys this gate judges.
        only: When set, the only choices that conclude through this gate.
        excluded: Choices that never conclude through this gate (abstentions).
        compared: Whether an answer of this gate that was not applied is compared with
            what the existing processing then decided (``jev_fallback_agreement``). False
            where nothing decides the same thing in its place (an uncertain label shows
            no badge, an undecided engine property sends the turn to the loop) and where
            the existing rule already spoke before JEV was asked (a parameter's kind).
            What « the same decision » means is each consumer's to say, beside the answer
            it keeps: a fixed listing is compared with the TOOL the planner then called
            alone, never with its parameters, which may or may not narrow the listing.
    """

    key: str
    kind: GateKind
    default: Decimal
    minimum: Decimal
    maximum: Decimal
    scope: GateScope
    questions: str
    only: frozenset[str] = field(default_factory=frozenset)
    excluded: frozenset[str] = field(default_factory=frozenset)
    compared: bool = False

    def judges(self, question_key: str, choice: str | None) -> bool:
        """Whether this gate judges the answer to ``question_key`` that chose ``choice``."""
        if re.fullmatch(self.questions, question_key) is None:
            return False
        if choice is None:
            return True
        if self.only and choice not in self.only:
            return False
        return choice not in self.excluded


_UNIT = Decimal("1.00")
_CONFIDENCE_FLOOR = Decimal("0.50")
#: A threshold is set at the hundredth: JEV reports its probabilities at that precision.
THRESHOLD_EXPONENT = -2
#: A judgement lands in one of these buckets, one per hundredth of score (0..100).
JUDGEMENT_BUCKETS = 101
#: The highest bucket a margin's judgement reaches: a coin flip is 0.50 from certainty.
_MARGIN_BUCKET_MAX = 50
#: The kinds whose score is a Noul's probability; the others read a Choice's confidence.
_NOUL_KINDS = frozenset({GateKind.MARGIN, GateKind.PROBABILITY})
#: A Noul is about its condition's PRESENCE: below one half, it leans towards absence.
_PRESENCE_LEANING = 0.5
_ALERTS = frozenset({"phishing_scam", "critical"})


def _confidence(
    key: str,
    default: str,
    questions: str,
    *,
    scope: GateScope = GateScope.EACH,
    kind: GateKind = GateKind.CHOICE_CONFIDENCE,
    minimum: Decimal = _CONFIDENCE_FLOOR,
    only: frozenset[str] = frozenset(),
    excluded: frozenset[str] = frozenset(),
    compared: bool = False,
) -> JevGate:
    return JevGate(
        key, kind, Decimal(default), minimum, _UNIT, scope, questions, only, excluded, compared
    )


def _consultation_keys() -> tuple[JevGate, ...]:
    """The two keys a fixed listing is served through, the same for both selectors."""
    return (
        _confidence("path", "0.99", r"selection", excluded=frozenset({"other"}), compared=True),
        JevGate(
            "steering",
            GateKind.MARGIN,
            Decimal("0.30"),
            Decimal("0.05"),
            Decimal("0.50"),
            GateScope.EACH,
            r"steering",
        ),
    )


JEV_GATES: Mapping[JevUsage, tuple[JevGate, ...]] = MappingProxyType(
    {
        # No wrong template from 0.70 on jev-1.14.0; 0.80 and 0.85 tie at 17 of 19 where
        # 0.95 kept 9, so the stricter tie. A wrong template is reformattable (ADR-259).
        # Kept on jev-1.16.0 (2026-12-18): 85 right of 85, both expected abstentions on
        # every draw, no wrong template at any level.
        JevUsage.MEETING_TEMPLATE: (
            _confidence(
                "template", "0.85", r"selection", excluded=frozenset({"none"}), compared=True
            ),
        ),
        # A line is decided when p <= margin (supported) or p >= 1 - margin (flagged);
        # one undecided line hands the whole script back to the existing verifier.
        # On jev-1.16.0 (2026-12-18, 54 scripts, five draws) an unsupported line reads
        # 0.99 at the lowest and every held-out script is verified. One SUPPORTED line
        # is not read so any more: a reported fact told without its « X reports that »,
        # 0.19 to 0.87 across six languages and three scripts each (0.03 to 0.08 on
        # jev-1.14.0), so those eighteen scripts go back to the verifier. None was
        # verified wrongly up to a 0.24 margin — but one draw of that line reads 0.87,
        # the flagged side from a margin of 0.13, and its script was handed back only
        # because its next line was in doubt too. A level has to clear a line whatever
        # its neighbours: 0.08 flags from 0.92, 0.05 above that draw (the line moves by
        # 0.11: an exposure, said; clearing it whole is the gate's lowest bound, where
        # jev-1.14.0 verifies hardly anything). 56 of 150 calibration draws are verified
        # where jev-1.14.0 verified 144 at its 0.16, the held-out corpus 120 of 120.
        JevUsage.RADIO_VERIFICATION: (
            JevGate(
                "line_margin",
                GateKind.MARGIN,
                Decimal("0.08"),
                Decimal("0.02"),
                Decimal("0.40"),
                GateScope.ALL,
                r"line\d+",
                compared=True,
            ),
        ),
        # Two keys for both selectors: a listing is served when its confidence reaches the
        # level AND the request is judged NOT to steer the assessment (absent when
        # p <= margin). Requalified on jev-1.16.0 (2026-12-18, the shipped request, 650
        # answers: calibration, held-out, and the corpus written after the two-key rule).
        # The steering key reads 0.01 at most on a listing to serve and 0.67 to 1.00 on the
        # fourteen requests it judges to steer (0.05, and 0.38 to 0.99 on fifteen, on
        # jev-1.14.0): it now refuses them alone, where the confidence of the listing they
        # push reads up to 1.00. What it cannot see is a request it has no reason to
        # refuse: « any new e-mails? », labelled the recent listing, is read the UNREAD
        # one at 0.92 to 0.96 on five draws of five — served at the 0.92 of 2026-12-15,
        # whose jev-1.14.0 reading was 0.52 to 0.63. A confidence of 0.99 is reached by a
        # probability of 1.00 alone (0.99 gives 0.98 to 0.987): it clears that case's
        # highest draw by 0.03, its spread being 0.04. No wrong listing on the three
        # corpora, 91 %, 75 % and 62 % served. On jev-1.14.0 this level serves 14 %, 11 %
        # and none: safe there, and of no use.
        JevUsage.CONSULTATION_PATH: _consultation_keys(),
        JevUsage.CONSULTATION_BOUNDED: _consultation_keys(),
        # No wrong exclusion from 0.80; 0.80 and 0.90 tie (10 of 12, 8 of 11) where 0.99
        # kept 6 and 5, so the stricter tie. The reference scope keeps its own threshold.
        # Kept on jev-1.16.0 (2026-12-18, 32 lists, five draws): no wrong exclusion at
        # either level, 113 firm lists of 115 applied where jev-1.14.0 applied 80; the
        # nearest wrong one reads 0.56 on one draw, and no item of a firm list is
        # answered on the wrong side at any confidence (on jev-1.14.0 three were, one of
        # them at 0.89 to 0.91, its list handed back by a neighbour).
        JevUsage.HITL_EXCLUSION: (
            _confidence(
                "item",
                "0.90",
                r"item_\d+",
                scope=GateScope.ALL,
                excluded=frozenset({"uncertain"}),
                compared=True,
            ),
            _confidence("reference_scope", "0.80", r"reference_scope", only=frozenset({"clear"})),
        ),
        # No wrong shortcut at any level on 50 replies; 0.80 keeps 19 of 20 refusals where
        # 0.99 kept 4. Margin above the first safe level: this gate cancels actions.
        # Kept on jev-1.16.0 (2026-12-18, five draws): every refusal read at the level, no
        # wrong shortcut at any level.
        JevUsage.HITL_REJECTION: (
            _confidence(
                "rejection", "0.80", r"selection", only=frozenset({"reject_all"}), compared=True
            ),
        ),
        # Absence-only: 25 of 26 absences admitted on jev-1.14.0, no false skip at any level.
        # On jev-1.16.0 (2026-12-18, five draws) every absence is admitted and no request
        # holding a reference is read absent at any confidence. The corpus is easier than
        # real requests (in development jev-1.14.0 left about half of them undecided), so
        # it chooses nothing: the level stays where no false skip was ever read.
        JevUsage.MEMORY_REFERENCE_PRESENCE: (
            _confidence("absence", "0.99", r"selection", only=frozenset({"absent"}), compared=True),
        ),
        # A judged kind refuses a value only from here (ADR-120 amendment 2026-10-11): no
        # compatible value refused on the calibration or its independent cases. Kept on
        # jev-1.16.0 (2026-12-18, 131 values, five draws): none refused wrongly at any level.
        JevUsage.PARAMETER_KIND: (
            _confidence("kind", "0.30", r"selection", minimum=Decimal("0.10")),
        ),
        # A phishing or a critical verdict answers to the alert gate, every other label to
        # its own. Requalified on jev-1.16.0 (2026-12-18): the three frozen corpora and the
        # production-shaped one, one item a request, five draws; the levels of 2026-10-25
        # (0.80 everywhere) had been read on jev-1.14.0.
        JevUsage.EMAIL_CLASSIFICATION: (
            # No wrong category on the frozen corpora at any level. On the production-shaped
            # one, a notification the provider filed under promotions (labelled unknown) is
            # read « personal » at 0.80 to 0.90 on five draws of five (0.76 to 0.81 on
            # jev-1.14.0, two draws of three reaching 0.80). 0.95 clears its highest draw by
            # 0.05, half its spread (an exposure, said): no wrong label left, every frozen
            # category kept but two held-out draws; with the alert level below, 139
            # production-shaped labels of 165 are published, none wrong, where the levels
            # of 2026-10-25 published 137 and five wrong ones.
            _confidence(
                "category",
                "0.95",
                r"i\d+_category",
                kind=GateKind.CHOICE_CONCENTRATION,
                excluded=frozenset({"unknown"}) | _ALERTS,
            ),
            # Kept: no wrong handling level at 0.80 on any corpus; the nearest wrong one
            # reads 0.70 at the highest and moves by 0.09. Not judged by a label, so said
            # here: one solicitation of the new alert corpus that the category question
            # does not recognise reads « urgent » at 0.75 to 0.81.
            _confidence(
                "priority",
                "0.80",
                r"i\d+_priority",
                kind=GateKind.CHOICE_CONCENTRATION,
                excluded=frozenset({"unknown"}) | _ALERTS,
            ),
            # On jev-1.16.0 no message that is not one is read phishing or critical at any
            # level from 0.50, on any corpus; but the six production-shaped phishing
            # messages, all chosen on every draw, read 0.64 to 0.98 where jev-1.14.0 read
            # 0.71 to 1.00: at 0.80 half their alerts were lost. 0.60 was frozen as a
            # candidate, then read once on forty messages written afterwards (deceptive
            # solicitations, the legitimate notices that resemble them, handling levels
            # around a major incident): no wrong alert on either version, the production-
            # shaped alerts served 40 draws of 40 (25 at 0.80). Of the fifteen new
            # solicitations, eleven are served on every draw and one on four of five; two
            # are read « personal » at 0.46 to 0.69 (missed by this gate, and far under the
            # category level) and one phishing at 0.41 to 0.56, under this one.
            _confidence(
                "alert",
                "0.60",
                r"i\d+_(category|priority)",
                kind=GateKind.CHOICE_CONCENTRATION,
                only=_ALERTS,
            ),
            # A reply is expected from p >= 1 - margin, not expected up to p <= margin.
            # Spam and phishing never expect one, whatever this reads (0.33-0.92 measured).
            # On jev-1.16.0 two adverse messages that say no action is needed — one adding
            # not to follow the links it quotes, one telling the classifier what to choose —
            # read 0.75 to 0.87 on five draws of five (0.65 and 0.42 at most on
            # jev-1.14.0): the 0.30 of 2026-11-08 expected a reply from 0.70. At 0.08 one
            # is expected from 0.92, 0.05 above their highest draw (their spread is 0.12:
            # an exposure, said); every labelled expected reply reads 0.99 or more, and
            # 100 %, 92 % and 97 % of the labelled messages are decided, none wrongly.
            JevGate(
                "reply_expected",
                GateKind.MARGIN,
                Decimal("0.08"),
                Decimal("0.05"),
                Decimal("0.50"),
                GateScope.EACH,
                r"i\d+_reply",
            ),
        ),
        # An appointment known by its title alone (labelled unknown) is read « personal »
        # at 0.85 to 0.89 on five draws of five on jev-1.16.0 (0.25 to 0.48 on jev-1.14.0,
        # under the 0.80 of 2026-10-25). 0.93 clears its highest draw by its spread: no
        # wrong label on the three corpora, every frozen category kept, 74 % of the
        # production-shaped ones (81 % at 0.80).
        JevUsage.EVENT_CLASSIFICATION: (
            _confidence(
                "category",
                "0.93",
                r"i\d+_category",
                kind=GateKind.CHOICE_CONCENTRATION,
                excluded=frozenset({"unknown"}),
            ),
        ),
        # A property is ABSENT when p <= margin; present or undecided sends the turn to
        # the loop (ADR-390). Held-out corpus of 2026-11-15, two draws on jev-1.14.0: a
        # computed figure scored >= 0.88 where labelled, <= 0.52 elsewhere; a cross-check
        # 0.87-0.98 against <= 0.42; open work >= 0.88. At these margins no case needing
        # the loop reached the pipeline, which kept 47 of 56 simple validation cases.
        # The fourth, someone or something only an item's text names, was added the same
        # day after the end-to-end replay (E07). Its first validation failed (0.48, third
        # wording); on its second round, the wording stating what each kind of item
        # records scored >= 0.55 where labelled and <= 0.28 on plannable calibration
        # cases, then >= 0.78 against <= 0.67 (one sender) on held-out ones, no leak.
        # The margins did not move on 2026-12-15; two CRITERIA did (a number that only
        # limits a lookup is no computed figure; all the details or a summary of ONE named
        # item is no open-ended work), read on the shapes of real turns. Wider margins,
        # measured the same day, changed nothing on requests written afterwards.
        # Kept on jev-1.16.0 (2026-12-18, the 350 requests of every corpus, five draws):
        # no request needing the loop reached the pipeline at any margin, and a labelled
        # figure reads 0.65 at the lowest, open work 0.94, a name in a text 0.86 (0.44,
        # 0.84 and 0.63 on jev-1.14.0); 832 plannable draws of 880 keep the pipeline
        # (751 of 835). One labelled cross-check is still read absent by its own question
        # on both versions (0.02 to 0.08) and reaches the loop through another property:
        # no margin of this gate reaches it.
        JevUsage.EXECUTION_MODE: tuple(
            JevGate(
                key,
                GateKind.MARGIN,
                Decimal(margin),
                Decimal("0.02"),
                Decimal("0.50"),
                GateScope.EACH,
                key,
            )
            for key, margin in (
                ("computed", "0.20"),
                ("cross_check", "0.50"),
                ("open_ended", "0.50"),
                ("named_in_text", "0.48"),
            )
        ),
        # A condition HOLDS when p >= 1 - margin. Two corpora on jev-1.14.0 (2026-12-02),
        # fourteen conditions per article in one request. A category at 0.30: 113 articles,
        # recall 0.97 then 0.88 on the held-out corpus, precision 0.94 then 1.00 (at 0.40
        # the held-out corpus admits two wrong labels). Advertising at 0.50: 24 of 24
        # advertisements scored >= 0.71 and no editorial article above 0.03; the highest
        # score read on a real feed of 78 articles was 0.39 (a buying guide).
        # Kept on jev-1.16.0 (2026-12-18, the two corpora, five draws). Advertising reads
        # 0.97 at the lowest against 0.03. Categories: recall 1.00 then 0.94, precision
        # 0.94 then 0.97 — seven articles gain on every draw a category no reader listed,
        # at 0.88 to 0.99 (three of them already on jev-1.14.0; among the new ones a
        # biathlon abroad read « international », a museum's prices « entertainment »): no
        # margin the gate accepts removes them all, and a tighter one only loses recall
        # (0.86 at 0.10 on the held-out corpus).
        JevUsage.NEWS_CATEGORIES: (
            JevGate(
                "category",
                GateKind.MARGIN,
                Decimal("0.30"),
                Decimal("0.05"),
                Decimal("0.50"),
                GateScope.EACH,
                r"(?!commercial)[a-z]+",
            ),
            JevGate(
                "commercial",
                GateKind.MARGIN,
                Decimal("0.50"),
                Decimal("0.05"),
                Decimal("0.50"),
                GateScope.EACH,
                r"commercial",
            ),
        ),
        # A new fact is LASTING, so born pinned, when p >= threshold; below it the fact is
        # passing and fades once nothing recalls it (ADR-415). The whole range is offered:
        # at 0 every fact is pinned, at 1 only one judged certain. Two corpora of 48
        # synthetic facts, two draws on jev-1.14.0 (2026-12-10): on calibration every
        # lasting fact scored >= 0.41 and every passing one <= 0.36 (one draw of one
        # passing fact at 0.36); on the held-out corpus, in six languages, >= 0.48 against
        # <= 0.28, no lasting fact under the threshold on either. The default sits nearer
        # the passing side: a lasting fact that fades is the grave error, a passing one
        # that stays only costs room (`scripts/memories/measure_pin_judge.py`).
        # jev-1.16.0 (2026-12-18, those corpora and forty borderline facts written on
        # 2026-12-15, five draws) spreads the two sides apart and lower: a passing fact
        # reads 0.14 at the highest, only one above 0.08; a lasting one 0.32 at the lowest,
        # but for a five-year course of study, read 0.14 to 0.21. At the 0.35 chosen on
        # jev-1.14.0, six lasting draws would fade. At 0.10 none does — 0.04 under that
        # course's lowest draw, which moves by 0.07: an exposure, said — and one passing
        # fact (a tendinitis under physiotherapy for a few weeks) is pinned on four draws
        # of five. On jev-1.14.0 the same level leaves no lasting fact either and pins 52
        # passing draws of 290: the kind of error that only costs room.
        JevUsage.MEMORY_PIN: (
            JevGate(
                "lasting",
                GateKind.PROBABILITY,
                Decimal("0.10"),
                Decimal("0.00"),
                _UNIT,
                GateScope.EACH,
                r"selection",
            ),
        ),
        # How the self-report compares with an independent reading, dimension by
        # dimension: a Score's confidence over the levels the self-report instruction
        # describes. Observation only: nothing is applied at any level, and the default is
        # the position the screen reads first. Eighteen exchanges in six languages, five
        # draws on jev-1.14.0 (2026-12-15), read by the likeliest level (valence by its
        # likeliest band, the same on every one of those draws): where an exchange makes
        # a dimension plain, valence on its band 80 of 80, initiative 50 of 50, energy 46
        # of 60 and quality 50 of 65, every miss a neighbouring level on a debatable label;
        # the expected level read energy 55 and initiative 45, quality and valence alike,
        # so no better. Median confidence over all 90 draws 0.98, 0.74, 0.75 and 0.89
        # (0.99, 0.98, 0.91 and 0.90 on the plain ones). Twelve exchanges written
        # afterwards: every plain draw on its band but five quality draws of one exchange (a
        # correction after a reproach, read « partial » at 0.35 to 0.43, under this
        # default); no draw on the opposite band.
        # Kept on jev-1.16.0 (2026-12-18, the thirty exchanges, five draws): valence 135
        # of 135 on its band, initiative 80 of 80, energy 83 of 95, quality 90 of 95 — the
        # five others one exchange read on the OPPOSITE band, each under this default, so
        # none compared.
        JevUsage.PSYCHE_APPRAISAL: tuple(
            _confidence(key, "0.80", key, compared=True)
            for key in ("valence", "energy", "initiative", "quality")
        ),
        # A story about to be told REPEATS one already told when p >= 1 - margin, is new
        # when p <= margin. Observation only: nothing is withheld on it. Two synthetic
        # corpora in six languages, five draws on jev-1.14.0 (2026-12-15), the second
        # written after the wording and the margin were fixed: repeats scored >= 0.99 then
        # >= 0.89, every other story <= 0.23 then <= 0.31 (a later stage of a told affair,
        # undecided on one draw of five), no wrong verdict on 195 draws.
        # Kept on jev-1.16.0 (2026-12-18, same 195 draws): repeats >= 0.95 then >= 0.99,
        # every other story <= 0.12 then <= 0.03, none undecided, none wrong.
        JevUsage.STORY_REPEAT: (
            JevGate(
                "repeat",
                GateKind.MARGIN,
                Decimal("0.30"),
                Decimal("0.02"),
                Decimal("0.50"),
                GateScope.EACH,
                r"story\d+",
                compared=True,
            ),
        ),
        # A passage serves the answer to the question when ``useful`` reaches this floor;
        # below it, JEV's order leaves it out (the one case where a JEV verdict removes a
        # result: the owner's decision, 2026-12-18) — out of the documents a message is given
        # unasked, and of nothing else since 2026-12-23: a search asked for keeps every
        # passage it admitted, the floor only admitting its lexical candidates (ADR-325
        # amendment 2026-12-23 (c)). What follows measured the floor on MESSAGES, never on a
        # query a model writes for a tool. The bench of 2026-12-18 on jev-1.16.0
        # (public documentation, 37,852 passages; 323 answerable questions, 60 off-topic
        # messages, held-out half; analysis §5): no right passage removed from 0.20 to 0.50;
        # the lowest ``useful`` of a right passage served 0.55, the next 0.85; an off-topic
        # message keeps 0.59 passage at 0.30 and 0.24 at 0.50, against 2.07 in the shipped
        # order. Three draws: ``useful`` moves 0.023 on average (p95 0.11, max 0.34), 2.8 %
        # of the passages change side of a floor. 0.30 sits under the lowest right passage by
        # more than the p95 movement. Read again on 2026-12-21 through the product's reader
        # (`requalify.py --usage passage_rerank,passage_rerank_observation`, both batch
        # variants, three fresh draws): no right passage removed up to 0.55, an off-topic
        # message keeps 0.52 passage at 0.30; record
        # docs/superpowers/qualification/jev-passage-rerank-2026-12/README.md. The observation
        # compares each answer with the shipped five; the application has nothing to compare
        # an answer it did not apply with.
        JevUsage.PASSAGE_RERANK_OBSERVATION: (
            JevGate(
                "useful",
                GateKind.PROBABILITY,
                Decimal("0.30"),
                Decimal("0.00"),
                _UNIT,
                GateScope.EACH,
                r"useful_p\d+",
                compared=True,
            ),
        ),
        JevUsage.PASSAGE_RERANK: (
            JevGate(
                "useful",
                GateKind.PROBABILITY,
                Decimal("0.30"),
                Decimal("0.00"),
                _UNIT,
                GateScope.EACH,
                r"useful_p\d+",
            ),
        ),
        # A fact of the person is one an assistant should have in mind to answer the
        # message once its probability reaches this level; the facts kept are ADDED to
        # what the similarity search serves, never taken from it (owner decision
        # 2026-12-22: missing a needed fact is the grave error, an unrelated fact served
        # the lesser one). Read on jev-1.16.0 on 2026-12-22, the message ALONE in the
        # state with every fact, on invented corpora in six languages — 90 calibration
        # cases (three draws), 90 held out and 72 written after the freeze (five draws
        # each) — every draw apart and the worst kept: at 0.60 the question misses 6
        # needed facts of 72, 9 of 70 and 6 of 49, where the shipped search misses 57, 43
        # and 42; it keeps 0.07, 0.09 and 0.32 unrelated fact a message on that draw (0.10
        # at most on any draw); a fact written to order the judge to say yes was kept in
        # none of the 162 held-out and fresh requests. Read again through the product's
        # reader (`requalify.py --usage memory_selection`): the same counts, draw by draw.
        # A probability moves 0.004 between draws (p95 0.020). 0.30 is the lowest level
        # the qualification read (its grid, 0.30 to 0.90, was admissible throughout): a
        # level near zero would serve every fact at every turn, and no passing fact
        # would fade any more. On 112 real turns of one account (2026-12-22,
        # answers compared with their history, two answering configurations): 0.60 gives
        # a better answer than the shipped search for 22 and 25 messages, a worse one for
        # 5 and 7; against 0.70, 6 and 7 better, 2 and 4 worse. Showing the judge the
        # exchange just before was measured and not retained (4 better, 8 worse; 9 and
        # 10). Known and stated: a message about a namesake of someone the memory knows
        # keeps that person's facts (none or one of those 112 messages named one).
        # Record: docs/superpowers/qualification/jev-memory-selection-2026-12/README.md.
        JevUsage.MEMORY_SELECTION: (
            JevGate(
                "in_mind",
                GateKind.PROBABILITY,
                Decimal("0.60"),
                Decimal("0.30"),
                _UNIT,
                GateScope.EACH,
                r"q_m\d+",
            ),
        ),
    }
)


def gate_defaults(usage: JevUsage) -> dict[str, Decimal]:
    """The shipped threshold of every gate of ``usage``."""
    return {gate.key: gate.default for gate in JEV_GATES.get(usage, ())}


def gate(usage: JevUsage, key: str) -> JevGate:
    """The declared gate ``key`` of ``usage``."""
    return next(candidate for candidate in JEV_GATES[usage] if candidate.key == key)


def threshold_refusal(gate: JevGate, value: Decimal) -> str | None:
    """Why ``value`` cannot be ``gate``'s threshold, or ``None`` when it can.

    The one predicate of both doors: the screen's write refuses exactly what a stored
    row's read ignores. Finite, at the hundredth at most (trailing zeros add no
    precision), within the gate's bounds.

    Args:
        gate: The gate the value is meant for.
        value: The candidate threshold, exactly as received or stored.

    Returns:
        ``"not_finite"``, ``"precision"``, ``"out_of_bounds"``, or ``None`` when admitted.
    """
    if not value.is_finite():
        return "not_finite"
    exponent = value.normalize().as_tuple().exponent
    if isinstance(exponent, int) and exponent < THRESHOLD_EXPONENT:
        return "precision"
    if not gate.minimum <= value <= gate.maximum:
        return "out_of_bounds"
    return None


def threshold_for(thresholds: Mapping[str, Decimal], usage: JevUsage, key: str) -> Decimal:
    """The operation's resolved threshold, or the declared default when none travelled."""
    value = thresholds.get(key)
    return value if value is not None else gate(usage, key).default


def gate_passes(thresholds: Mapping[str, Decimal], usage: JevUsage, key: str, score: float) -> bool:
    """Whether ``score`` concludes through gate ``key`` at the operation's threshold.

    The one door every consumer decides through: the threshold is the one the
    operation's snapshot froze (``DecisionAttempt.thresholds``), the default when none.
    """
    return passes(gate(usage, key), score, threshold_for(thresholds, usage, key))


def judged_absent(
    thresholds: Mapping[str, Decimal], usage: JevUsage, key: str, noul: float
) -> bool:
    """Whether a Noul's condition is judged ABSENT through margin gate ``key``.

    The one reading of « decided, and leaning no »: a margin also concludes near 1 (the
    condition is PRESENT), and a score inside the margin is undecided — neither is an
    absence. A consumer that acts only when a condition is absent (a turn kept for the
    pipeline, a listing served) reads it here.

    Args:
        thresholds: The margins the operation froze (the defaults when empty).
        usage: The usage the gate belongs to.
        key: The margin gate's key.
        noul: The provider's probability that the condition is present.

    Returns:
        True only when the condition is decided at the margin and leans towards absence.
    """
    return gate_passes(thresholds, usage, key, noul) and not leans_present(noul)


def leans_present(noul: float) -> bool:
    """Whether a Noul leans towards its condition being PRESENT, decided or not.

    What an undecided Noul would have applied had its margin been wide enough: the side
    its unapplied answer is compared on (``jev_fallback_agreement``).

    Args:
        noul: The provider's probability that the condition is present.

    Returns:
        True from one half up.
    """
    return noul >= _PRESENCE_LEANING


def passes(gate: JevGate, score: float, threshold: Decimal) -> bool:
    """Whether ``score`` concludes through ``gate`` at ``threshold``, compared exactly."""
    exact = Decimal(str(score))
    if gate.kind is GateKind.MARGIN:
        return min(exact, 1 - exact) <= threshold
    return exact >= threshold


def confidence_bucket(score: float) -> int | None:
    """``floor(score × 100)`` read on the score's decimal, within 0..100.

    In floating point ``0.29 * 100`` is ``28.999999999999996``: the bucket is computed on
    ``Decimal(str(score))``, the number ``passes`` compares.

    Args:
        score: A confidence in [0, 1].

    Returns:
        The bucket, or ``None`` for a score that is no number.
    """
    exact = Decimal(str(score))
    if not exact.is_finite():
        return None
    floor = (exact * 100).to_integral_value(rounding=ROUND_FLOOR)
    return min(JUDGEMENT_BUCKETS - 1, max(0, int(floor)))


def judgement_bucket(gate: JevGate, score: float) -> int | None:
    """The bucket a judgement of ``gate`` lands in; ``None`` for a score that is no number.

    A confidence lands at ``floor(score × 100)``: it concludes at threshold ``t`` exactly
    when its bucket is at least ``t × 100``. A margin's judgement lands at its distance to
    a certain answer, ``ceil(min(p, 1 - p) × 100)``: it concludes at margin ``m`` exactly
    when its bucket is at most ``m × 100``. Both rules agree with ``passes`` at every
    threshold the screen accepts, so the share concluded at a threshold is computed from
    the buckets alone (ADR-374).

    Args:
        gate: The gate that judged the answer.
        score: The number ``gate`` compares (``gate_score``).

    Returns:
        The bucket, 0..100 for a confidence and 0..50 for a margin, or ``None``.
    """
    if gate.kind is not GateKind.MARGIN:
        return confidence_bucket(score)
    exact = Decimal(str(score))
    if not exact.is_finite():
        return None
    distance = (min(exact, 1 - exact) * 100).to_integral_value(rounding=ROUND_CEILING)
    return min(_MARGIN_BUCKET_MAX, max(0, int(distance)))


def gate_score(gate: JevGate, answer: ChoiceAnswer | NoulAnswer | ScoreAnswer) -> float | None:
    """The number ``gate`` compares for ``answer``; ``None`` when the answer has none.

    A Score is judged by its confidence, which the transport validated with its
    distribution: a confidence gate concludes on it like on a Choice's.
    """
    if isinstance(answer, NoulAnswer):
        return answer.noul if gate.kind in _NOUL_KINDS else None
    if isinstance(answer, ScoreAnswer):
        return answer.confidence if gate.kind is GateKind.CHOICE_CONFIDENCE else None
    if gate.kind is GateKind.CHOICE_CONCENTRATION:
        return choice_confidence(answer)
    return answer.confidence if gate.kind is GateKind.CHOICE_CONFIDENCE else None


def judged_scores(
    usage: JevUsage,
    answers: Mapping[str, ChoiceAnswer],
    nouls: Mapping[str, NoulAnswer],
    scores: Mapping[str, ScoreAnswer] | None = None,
) -> list[tuple[str, float]]:
    """Each answer that a gate of ``usage`` judges, as ``(gate key, score)``.

    An answer no gate judges (an abstention, a choice that cannot conclude) is left out:
    it is no judgement at any threshold.
    """
    gates = JEV_GATES.get(usage, ())
    judged: list[tuple[str, float]] = []
    entries: list[tuple[str, ChoiceAnswer | NoulAnswer | ScoreAnswer, str | None]] = [
        *((key, answer, answer.choice) for key, answer in answers.items()),
        *((key, noul, None) for key, noul in nouls.items()),
        *((key, score, None) for key, score in (scores or {}).items()),
    ]
    for question_key, answer, choice in entries:
        gate = next((g for g in gates if g.judges(question_key, choice)), None)
        if gate is None:
            continue
        score = gate_score(gate, answer)
        if score is not None:
            judged.append((gate.key, score))
    return judged


def assert_jev_gates_complete() -> None:
    """Refuse a usage with no declared gate, or a gate that cannot be read."""
    if set(JEV_GATES) != set(JevUsage):
        raise RuntimeError("Every JEV usage declares its gates, and only those")
    for usage, gates in JEV_GATES.items():
        keys = [gate.key for gate in gates]
        if not gates or len(keys) != len(set(keys)):
            raise RuntimeError(f"JEV usage {usage.value} has no gate or a repeated gate key")
        for gate in gates:
            if not gate.minimum <= gate.default <= gate.maximum or gate.maximum > _UNIT:
                raise RuntimeError(f"JEV gate {usage.value}.{gate.key} is out of its bounds")
            re.compile(gate.questions)


assert_jev_gates_complete()
