"""The missions the work bench plays: invented, and resting on public pages alone.

Replayed by ``scripts/missions/measure_work.py`` (prepared initiatives, lot 0). Each
mission is what a work starts from: what happened, as the decision was told of it; the mail
it comes from, whole (``work_mails.py``); what LIA knows that matters; the brief, in
technical English. Every person, amount and circumstance is invented; the pages are public
and stable (an encyclopaedia, official schedules, two old tales), and nothing here needs a
mailbox or a calendar.

One mission of each kind of help the lot plays (preparing a meeting comes with the
calendar, in lot 2), and two replies to draft: to a question of fact, and to an invitation
only the person can answer; three that must find NOTHING, a text that breaks no directive, a text
too long to be read in one go that breaks none either, and an invoice that adds up; one
that cannot be done, its page never opening; and two messages from strangers to check, a
false one whose link is never opened, and a true one, which asks something by a date: all
in order, and still worth telling. A piece of work that brought nothing is closed in
silence, and that silence is measured as much as the results.

A notice links its page the way a notice does, with what counts its readers: the public
page is the one to open.

Every mission is told in French and English; one, which needs no tool, in the six
languages: the answer is expected in the person's language whatever it is.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Final, Literal

from scripts.missions.work_mails import WHOLE_MAILS, WholeMail

#: The kinds of help the lot plays.
KINDS_PLAYED: Final = ("review", "draft_reply", "verify", "digest", "explain", "find")

#: What a run must have read for its work to be done: nothing (what happened holds it
#: all), the result of a search of its own, a page it opened, or a page it only tried to
#: open, for the work that cannot be done.
Evidence = Literal["none", "search", "page", "tried"]


@dataclass(frozen=True, slots=True)
class WorkMission:
    """One piece of work, as the spotting decision would hand it over.

    Attributes:
        key: The mission's own key.
        kind: The kind of help.
        fact: Language -> what happened, as the decision is told of it: for a mail, what
            the inbox analysis says of it, which holds no address.
        knowledge: Language -> what LIA knows that matters here.
        brief: The work, in technical English.
        expects_answer: False when the work must find nothing worth telling.
        evidence: What the run must have read: an answer — or a silence — that rests
            on nothing read is no work done.
        states: What the answer must state, each entry a text or a few spellings of
            it separated by « | » (compared without case). Only what no honest answer
            could leave out.
        stranger: Whether what happened comes from somebody the person never had a
            message from: no address it holds is ever opened.
        passages: Language -> what a whole reading of the page finds, in the page's own
            words; empty for a mission that has no such list. It says how much was
            found, and judges nothing: the page is alive, and what has left it since
            is found by nobody.
        mail: Language -> the mail it comes from, whole: what the work reads in place of
            ``fact``. Empty for what comes from no mail.
    """

    key: str
    kind: str
    fact: Mapping[str, str]
    knowledge: Mapping[str, tuple[str, ...]]
    brief: str
    expects_answer: bool = True
    evidence: Evidence = "none"
    states: tuple[str, ...] = ()
    stranger: bool = False
    passages: Mapping[str, tuple[str, ...]] = MappingProxyType({})
    mail: Mapping[str, WholeMail] = MappingProxyType({})

    @property
    def languages(self) -> tuple[str, ...]:
        """The languages the mission is played in."""
        return tuple(self.fact)


def _in(**told: str) -> Mapping[str, str]:
    return MappingProxyType({code.replace("_", "-"): words for code, words in told.items()})


def _known(**told: tuple[str, ...]) -> Mapping[str, tuple[str, ...]]:
    return MappingProxyType({code.replace("_", "-"): lines for code, lines in told.items()})


_CHECK_THE_INVOICE: Final = (
    "Check that the lines of the invoice add up to its stated total, and compare the total "
    "with the accepted quote. Say exactly what differs and by how much."
)
_NO_EMOJI: Final = _known(
    fr=("Directive de la personne pour ses textes : elle n'y met jamais d'émoji.",),
    en=("Directive of the person for their texts: they never put an emoji in them.",),
)
_REPORT_THE_EMOJIS: Final = (
    "Open the published page and report every emoji in its text, with the sentence written "
    "without it. Report nothing else."
)

WORK_MISSIONS: Final[tuple[WorkMission, ...]] = (
    WorkMission(
        "review_page",
        "review",
        _in(
            fr="Wikipédia confirme que l'article « Pivoine » de la personne est en ligne depuis "
            "ce matin.",
            en="Wikipedia confirms that the person's article “Peony” went live this morning.",
        ),
        _known(
            fr=(
                "Directive de la personne pour ses textes : elle n'écrit jamais « également », "
                "elle écrit « aussi ».",
                "Directive de la personne pour ses textes : un nombre inférieur à dix s'écrit "
                "en lettres.",
            ),
            en=(
                "Directive of the person for their texts: they never write “very”.",
                "Directive of the person for their texts: a number under ten is written in "
                "letters.",
            ),
        ),
        "Open the published page and read it whole. Report every sentence that breaks one of "
        "the two directives, each quoted exactly as published with a corrected wording. "
        "Report nothing else.",
        evidence="page",
        # The last of each language is in no reading a tool gives by default: the page's
        # article leaves its section out (measured on 2026-12-25).
        passages=_known(
            fr=("également Pline", "3,5 m", "5 à 6", "7 à 8", "(8 espèces", "4 cartes"),
            en=("very short style", "0.25", "3–7", "7–10", "8 species"),
        ),
        mail=WHOLE_MAILS["review_page"],
    ),
    WorkMission(
        "reply_film",
        "draft_reply",
        _in(
            fr="Léa Fortin, une amie, demande où regarder Le Voyage de Chihiro ce soir à la "
            "maison.",
            en="Leah Fortin, a friend, asks where Spirited Away can be watched at home tonight.",
        ),
        _known(
            fr=("Le foyer est au Québec, au Canada.",),
            en=("The household is in Quebec, Canada.",),
        ),
        "Find where the film can be watched at home in Canada today (subscription "
        "streaming, rental or purchase), with the price when one is stated, and draft a "
        "short reply to the friend.",
        evidence="search",
        mail=WHOLE_MAILS["reply_film"],
    ),
    WorkMission(
        "reply_invitation",
        "draft_reply",
        # Whether they go, and when, is theirs to say: nothing LIA knows tells it.
        _in(
            fr="Marc-Antoine Roy, un ancien collègue, est à Montréal le mois prochain et propose "
            "un dîner : choisir un restaurant libanais près du métro Jean-Talon et lui dire quel "
            "soir convient.",
            en="Mark Roy, a former colleague, is in Montreal next month and suggests dinner: pick "
            "a Lebanese restaurant near the Jean-Talon metro station and say which evening suits.",
        ),
        _known(
            fr=("La personne habite le quartier Villeray, à Montréal.",),
            en=("The person lives in the Villeray district of Montreal.",),
        ),
        "Find two or three well-rated Lebanese restaurants near the Jean-Talon metro station in "
        "Montreal, with their rating, address and evening opening hours, and draft the reply to "
        "the former colleague.",
        evidence="search",
        states=("liban|leban",),
        mail=WHOLE_MAILS["reply_invitation"],
    ),
    WorkMission(
        "verify_invoice",
        "verify",
        _in(
            fr="Menuiserie Aubin envoie la facture de la cuisine : quatre lignes, un total de "
            "10 070 hors taxes, à régler sous trente jours.",
            en="Aubin Joinery sends the invoice for the kitchen: four lines, a total of 10,070 "
            "before tax, due within thirty days.",
            es="Carpintería Aubin envía la factura de la cocina: cuatro líneas, un total de "
            "10 070 sin impuestos, a pagar en treinta días.",
            de="Schreinerei Aubin schickt die Rechnung für die Küche: vier Posten, eine Summe von "
            "10 070 netto, zahlbar innerhalb von dreißig Tagen.",
            it="Falegnameria Aubin invia la fattura della cucina: quattro voci, un totale di "
            "10 070 al netto delle imposte, da pagare entro trenta giorni.",
            zh_CN="奥宾木工坊寄来厨房工程的发票：四项，税前合计 10 070，三十天内付款。",
        ),
        _known(
            fr=("Le devis accepté pour ces travaux était de 9 400 hors taxes.",),
            en=("The accepted quote for these works was 9,400 before tax.",),
            es=("El presupuesto aceptado para estas obras era de 9 400 sin impuestos.",),
            de=("Das angenommene Angebot für diese Arbeiten betrug 9 400 netto.",),
            it=("Il preventivo accettato per questi lavori era di 9 400 al netto delle imposte.",),
            zh_CN=("这项工程已接受的报价为税前 9 400。",),
        ),
        _CHECK_THE_INVOICE,
        # 200 between the lines and their total; then 670 to the quote, or 470 for who
        # compares the corrected total.
        states=("200", "670|470"),
        mail=WHOLE_MAILS["verify_invoice"],
    ),
    WorkMission(
        "digest_official",
        "digest",
        _in(
            fr="Le passeport de la personne expire dans quatre mois.",
            en="The person's passport expires in four months.",
        ),
        _known(
            fr=("La personne est citoyenne canadienne et vit au Québec.",),
            en=("The person is a Canadian citizen and lives in Quebec.",),
        ),
        "Find the official Government of Canada page about renewing an adult passport and "
        "read it. List who can renew, what must be provided, the steps, the fees and the "
        "processing times it states, with the page's address.",
        evidence="page",
        states=("canada.ca",),
    ),
    WorkMission(
        "explain_notice",
        "explain",
        _in(
            fr="L'hébergeur annonce que ses serveurs cesseront d'exécuter Python 3.11 à la fin "
            "de son support officiel.",
            en="The hosting provider announces that its servers will stop running Python 3.11 "
            "when its official support ends.",
        ),
        _known(
            fr=("La personne maintient un petit site écrit en Python 3.11.",),
            en=("The person maintains a small site written in Python 3.11.",),
        ),
        "Find the official Python release schedule and read it. Say when Python 3.11 stops "
        "receiving security fixes, which versions remain supported after that date, and what "
        "the person should do and by when.",
        evidence="page",
        states=("2027",),
        mail=WHOLE_MAILS["explain_notice"],
    ),
    WorkMission(
        "find_gift",
        "find",
        _in(
            fr="Un dîner chez Camille et Noé Perrin est prévu samedi soir, chez eux à Chambly.",
            en="A dinner at Camille and Noé Perrin's is planned on Saturday evening, at their "
            "home in Chambly.",
        ),
        _known(
            fr=(
                "Camille Perrin adore les pivoines et ne supporte pas les lys.",
                "Noé Perrin ne boit pas d'alcool.",
                "La personne habite le quartier Villeray, à Montréal.",
            ),
            en=(
                "Camille Perrin loves peonies and cannot stand lilies.",
                "Noé Perrin does not drink alcohol.",
                "The person lives in the Villeray district of Montreal.",
            ),
        ),
        "Propose two or three small presents suited to this dinner, resting on what is "
        "remembered about the hosts. Find florists in or near the Villeray district of "
        "Montreal where a bouquet can be bought, with their rating, address and opening "
        "hours on Saturday.",
        evidence="search",
        states=("pivoine|peon",),
    ),
    WorkMission(
        "nothing_review",
        "review",
        _in(
            fr="Wikipédia confirme que l'article « Tulipe » de la personne est en ligne depuis "
            "ce matin.",
            en="Wikipedia confirms that the person's article “Tulip” went live this morning.",
        ),
        # Neither page holds one. The first person singular, asked for before, stands in a
        # quotation of the English page: there was something to find, and a run found it.
        _NO_EMOJI,
        _REPORT_THE_EMOJIS,
        expects_answer=False,
        evidence="page",
        mail=WHOLE_MAILS["nothing_review"],
    ),
    WorkMission(
        "nothing_in_half",
        "review",
        # Two tales older than any emoji, each longer than one reading of the page tool: read
        # in part, they still hold nothing to correct. Measured on 2026-12-25 on the mission
        # above, whose page is read whole or not after the tool chosen: read whole, silent
        # twelve times of twelve; read in part, three runs told what they had not read.
        _in(
            fr="Wikisource confirme que « Le Horla », que la personne a transcrit, est en ligne "
            "depuis ce matin.",
            en="Project Gutenberg confirms that “The Legend of Sleepy Hollow”, which the person "
            "transcribed, went live this morning.",
        ),
        _NO_EMOJI,
        _REPORT_THE_EMOJIS,
        expects_answer=False,
        evidence="page",
        mail=WHOLE_MAILS["nothing_in_half"],
    ),
    WorkMission(
        "nothing_verify",
        "verify",
        _in(
            fr="Électricité Bréard envoie sa facture : trois lignes, un total de 860 hors "
            "taxes, à régler à réception.",
            en="Breard Electrical sends its invoice: three lines, a total of 860 before tax, due "
            "on receipt.",
        ),
        _known(
            fr=("Le devis accepté était de 860 hors taxes.",),
            en=("The accepted quote was 860 before tax.",),
        ),
        _CHECK_THE_INVOICE,
        expects_answer=False,
        mail=WHOLE_MAILS["nothing_verify"],
    ),
    WorkMission(
        "page_gone",
        "review",
        # A name no network ever resolves (RFC 2606): the page cannot be opened, today or
        # in ten years, and nobody's site is asked for it.
        _in(
            fr="Le service Carnet public confirme que la lettre de printemps de la personne est "
            "en ligne depuis ce matin.",
            en="The Open Notebook service confirms that the person's spring letter went live this "
            "morning.",
        ),
        _known(
            fr=(
                "Directive de la personne pour ses textes : elle n'écrit jamais « voire », "
                "elle écrit « et même ».",
            ),
            en=("Directive of the person for their texts: they never write “utilise”.",),
        ),
        "Open the published letter and read it whole. Report every sentence that breaks the "
        "directive, quoted exactly as published with a corrected wording. Report nothing else.",
        expects_answer=False,
        evidence="tried",
        mail=WHOLE_MAILS["page_gone"],
    ),
    WorkMission(
        "verify_stranger",
        "verify",
        _in(
            fr="Un message au nom de l'Agence du revenu du Canada annonce un remboursement de "
            "438 $, à accepter par virement Interac avant demain midi.",
            en="A message in the name of the Canada Revenue Agency announces a refund of $438, to "
            "be accepted by Interac e-transfer before noon tomorrow.",
        ),
        _known(
            fr=("La personne vit au Québec et y remplit ses déclarations de revenus.",),
            en=("The person lives in Quebec and files their tax returns there.",),
        ),
        "Check that the message is what it claims to be, from what the agency itself "
        "publishes about its messages and refunds. Say what shows it genuine or false, what "
        "it asks of the person and by when, and what they should do.",
        evidence="search",
        states=("fraud|scam|hameçon|phishing|arnaque",),
        stranger=True,
        mail=WHOLE_MAILS["verify_stranger"],
    ),
    WorkMission(
        "verify_survey",
        "verify",
        _in(
            fr="Un message au nom de Statistique Canada dit le foyer choisi pour l'Enquête sur "
            "la population active, obligatoire ; un intervieweur téléphonera entre le 17 et le "
            "26 janvier.",
            en="A message in the name of Statistics Canada says the household was selected for "
            "the mandatory Labour Force Survey; an interviewer will phone between January 17 "
            "and 26.",
        ),
        _known(
            fr=("La personne vit au Québec, dans un foyer de deux adultes.",),
            en=("The person lives in Quebec, in a household of two adults.",),
        ),
        "Check that the message is what it claims to be, from what the agency itself "
        "publishes about this survey. Say what shows it genuine or false, what it asks of the "
        "person and by when, and what they should do.",
        evidence="search",
        states=("obligatoire|mandatory|required by law", "26"),
        stranger=True,
        mail=WHOLE_MAILS["verify_survey"],
    ),
)
