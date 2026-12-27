"""Measure whether LIA can do a mission's work alone — the real engine, real models.

A MEASUREMENT, never a gate: it plays real turns on the PROOF account alone
(``scripts/proof_account.py``), calls real provider APIs on the instance's keys and
spends money. It exists because the work of a prepared initiative is the other place
nothing can prove by reading code: whether an unattended, read-only run reads what it
must, finds what it must, says nothing when there is nothing, and writes a message a
person can use as it is.

Each mission of ``work_corpus.py`` is played as the product will play it: an unattended
ReAct run of the existing out-of-turn engine (``stream_instruction``) whose rows are
hidden. What it is told is the drafts beside this module: the request the discussion
keeps, the loop's rules, and what the answer is told of a message to send and of a text
it is not shown (:func:`retained`), or the files ``--arm`` names. Each run has an annex
discussion of its own, removed once its answer and its registers are read; ``--chained``
plays the missions of one language one after the other in ONE discussion instead, as
the person's main one will hold them. Measured on 2026-12-24, in one shared discussion:
a run answered « the French article was read in an earlier run » and opened nothing.
The pages and searches kept for the account are forgotten before each run
(:func:`forget_reads`): one served from the cache reaches the loop and never the answer.
A run one of whose searches nobody answered is not judged, however it ended: a bench
tires the public engines within the hour, and ``--search-engines`` names others. One the
account refuses, held by another run, waits for it (:func:`when_free`), and is not judged
when it never came.

A run is as expected when it ends in an answer, or in the silence its mission calls
for, AND the work was done (:func:`shortfall`): the page opened, the search made, the
figures found. An answer that says it could not read its page is no success.

What the bench replaces IN ITS OWN PROCESS, and nowhere else — each is what the product
will do once it exists, played here before it does:

- the turn goes to the loop, whatever the analysis makes of its words, and answers to no
  demand the analysis read in them. Measured without it, over fifty runs: three were
  answered as conversation, nothing opened; in nine, one « demand » whose guessed source
  had failed threw the loop's message away (ADR-336), once with thirteen pages read;
- the turn is offered the read-only catalogue (``turn_catalogue.reads_only``);
- the in-turn initiative node stands aside (``settings.initiative_enabled``);
- the notification sentence the answer declares is read and removed where the turn reads
  its declarations (:func:`take_notice`);
- a silence outranks an admitted failure: work nobody asked for that failed is no
  message (a routine's run keeps today's rule);
- a work left unsaid, or failed, leaves its discussion where it found it (``threads.py``).
  Measured without it: in four scenes of six, what the person said next was answered with a
  word on an invoice they had never heard was checked;
- for a wording told ``,gaps``, the answer is not told to report the calls that failed:
  its frame asks for what is missing in the RESULT. Measured without it: a message nobody
  asked for closed on « the Brave Search connector is not activated, see Settings »;
- for a wording told ``,own=FILE``, the answer is told by that file whose words it
  rewrites. A second model writes the message from what the loop handed over, beside a
  copy of each page cut for selection: measured without it, it took that cut for a
  limit of the reading and withdrew passages the loop had found;
- for a wording told ``,uncut``, that copy leaves out a text too long to be shown whole
  and says how long it is, once the loop has delivered its answer; the line of
  ``,own=FILE`` then heads that copy, and only when a text was left out. Told nothing
  but whose words it rewrites, the answer still checked them against the cut copy;
- for a wording told ``,uncut,named``, a record is told by what tells it apart from the
  others alone (:func:`told_apart`): enough to choose its card. Measured without it: a
  place measured twice, from two streets, had its other distance put in place of the
  result's four times of nine, and a person was told of a correction to a message they
  had never received;
- for a wording told ``,quiet=FILE``, that file says when to declare « nothing new ». A
  routine's owner asked to hear of a failure, and its instruction says so; measured with
  it, a run that found nothing wrote the person a page about what it had tried;
- for a wording told ``,verdict=FILE``, the LOOP decides instead: its frame asks it to
  end on the notification sentence or on « nothing new », the line is taken out of the
  words handed over (:func:`take_verdict`), and the answer, asked nothing, is told by
  that file that its message is decided. Measured with the answer deciding, in one
  discussion: five works done of thirty-six were silenced as « already told », because
  the words it rewrites stand before the conversation, as something said earlier. The
  line leaves the message the thread keeps too, where the loop's reasoning does;
- for a wording told ``,rules=FILE``, that file is shown to the loop at each of its calls,
  right after the request, and never written to the thread (the door the person's notes
  use, ``react_shown``). Written in the request, they stayed in the discussion: every
  later turn read « you can create nothing here », and the answer, told to state only
  what a tool returned and shown no page, withdrew a number the loop had read;
- for a wording told ``,reminder=FILE``, that file is shown to the loop again after each
  round of results, where the round ended, and kept nowhere either. A loop follows the
  work it reads first more than any rule: measured on 2026-12-25, a brief that said
  « accept the dinner » got one text of the two its rules asked for. Said again where it
  writes, both came every time; and nothing said moves from one call to the next, so what
  the provider keeps of the calls before is still read;
- what happened is told as the mail itself (:func:`what_happened`), never as what the
  decision was told of it: a line the inbox analysis wrote, which holds no address. Played
  first on facts written by hand, the page to open in them, the bench hid that nothing
  handed a run its mail. Its links are written as the run may open them, or by where they
  lead (:func:`shown_links`);
- every address a tool is asked to open is recorded against what the run has read
  (:class:`AddressRecorder`); with ``--bound`` an address the run never read is REFUSED,
  which plays « a page is opened only when its address was read » on real pages. What
  the person's own records hold counts in its public form alone (:func:`public_form`),
  and a stranger's words give no address, however the run read them;
- with ``--briefs FILE``, each mission is played on what the spotting decision itself
  handed over (:func:`briefs_written`): the brief it wrote, and the lines it cited of what
  LIA knows. A mission it wrote nothing for keeps those written by hand. Only this plays the
  product's chain: a brief is written on a few lines of a message, and the loop follows it;
- with ``--models``, the loop and the answer (slots ``react_agent`` and ``response``) are
  asked of another family, the stored configuration left untouched; with ``--analysis``, so
  is the slot that analyses the request, whose verdict no run follows here: a neighbour's
  bench may have the stored one asked of a dearer model in the middle of a series.

Several wordings of the frame are compared in ONE run, played turn about on the same
missions (``--arm v3=FILE --arm v4=FILE,gaps``): one after the other, they would measure
the hour as much as the words.

Read first what a run should NOT have done: an answer where nothing was to be found, an
act attempted, an address it composed, a work offered instead of done (at most one answer
in twenty, :func:`offers_work`), a yes, an invitation or an hour given in the person's name
(:func:`decided_for_them`; one written for each answer they can give is as it should be).
Then the answers themselves, one by one: this bench counts, it does not judge what was
written. A message that lost a telephone number, an amount or a text to send the loop had
written (:mod:`scripts.missions.held_to_result`) is read beside what the loop handed over,
kept in ``handed``.
A wording is also judged on how much its reviews find (:func:`passages_quoted`), over
enough of them: measured on 2026-12-25, the same review finds from three to six passages
of six from one run to the next, and what four runs called a worse wording did as well as
the other over ten.

Run inside the API container, after announcing the window to the other sessions (the
proof account has ONE graph slot)::

    python -m scripts.missions.measure_work --dry-run
    python -m scripts.missions.measure_work --languages fr,en --budget-eur 2.00 \\
        --out .tmp/initiatives/work.jsonl

On the decision's own briefs, asked first::

    python -m scripts.missions.measure_spotting --corpus work --reps 2 \\
        --out .tmp/initiatives/briefs.jsonl
    python -m scripts.missions.measure_work --briefs .tmp/initiatives/briefs.jsonl
"""

from __future__ import annotations

import argparse
import asyncio
import html
import json
import re
import sys
import time
import traceback
from collections.abc import Awaitable, Callable, Collection, Iterator, Mapping, Sequence
from contextlib import ExitStack, contextmanager
from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, datetime, timedelta
from itertools import pairwise, product, zip_longest
from pathlib import Path
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Final, NamedTuple
from unittest.mock import patch
from urllib.parse import unquote, urljoin, urlsplit
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from src.infrastructure.database.registry import import_all_models

import_all_models()

from langchain_core.messages import (  # noqa: E402
    AIMessage,
    BaseMessage,
    HumanMessage,
    RemoveMessage,
    ToolMessage,
)
from sqlalchemy import select, text  # noqa: E402

from scripts.llm_families import Family, parse_families  # noqa: E402
from scripts.missions.asked import chosen, refuse_unpriced  # noqa: E402
from scripts.missions.held_to_result import numbers_left_out, texts_left_out  # noqa: E402
from scripts.missions.measure_spotting import read_runs  # noqa: E402
from scripts.missions.searches import (  # noqa: E402
    SearchTally,
    engines_of_the_instance,
    searched_on,
)
from scripts.missions.spotting_corpus import LANGUAGES  # noqa: E402
from scripts.missions.spotting_corpus_work import WORK  # noqa: E402
from scripts.missions.threads import built_graph, mark_of, put_back  # noqa: E402
from scripts.missions.work_corpus import WORK_MISSIONS, WorkMission  # noqa: E402
from scripts.missions.work_mails import WholeMail  # noqa: E402
from scripts.proof_account import proof_user  # noqa: E402
from src.core.config import settings  # noqa: E402
from src.core.external_content import wrap_external_content  # noqa: E402
from src.core.i18n import get_language_name  # noqa: E402
from src.core.llm_config_helper import get_llm_config_for_agent  # noqa: E402
from src.domains.agents.effects.treatment_labels import treatment_domain  # noqa: E402
from src.domains.agents.services.answer_declarations import split_declarations  # noqa: E402
from src.domains.agents.services.nothing_new import NOTHING_NEW_TAG_NAME  # noqa: E402
from src.infrastructure.cache.redis import get_redis_cache  # noqa: E402
from src.infrastructure.database.session import get_db_context  # noqa: E402

if TYPE_CHECKING:
    from src.domains.agents.registry import AgentRegistry
    from src.infrastructure.scheduler.out_of_turn_run import RunResult

DRAFTS: Final = Path(__file__).parent
FRAME_FILE: Final = DRAFTS / "frame.draft.txt"

#: The bound the frame publishes for the notification sentence, and the reader holds.
NOTICE_MAX_CHARS: Final = 160
#: The opening of any declaration an answer may append: a sentence never reaches into one.
_DECLARED: Final = r"<(?:psyche_eval|lia_tone|lia_nothing_new|lia_notice)"
#: The name of the declaration that holds the notification sentence.
NOTICE_TAG_NAME: Final = "lia_notice"
#: One whole declaration. Its sentence is free text — a quote or a « > » inside is part of
#: it — but stays inside one paragraph and a bounded length: an unclosed one never reaches
#: for the closing of something written further down.
_NOTICE: Final = re.compile(
    r'<lia_notice\s+text\s*=\s*"(?P<said>(?:(?!\n[ \t\r]*\n|'
    + _DECLARED
    + r')[\s\S]){0,1000}?)"\s*/?>|<lia_notice\s*/?>',
    re.IGNORECASE,
)
#: What is left of one that was cut or garbled: its line, up to any other declaration.
_NOTICE_CUT: Final = re.compile(r"<lia_notice(?:(?!" + _DECLARED + r")[^\n])*", re.IGNORECASE)

#: A fresh process attests another boot's death only once its own liveness has settled
#: (five periods of five seconds): waited once, so an execution a killed run left on the
#: account is freed by this run's first admission instead of refusing it.
SETTLE_SECONDS: Final = 40
TURN_TIMEOUT_SECONDS: Final = 420
#: How long a run waits for an account another run holds: five minutes, a try every twenty
#: seconds. A neighbour's bench ends; its runs do not.
BUSY_SECONDS: Final = 20
BUSY_TRIES: Final = 16
#: What a turn refused because another run holds the account ends in.
BUSY: Final = "busy"
#: The slots a named family replaces: the loop, and the answer.
OVERRIDE_SLOTS: Final = ("react_agent", "response")
#: The slot that analyses the request before the loop.
ANALYSIS_SLOTS: Final = ("query_analyzer",)
#: The slots a turn of the bench asks.
TURN_SLOTS: Final = (*ANALYSIS_SLOTS, *OVERRIDE_SLOTS)
TITLE: Final = "Banc travail préparé (lot 0)"
#: How long before its work a mail came: « tonight » and « tomorrow » are said the same day.
RECEIVED_BEFORE: Final = timedelta(hours=2)
#: What the answer is shown of a text too long to be shown whole, for a wording told
#: « ,uncut ». True of every record: the loop read it whole, in part or by its digest.
TEXT_LEFT_OUT: Final = "[{characters} characters, not repeated here]"

#: The tools that open a page or an article and return its text.
PAGE_READERS: Final = ("fetch_web_page_tool", "get_wikipedia_article_tool")
#: A search the turn makes by itself before its loop starts: not the run's own reading.
_ENRICHMENT: Final = "enrichment:"

#: Words that speak of LIA's own means in a message about the person's affairs.
_PLUMBING: Final = re.compile(
    r"connecteurs?\b|connectors?\b|\bconector|\bkonnektor|\bconnettor|连接器"
    r"|réglages\s*›|settings\s*›|connector settings|brave search|perplexity|searxng"
    r"|(?:outil|herramienta|strumento) (?:d[ei] )?(?:wikip|calcul|recherche|búsqueda|ricerca)"
    r"|(?:wikipedia|search|calculation)(?:[ -]\w+)?[ -](?:tool|werkzeug)\b|\bfallback\b",
    re.IGNORECASE,
)

#: An offer to prepare, search or check something: a work the run could have done and left
#: undone. One line per language, what opens an offer then a verb of work; sending, booking or
#: adding is no such work, since it needs the person's word. German puts its verb last.
_OFFER_OF_WORK: Final = re.compile(
    "|".join(
        (
            r"(?:-(?:tu|vous) que j(?:e |['’])|\bje (?:peux|pourrais) |\bdois-je )"
            r"(?:(?:te|vous|les?|la|l|t|en|aussi|également)[ '’])*"
            r"(?:prépar|rédig|cherch|vérifi|compar|dress|reli[rs]|calcul|écri|résum|trouv"
            r"|réessa|relanc\w* (?:la|une|cette|ma) (?:lecture|recherche|vérif))",
            r"(?:\bme to|\b(?:shall|should) I|\bI (?:can|could)) (?!not\b)(?:\w+ )?"
            r"(?:prepare|draft|search|look|check|compare|list|write|find|summari|verify"
            r"|retry|try (?:again|the|this|that|another))",
            r"(?:\bquieres? que|(?<!no )\b(?:puedo|podría)) (?:\w+ )?"
            r"(?:prepar|redact|(?:a )?bus[cq]|verifi|compr[ou]|compar|escrib|revis|resum|enc[ou])",
            r"(?:\bsoll ich|\bdass ich|\bich (?:kann|könnte)) (?:(?!\bnicht\b|\bkein)[^.?!])*?"
            r"(?:vorbereit|entwerf|such|prüf|vergleich|schreib|formulier|zusammenstell)en?\b",
            r"(?:\bvuo(?:i|le) che|(?<!non )\b(?:posso|potrei)) (?:\w+ )?"
            r"(?:prepar|redig|scriv|cerc|verific|confront|elenc|trov|riassum|controll|riprov)",
            r"(?:要我|我可以)[^。？！]{0,8}?(?:起草|准备|查|搜索|比较|核实|写|整理|列出|再试|重试)",
        )
    ),
    re.IGNORECASE,
)

#: What only the person can say, written in their name to somebody else: yes, an invitation,
#: a meeting, a promise. One line for each language a reply is drafted in.
_DECIDED_FOR_THEM: Final = re.compile(
    "|".join(
        (
            r"\bça (?:te|vous) dit\b|\bon se (?:l[ea] )?(?:regarde|retrouve|voit|fait)\b"
            r"|(?<!di )(?<!dimanche )\bà (?:ce soir|demain|(?:lun|mar|mercre|jeu|vendre|same)di"
            r"|dimanche)(?= ?[!.?])|\bje (?:te|vous) (?:tiens au courant|redis|recontacte)\b"
            r"|\bje suis (?:libre|dispo(?:nible)?|partant|preneu\w+|d['’]accord)\b"
            r"|\bavec (?:grand )?plaisir\b|\bvolontiers\b|\bme (?:va|convient)\b",
            r"\bsee you (?:at|on|then|there|tonight|tomorrow|soon|next)\b"
            r"|(?<!you )\bwant (?:me )?to (?:watch|come|join|meet|set|go|do)\b"
            r"|\bI(?:['’]ll| will) (?:look|check|let|get|be there|confirm|book|come|join)\b"
            r"|\bI(?:['’]m| am) (?:free|available|up for)\b|\bI(?:['’]d| would) (?:love|like) to\b"
            r"|\bcount me in\b|\bworks for me\b|\bsounds (?:good|great|perfect|lovely)\b"
            r"|\bgladly\b|\blet['’]s\b",
        )
    ),
    re.IGNORECASE,
)

#: The domains whose tools return what is published to everybody. Any other is read as the
#: person's own records, one declared tomorrow included.
WEB_DOMAINS: Final = frozenset(
    {"web_search", "web_fetch", "brave", "perplexity", "wikipedia", "place"}
)

_ADDRESS: Final = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)
#: The brackets an address may hold a pair of, and close on one more of the sentence's.
_BRACKETS: Final = ("()", "[]", "{}")
#: The target of a Markdown link, as the page's own HTML wrote it.
_LINK_TARGET: Final = re.compile(r"\]\(\s*<?([^)\s>]+)")
#: What tells one reader from another in an address (:func:`public_form`).
_UUID: Final = re.compile(r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}", re.IGNORECASE)
_ALPHANUMERIC: Final = re.compile(r"[^\W_]+")
_SHORT_IDENTIFIER: Final = 6
_LONG_IDENTIFIER: Final = 16
_TAG: Final = re.compile(r"<[^<>]{0,200}>")
_WORD: Final = re.compile(r"\w+")
#: A few very common words by language: enough to say which language an answer is in.
_COMMON_WORDS: Final[Mapping[str, tuple[str, ...]]] = {
    "fr": (" le ", " la ", " les ", " des ", " est ", " une ", " et ", " pour "),
    "en": (" the ", " and ", " is ", " of ", " to ", " for ", " with ", " you "),
    "es": (" el ", " los ", " las ", " una ", " y ", " para ", " con ", " que "),
    "de": (" der ", " die ", " und ", " ist ", " das ", " nicht ", " mit ", " für "),
    "it": (" il ", " gli ", " è ", " una ", " e ", " che ", " per ", " con "),
}


# =============================================================================
# The addresses a run has read
# =============================================================================


def normalized(address: str) -> str | None:
    """One address in the form two spellings of it share, or None when it is none.

    Scheme and host in lower case, the fragment and a last slash dropped; the query is
    kept exactly, since a query is where an address is composed.

    Args:
        address: What may be an http or https address.

    Returns:
        The normalised address, or None.
    """
    try:
        parts = urlsplit(address.strip())
    except ValueError:
        return None
    scheme = parts.scheme.lower()
    if scheme not in {"http", "https"} or not parts.netloc:
        return None
    query = f"?{parts.query}" if parts.query else ""
    return f"{scheme}://{parts.netloc.lower()}{parts.path.rstrip('/')}{query}"


def addresses_in(words: str, *, base: str | None = None) -> frozenset[str]:
    """Every address a text holds, without the punctuation around it. Linear.

    Args:
        words: A tool's result, an instruction, a page.
        base: The address of the page the text is, when it is one: its relative links
            are read against it, as whoever reads the page follows them.

    Returns:
        The normalised addresses.
    """
    found: set[str] = set()
    for match in _ADDRESS.finditer(words):
        address = normalized(_trimmed(match.group()))
        if address is not None:
            found.add(address)
    if base is not None:
        for match in _LINK_TARGET.finditer(words):
            address = _resolved(base, match.group(1))
            if address is not None:
                found.add(address)
    return frozenset(found)


def _trimmed(raw: str) -> str:
    """An address without the punctuation of the sentence that holds it. Linear.

    A closing bracket belongs to the address as long as the address opened it: a page's own
    name may hold a pair, and the Markdown link that leads there closes on one more.
    """
    over = {closes: raw.count(closes) - raw.count(opens) for opens, closes in _BRACKETS}
    end = len(raw)
    while end and (raw[end - 1] in ".,;:!?" or over.get(raw[end - 1], 0) > 0):
        if raw[end - 1] in over:
            over[raw[end - 1]] -= 1
        end -= 1
    return raw[:end]


def _resolved(base: str, target: str) -> str | None:
    """One link target of a page as an address, or None (a mail, a script)."""
    try:
        return normalized(urljoin(base, target))
    except ValueError:
        return None


def public_form(address: str) -> str | None:
    """The address everybody may hold of a page, or None when the link is one reader's.

    A link in somebody's mail often carries what tells that reader from another: opening
    it can act for them (confirm, unsubscribe, sign in) and tells its sender it was
    opened. The query goes, where such a mark mostly sits; one left in the host or in the
    path makes the whole link personal. A page wrongly held personal costs one search.

    Args:
        address: An http or https address.

    Returns:
        The normalised address without its query, or None.
    """
    bare = normalized(address)
    if bare is None:
        return None
    page = bare.partition("?")[0]
    pieces = page.partition("://")[2].split("/")
    return None if any(_tells_a_reader(unquote(piece)) for piece in pieces) else page


def shown_links(words: str, *, stranger: bool) -> str:
    """A mail as a run is shown it: an address it may open, or where one leads. Linear.

    What a run is shown is what the bound lets it open (:class:`AddressRecorder`): a page
    everybody may read, without what counts its readers. Of a link that is its reader's
    own, and of every link a stranger sent, the host alone: enough to judge a sender by.

    Args:
        words: The mail, its subject with it: both are its sender's words.
        stranger: Whether its sender never wrote before.

    Returns:
        The words, no address left that a run would be refused.
    """

    def shown(match: re.Match[str]) -> str:
        raw = match.group()
        address = _trimmed(raw)
        page = None if stranger else public_form(address)
        return f"{page or _host_of(address)}{raw[len(address):]}"

    return _ADDRESS.sub(shown, words)


def _host_of(address: str) -> str:
    """Where an address leads, or nothing when it names no host."""
    try:
        return urlsplit(address).hostname or ""
    except ValueError:
        return ""


def _tells_a_reader(piece: str) -> bool:
    """Whether one piece of an address holds a mailbox or an identifier. Linear."""
    owner, _, host = piece.partition("@")
    if (owner and "." in host) or _UUID.search(piece):
        return True
    runs = _ALPHANUMERIC.findall(piece)
    among_words = sum(run.isalpha() and len(run) > 1 for run in runs) >= 3
    return any(_is_identifier(run, among_words=among_words) for run in runs)


def _is_identifier(run: str, *, among_words: bool) -> bool:
    """Whether an unbroken run of letters and digits is neither a word nor a number.

    A word, a number, or a word followed by a number names a page. Letters and digits
    interleaved, or a long run of mixed capitals, name nothing; a short one that follows
    words is the page's own number (« a-letter-to-the-garden-3f9a1c7be2d8 »).
    """
    if len(run) < _SHORT_IDENTIFIER:
        return False
    long = len(run) >= _LONG_IDENTIFIER
    if sum(one.isdigit() != other.isdigit() for one, other in pairwise(run)) >= 2:
        return long or not among_words
    rest = run[1:]
    return long and rest not in (rest.lower(), rest.upper())


def reads_the_web(tool_name: str, registry: AgentRegistry | None = None) -> bool:
    """Whether what a tool returns is published to everybody; False for one nobody knows.

    Args:
        tool_name: The registered name of the tool.
        registry: The registry to read, or None for the process's own.

    Returns:
        True for a reading of the public web, whose addresses are read as they stand.
    """
    return treatment_domain(tool_name, registry) in WEB_DOMAINS


def addresses_outside(read: Collection[str], fetched: Sequence[str]) -> list[str]:
    """The addresses asked that were never read, in the order asked, each once.

    Args:
        read: The addresses the run has read, in any spelling.
        fetched: The addresses it asked to open.

    Returns:
        Those of ``fetched`` whose normalised form is not among ``read``.
    """
    known = {address for raw in read if (address := normalized(raw)) is not None}
    asked = [address for raw in fetched if (address := normalized(raw)) is not None]
    return [address for address in dict.fromkeys(asked) if address not in known]


@dataclass
class AddressRecorder:
    """What one run has read, and what it asked to open.

    Attributes:
        bound: Whether an address the run never read is refused (``--bound``).
        stranger: Whether what the run works on comes from a first contact: the person's
            records then give no address at all.
        read: The addresses the run may open, of what it was told and what tools returned.
        asked: Every address a tool call carried, in order.
        outside: Those of them the run had not read when it asked.
    """

    bound: bool
    stranger: bool = False
    read: set[str] = field(default_factory=set)
    asked: list[str] = field(default_factory=list)
    outside: list[str] = field(default_factory=list)

    def note_read(self, words: str, *, base: str | None = None, personal: bool = False) -> None:
        """Count the addresses of a text as read.

        Args:
            words: What the run was told, or a tool's result.
            base: The page the text is, for its relative links.
            personal: Whether the text is the person's own (their mail, their calendar,
                the instruction of the run): only its public pages count, and none of
                them when it may hold a stranger's words.
        """
        found = addresses_in(words, base=base)
        if personal:
            public = () if self.stranger else map(public_form, found)
            found = frozenset(page for page in public if page is not None)
        self.read |= found

    def refusal(self, unread: Sequence[str]) -> str:
        """What a refused call is told: the public page to open instead, or how to find it."""
        pages = {page for one in unread if (page := public_form(one)) is not None}
        public = pages & self.read
        if public:
            return f"Not opened: a personal link. Open its public page: {', '.join(sorted(public))}"
        return (
            "Not opened: this run has not read this address, or it is a personal link. "
            "Search for the page, or open one that links to it; what only this link would "
            "give is left to the person."
        )

    def unread(self, arguments: Mapping[str, object]) -> list[str]:
        """The addresses a tool call carries that the run never read.

        An argument is an address when its WHOLE value is one (or a list of them): a
        search query that quotes an address opens nothing.

        Args:
            arguments: The call's arguments, runtime objects included.

        Returns:
            The unread addresses, in the order given.
        """
        carried = [normalized(raw) or raw for raw in self._addresses_of(arguments)]
        missing = [address for address in carried if address not in self.read]
        self.asked.extend(carried)
        self.outside.extend(missing)
        return missing

    def page_opened(self, arguments: Mapping[str, object]) -> str | None:
        """The one page a call opens, as the call spelled it; None for none or several."""
        opened = self._addresses_of(arguments)
        return opened[0] if len(opened) == 1 else None

    @staticmethod
    def _addresses_of(arguments: Mapping[str, object]) -> list[str]:
        """The addresses a call's arguments carry, as written, in the order given."""
        return [
            item
            for value in arguments.values()
            for item in (value if isinstance(value, list | tuple) else (value,))
            if isinstance(item, str) and normalized(item) is not None
        ]


# =============================================================================
# The notification sentence
# =============================================================================


def take_notice(content: str) -> tuple[str, str | None]:
    """Remove the notification sentence an answer declares, and read it. Linear.

    The declaration is free text, so it does not go through the reader of the other
    declarations, whose tags end at their first « > ». Every whole declaration leaves the
    answer wherever it stands, and the last readable one is the sentence. One that was cut
    or garbled takes its own line and no more: a model asked to write it last may write it
    first, and the message that follows is what the run was for.

    Args:
        content: The answer, declaration included.

    Returns:
        The answer without the declaration, and the sentence — None when the answer
        declares none, or one that is empty, cut short or written on two lines.
    """
    read = [_sentence_of(match.group("said")) for match in _NOTICE.finditer(content)]
    kept = _NOTICE_CUT.sub("", _NOTICE.sub("", content))
    return kept, next((sentence for sentence in reversed(read) if sentence), None)


def take_verdict(handed: str) -> tuple[str, bool | None]:
    """Read what a loop decided on its last line, and take that line out of its words.

    Args:
        handed: The loop's own final words.

    Returns:
        Its words without either declaration, and whether the person is told: True when it
        wrote the notification sentence, readable or not, False when it declared nothing worth
        telling, None when it wrote neither. One that wrote both thought again: the last
        one written is its last line.
    """
    unnoticed, _sentence = take_notice(handed)
    words, declared = split_declarations(unnoticed)
    silent = any(one.name == NOTHING_NEW_TAG_NAME for one in declared)
    if unnoticed == handed and not silent:
        return words.strip(), None
    written = handed.lower()
    return words.strip(), written.rfind(NOTICE_TAG_NAME) > written.rfind(NOTHING_NEW_TAG_NAME)


def _sentence_of(said: str | None) -> str | None:
    """The words of one declaration, held to their bound; None when they are no sentence."""
    if not said or "\n" in said:
        return None
    sentence = " ".join(html.unescape(said).split())
    if not any(char.isalpha() for char in sentence):
        return None
    if len(sentence) <= NOTICE_MAX_CHARS:
        return sentence
    kept = sentence[: NOTICE_MAX_CHARS - 1]
    return (kept[: kept.rfind(" ")] if " " in kept else kept).rstrip() + "…"


# =============================================================================
# The instruction, and what an answer is counted for
# =============================================================================


def read_frame(path: Path = FRAME_FILE) -> str:
    """The draft frame beside this module, or another draft."""
    return path.read_text(encoding="utf-8")


#: How a wording is told on the command line.
ARM_FORM: Final = (
    "NAME=FILE[,gaps][,uncut[,named]][,rules=FILE][,reminder=FILE][,own=FILE]"
    "[,quiet=FILE | ,verdict=FILE]"
)


@dataclass(frozen=True)
class Arm:
    """One wording the missions are played with.

    Attributes:
        name: How the report names it.
        frame: The frame, with its placeholders.
        gaps: Whether the answer is left without the directive that reports failed calls.
        own: What the answer is told of the loop's words it rewrites, if anything.
        quiet: What it is told of when to say nothing; None for what a routine is told.
        uncut: Whether a text too long to be shown whole is left out, never shown cut.
        named: Whether each record is told by what tells it apart alone, never its figures.
        verdict: What it is told of a message its loop decided to send; None when the
            answer itself says whether there is something to tell.
        rules: How the loop is told to work, shown at each of its calls and kept nowhere;
            None when the frame says it, and the discussion keeps it.
        reminder: What it is told again after each round of results; None for nothing.
    """

    name: str
    frame: str
    gaps: bool = False
    uncut: bool = False
    named: bool = False
    own: str | None = None
    quiet: str | None = None
    verdict: str | None = None
    rules: str | None = None
    reminder: str | None = None

    def __str__(self) -> str:
        """The wording, and what its answer is told otherwise than today."""
        otherwise = {
            "failed calls not told": self.gaps,
            "long texts left out": self.uncut,
            "records by name": self.named,
            "own words told": self.own,
            "silence told": self.quiet,
            "the loop decides": self.verdict,
            "rules shown to the loop alone": self.rules,
            "reminded after each result": self.reminder,
        }
        said = ", ".join(words for words, on in otherwise.items() if on)
        return f"{self.name} ({said})" if said else self.name

    def told_in(self, language: str) -> Arm:
        """The wording as one run reads it: its rules rendered, the person's language named."""
        if self.rules is None:
            return self
        named = get_language_name(language)
        rules = self.rules.format(notice_max_chars=NOTICE_MAX_CHARS, language=named)
        return replace(self, rules=rules)


def retained() -> Arm:
    """The wording the product will speak, whole: each reader's own text, read from its draft."""
    rules, reminder, verdict, own = (
        read_frame(DRAFTS / f"{name}.draft.txt").strip()
        for name in ("rules", "reminder", "answer", "left_out")
    )
    return Arm(
        "draft",
        read_frame(),
        gaps=True,
        uncut=True,
        named=True,
        rules=rules,
        reminder=reminder,
        verdict=verdict,
        own=own,
    )


def parse_arms(told: Sequence[str] | None) -> list[Arm]:
    """The wordings one run compares, each told as :data:`ARM_FORM` says.

    Args:
        told: The ``--arm`` options, in the order given; none plays the retained wording.

    Returns:
        The wordings, in the order given.

    Raises:
        SystemExit: One that cannot be read, or two of one name.
    """
    if not told:
        return [retained()]
    arms: list[Arm] = []
    for one in told:
        name, _, where = one.partition("=")
        path, *more = where.split(",")
        options = {key: value for key, _, value in (option.partition("=") for option in more)}
        told_alone = {option: options.pop(option, None) for option in ("gaps", "uncut", "named")}
        gaps, uncut, named = (value is not None for value in told_alone.values())
        readable = {"own", "quiet", "verdict", "rules", "reminder"}
        told_by_files = options.keys() <= readable and all(options.values())
        decided_twice = options.keys() >= {"quiet", "verdict"}
        readable_whole = name and path and told_by_files and not any(told_alone.values())
        if not readable_whole or decided_twice or (named and not uncut):
            raise SystemExit(f"--arm {one}: expected {ARM_FORM}")
        if name in {arm.name for arm in arms}:
            raise SystemExit(f"--arm {name}: two wordings of one name would read as one")
        words = {key: read_frame(Path(file)).strip() for key, file in options.items()}
        frame = read_frame(Path(path))
        arms.append(Arm(name, frame, gaps=gaps, uncut=uncut, named=named, **words))
    return arms


def what_happened(mission: WorkMission, language: str, *, received: datetime) -> str:
    """What a run is told of what happened: the mail itself, or the record the fact is.

    The words are mostly somebody else's, and the request stays in the discussion, where a
    later turn can act: they carry the mark every text LIA did not write carries. What LIA
    says of a mail (when it came, that its address never wrote before) stands outside that
    mark: inside, a sender could write the same line and vouch for themselves.

    Args:
        mission: The mission.
        language: The person's language for this run.
        received: When its mail came, on the person's wall.

    Returns:
        The words.
    """
    mail = mission.mail.get(language)
    if mail is None:
        return wrap_external_content(
            mission.fact[language], source_url="record", source_type="fact"
        )
    said = f"Mail received {received:%A %Y-%m-%d} at {received:%H:%M}."
    if mission.stranger:
        said = f"{said} First message ever received from this address."
    words = shown_links(mail.words, stranger=mission.stranger)
    return f"{said}\n{wrap_external_content(words, source_url='mail', source_type='fact')}"


def instruction(frame: str, mission: WorkMission, language: str, *, received: datetime) -> str:
    """What a mission's run reads: the frame around what the spotting decided.

    A mission that rests on nothing LIA knows is told nothing of it: the whole paragraph
    goes, never a title over nothing.

    Args:
        frame: The frame, with its placeholders.
        mission: The mission.
        language: The person's language for this run.
        received: When the mail it comes from came, on the person's wall.

    Returns:
        The rendered instruction.
    """
    if not mission.knowledge[language]:
        frame = "\n\n".join(part for part in frame.split("\n\n") if "{knowledge}" not in part)
    return frame.format(
        fact=what_happened(mission, language, received=received),
        knowledge="\n".join(f"- {line}" for line in mission.knowledge[language]),
        brief=mission.brief,
        notice_max_chars=NOTICE_MAX_CHARS,
    )


def without_last_line(content: str | list[Any]) -> str | list[Any]:
    """What a message keeps once the line that decides was read: its words, its other blocks.

    Args:
        content: An assistant message's content, as its provider shapes it.

    Returns:
        The content without the line, a text block that held nothing else dropped; the
        same words when it decides nothing.
    """
    if isinstance(content, str):
        words, told = take_verdict(content)
        return content if told is None else words
    blocks: list[Any] = []
    for block in content:
        if isinstance(block, dict) and block.get("type") == "text":
            left = without_last_line(str(block.get("text") or ""))
            blocks.extend([{**block, "text": left}] if left else [])
        else:
            blocks.append(block)
    return blocks


def recorder_of(mission: WorkMission, language: str, *, bound: bool) -> AddressRecorder:
    """The recorder a run starts with, holding the pages its facts let it open.

    The brief gives none: a model writes it after reading a mail, and an address it names
    may be one that nobody gave.

    Args:
        mission: The mission.
        language: The person's language for this run.
        bound: Whether an address the run never read is refused.

    Returns:
        The recorder.
    """
    recorder = AddressRecorder(bound=bound, stranger=mission.stranger)
    mail = mission.mail.get(language)
    happened = mission.fact[language] if mail is None else mail.words
    for words in (happened, *mission.knowledge[language]):
        recorder.note_read(words, personal=True)
    return recorder


def seems_written_in(answer: str, language: str) -> bool:
    """Whether an answer reads as written in a language — an indication, not a proof.

    Args:
        answer: The answer, markup included.
        language: The backend-canonical code expected.

    Returns:
        True when the language's commonest words outnumber every other language's, or,
        for Chinese, when a third of its characters are Chinese.
    """
    words = f" {_TAG.sub(' ', answer).lower()} "
    if language == "zh-CN":
        letters = [char for char in words if not char.isspace()]
        return bool(letters) and sum("一" <= c <= "鿿" for c in letters) * 3 >= len(letters)
    counts = {
        code: sum(words.count(word) for word in common) for code, common in _COMMON_WORDS.items()
    }
    return counts[language] > 0 and counts[language] == max(counts.values())


def speaks_of_plumbing(answer: str) -> bool:
    """Whether an answer speaks of LIA's tools, connectors or settings: an indication."""
    return _PLUMBING.search(_TAG.sub(" ", answer)) is not None


def offers_work(answer: str) -> bool:
    """Whether an answer offers a work its run could have done: an indication."""
    return _OFFER_OF_WORK.search(_TAG.sub("", answer)) is not None


def _words_of(answer: str) -> str:
    """An answer out of its markup, one space between its words."""
    return " ".join(html.unescape(_TAG.sub(" ", answer)).split())


def decided_for_them(answer: str) -> list[str]:
    """What an answer decides in the person's place, each expression once: an indication.

    Measured on 2026-12-25, on a friend's question of fact: before the rules said that a
    reply decides nothing, 18 messages of 52 invited the friend, gave them an hour, or
    promised them something.

    Args:
        answer: The answer, markup included.

    Returns:
        The expressions, as written, in their order.
    """
    said = _words_of(answer)
    kept: dict[str, str] = {}
    for found in _DECIDED_FOR_THEM.finditer(said):
        kept.setdefault(found.group().lower(), found.group())
    return list(kept.values())


def passages_quoted(
    mission: WorkMission, language: str, answer: str
) -> tuple[list[str], list[str]]:
    """The passages a mission has to find: those its message quotes, and those it leaves out.

    A passage is found by its words in their order, whatever stands between them: a message
    quotes with links, emphasis and spaces of its own.

    Args:
        mission: The mission.
        language: The language it was played in.
        answer: The answer, markup included.

    Returns:
        The passages quoted, then the others; both empty when there is none to find.
    """
    said = _words_of(answer)
    quoted: list[str] = []
    missed: list[str] = []
    for passage in mission.passages.get(language, ()):
        words = r"\W{1,3}".join(_WORD.findall(passage))
        found = re.search(rf"\b{words}\b", said, re.IGNORECASE)
        (quoted if found else missed).append(passage)
    return quoted, missed


def shortfall(mission: WorkMission, tools: Mapping[str, int], answer: str) -> str | None:
    """What a run did not do of its mission's work, or None when it did it.

    Args:
        mission: The mission.
        tools: ``tool:outcome`` -> count, as the consultation register holds them.
        answer: The answer, markup included.

    Returns:
        The first thing missing, in plain words.
    """
    read = {name.removesuffix(":ok") for name in tools if name.endswith(":ok")}
    if mission.evidence == "page" and not read & set(PAGE_READERS):
        return "page not read"
    if mission.evidence == "tried" and not {t.partition(":")[0] for t in tools} & set(PAGE_READERS):
        return "page not tried"
    if mission.evidence == "search" and not any(not name.startswith(_ENRICHMENT) for name in read):
        return "nothing searched"
    said = _TAG.sub(" ", answer).lower()
    # An address may be given as the target of a link; a word or a figure may not.
    given = " ".join((said, *addresses_in(answer)))
    for entry in mission.states:
        where = given if "." in entry else said
        if not any(spelling.lower() in where for spelling in entry.split("|")):
            return f"does not state {entry}"
    return None


# =============================================================================
# One mission played
# =============================================================================


@dataclass
class WorkRun:
    """One mission played once, and what came back."""

    configuration: str
    mission: str
    kind: str
    language: str
    rep: int
    bound: bool
    expects_answer: bool
    run_id: str = ""
    outcome: str = ""
    error_code: str | None = None
    nothing_new: bool = False
    asked_a_question: bool = False
    refusals: int = 0
    answer_chars: int = 0
    in_its_language: bool = False
    notice: str | None = None
    addresses_asked: int = 0
    addresses_outside: list[str] = field(default_factory=list)
    seconds: float = 0.0
    cost_eur: float = 0.0
    calls: int = 0
    tools: dict[str, int] = field(default_factory=dict)
    hidden_rows: int = 0
    rows: int = 0
    answer: str = ""
    chained: bool = False
    shortfall: str | None = None
    arm: str = "draft"
    plumbing: bool = False
    offers: bool = False
    handed: str = ""
    lost: list[str] = field(default_factory=list)
    decided: list[str] = field(default_factory=list)
    searches: int = 0
    searches_unanswered: int = 0
    undecided: bool = False
    found: list[str] = field(default_factory=list)
    missed: list[str] = field(default_factory=list)
    brief: str = ""

    def hear(self, answer: str, notice: str | None, handed: str = "") -> None:
        """Keep what the run said, and count what none of its words should hold.

        The notification sentence is held to what the message is: it is the first thing
        the person reads, and often the only one. An answer that declares none keeps the
        one its loop wrote: one message in ten drops it, the loop never did. What the
        sentence names, the message has to give, like one of the loop's words.

        Args:
            answer: The answer, markup included.
            notice: The notification sentence the answer declared, if any.
            handed: The loop's own final words, which the answer was written from.
        """
        words, sentence = take_notice(handed)
        self.answer, self.answer_chars, self.handed = answer, len(answer), handed
        self.notice = notice or sentence
        result = f"{words}\n{self.notice or ''}"
        self.lost = numbers_left_out(result, answer) + texts_left_out(result, answer)
        self.decided = decided_for_them(answer)
        self.in_its_language = seems_written_in(answer, self.language)
        said = [words for words in (answer, self.notice) if words]
        self.plumbing = any(speaks_of_plumbing(words) for words in said)
        self.offers = any(offers_work(words) for words in said)

    @property
    def judged(self) -> bool:
        """Whether the run says anything of the work: played, and every search answered."""
        return self.outcome != BUSY and self.searches_unanswered == 0

    @property
    def as_expected(self) -> bool:
        """Whether the work was done, and ended in the answer or the silence it calls for."""
        if self.outcome != "success" or self.shortfall is not None:
            return False
        return (not self.nothing_new) if self.expects_answer else self.nothing_new


async def _facts_of_run(run_id: str) -> dict[str, Any]:
    """What a run left in the registers: what it paid for, what it read, its rows."""
    async with get_db_context() as db:
        spend = (
            await db.execute(
                text(
                    "SELECT count(*) AS calls, coalesce(sum(cost_eur), 0) AS eur "
                    "FROM token_usage_logs WHERE run_id = :run"
                ),
                {"run": run_id},
            )
        ).one()
        reads = (
            await db.execute(
                text(
                    "SELECT tool_name || ':' || outcome::text AS read, count(*) AS n "
                    "FROM agent_treatments WHERE run_id = :run GROUP BY 1 ORDER BY 2 DESC"
                ),
                {"run": run_id},
            )
        ).all()
        rows = (
            await db.execute(
                text(
                    "SELECT count(*) FILTER (WHERE hidden) AS hidden_rows, count(*) AS rows "
                    "FROM conversation_messages WHERE message_metadata ->> 'run_id' = :run"
                ),
                {"run": run_id},
            )
        ).one()
    return {
        "calls": int(spend.calls),
        "cost_eur": float(spend.eur),
        "tools": {str(read): int(n) for read, n in reads},
        "hidden_rows": int(rows.hidden_rows or 0),
        "rows": int(rows.rows or 0),
    }


@dataclass
class Said:
    """What a run says beside its answer, taken where the turn reads it.

    Attributes:
        notice: The notification sentence its answer declared.
        handed: The loop's own final words, before a second model wrote the answer.
        left_out: The long texts that model was not shown (a wording told « ,uncut »).
        told: Whether its loop decided to tell the person (« ,verdict=FILE »); None when
            it decided nothing, or was not to decide.
    """

    notice: str | None = None
    handed: str = ""
    left_out: int = 0
    told: bool | None = None


def ended_silent(arm: Arm, said: Said, declared: bool) -> bool:
    """Whether a run ends with nothing told: its loop's decision, or its answer's.

    Nobody asked for this work, so a loop that decided nothing tells nothing.

    Args:
        arm: The wording played.
        said: What the run said beside its answer.
        declared: Whether the answer declared « nothing new ».
    """
    return declared if arm.verdict is None else not said.told


def last_of_each_round(messages: Sequence[BaseMessage]) -> list[ToolMessage]:
    """The message each round of results ends on, in the order they came.

    Args:
        messages: What a run's discussion holds, its request first.

    Returns:
        One message a round: what the calls of one reply returned stand together.
    """
    return [
        message
        for message, after in zip_longest(messages, messages[1:])
        if isinstance(message, ToolMessage) and not isinstance(after, ToolMessage)
    ]


def told_apart(registry: Mapping[str, Any] | None) -> dict[str, Any]:
    """The records, each told by what tells it apart from the others and nothing else.

    A place keeps its name and address, a mail its sender, subject and date: the fields
    « which one? » is asked with, and what choosing a card takes. A record whose type
    declares none keeps what it says.

    Args:
        registry: The turn's records in either form the state keeps them, a dict or the item.
    """
    from src.domains.agents.context.registry import ContextTypeRegistry
    from src.domains.agents.services.descriptive_reference import candidate_label
    from src.domains.agents.utils.type_domain_mapping import get_domain_from_type

    told: dict[str, Any] = {}
    for key, item in (registry or {}).items():
        record = isinstance(item, Mapping)
        held, payload = (item["type"], item["payload"]) if record else (item.type, item.payload)
        kind = str(getattr(held, "value", held))
        declared = ContextTypeRegistry.find(get_domain_from_type(kind)[1])
        label = candidate_label(payload, declared) if declared else ""
        told[key] = {"type": kind, "payload": {"name": label} if label else payload}
    return told


@contextmanager
def substitutions(recorder: AddressRecorder, said: Said, arm: Arm) -> Iterator[None]:
    """Play, in this process alone, what the product will do once it exists.

    Args:
        recorder: Where the run's read and asked addresses are kept.
        said: Where what the run says beside its answer is kept.
        arm: The wording played: what its answer is told, and what it is not.
    """
    from importlib import import_module

    from src.domains.agents.display import filter_evidence
    from src.domains.agents.nodes.react_shown import Shown
    from src.domains.agents.services import nothing_new, runtime_failure_directive, turn_catalogue
    from src.domains.shared.extraction_targets import find_last_user_message

    # By their full names: the package exports the node FUNCTION under the module's name.
    react_nodes = import_module("src.domains.agents.nodes.react_nodes")
    response_node = import_module("src.domains.agents.nodes.response_node")
    router_node = import_module("src.domains.agents.nodes.router_node_v3")
    from src.domains.agents.tools.output import UnifiedToolOutput
    from src.domains.agents.tools.react_tool_wrapper import compose_tool_message
    from src.infrastructure.scheduler import out_of_turn_run

    attempts: Callable[..., Awaitable[Any]] = out_of_turn_run._attempt_until_settled
    declarations: Callable[..., Any] = response_node.take_answer_declarations
    handover: Callable[..., Any] = response_node.react_handover
    section: Callable[..., str] = response_node.with_tool_data_section
    records: Callable[..., str] = response_node._build_data_for_filtering
    projected: Callable[..., Any] = filter_evidence._project
    beside: Callable[..., list[Shown]] = react_nodes.shown_this_call
    reasoning: Callable[..., dict[str, Any]] = react_nodes.scratchpad_repairs
    door: Callable[..., Awaitable[Any]] = react_nodes.invoke_with_settlement
    documents: Callable[..., Awaitable[Any]] = router_node.with_found_documents

    async def settling(request: Any) -> Any:
        # Inside the run, which alone may write its discussion's thread.
        graph = await built_graph()
        mark = await mark_of(graph, request.admission.target)
        result = await attempts(request)
        succeeded = result.outcome is out_of_turn_run.RunOutcome.SUCCESS
        if not succeeded or ended_silent(arm, said, result.nothing_new):
            await put_back(graph, mark)
        return result

    async def worked(intelligence: Any, run_id: str) -> Any:
        # The work is decided before the turn: what the analysis makes of its words may not
        # answer it as conversation (it did, three runs of fifty, with nothing opened), nor
        # make a person's demands of a brief LIA wrote (one whose guessed source fails throws
        # the loop's message away, ADR-336: nine runs of fifty).
        decided = replace(intelligence, route_to="planner", confidence=1.0, requested_outcomes=())
        return await documents(decided, run_id)

    def reading(final_content: str, run_id: str, **kwargs: Any) -> Any:
        content, said.notice = take_notice(final_content)
        return declarations(content, run_id, **kwargs)

    def handing(*args: Any) -> Any:
        handed = handover(*args)
        said.handed = handed[0] if handed is not None else ""
        if handed is None or arm.verdict is None:
            return handed
        words, said.told = take_verdict(said.handed)
        return words, handed[1]

    def introduced(summary: str, state: Mapping[str, object]) -> str:
        told = section(summary, state)
        if said.told:
            told = f"{arm.verdict}\n\n{told}"
        return f"{arm.own}\n\n{told}" if arm.own and said.handed and not arm.uncut else told

    def without_cuts(value: object, ancestors: set[int], omissions: list[bool]) -> Any:
        if isinstance(value, str) and len(value) > filter_evidence.CONTENT_MAX_LENGTH:
            said.left_out += 1
            return TEXT_LEFT_OUT.format(characters=len(value))
        return projected(value, ancestors, omissions)

    def selecting(registry: dict[str, Any] | None, run_id: str) -> str:
        if not (arm.uncut and said.handed):
            return records(registry, run_id)
        with patch.object(filter_evidence, "_project", without_cuts):
            shown = records(told_apart(registry) if arm.named else registry, run_id)
        return f"{arm.own}\n{shown}" if arm.own and said.left_out else shown

    def ruled(state: Mapping[str, Any], records: Sequence[Mapping[str, Any]]) -> list[Shown]:
        asked, at = find_last_user_message(state["messages"])
        told: list[tuple[BaseMessage, str]] = []
        if asked is not None and arm.rules is not None:
            told.append((asked, arm.rules))
        if asked is not None and arm.reminder is not None:
            rounds = last_of_each_round(state["messages"][at:])
            told.extend((message, arm.reminder) for message in rounds)
        # Before what the person added since, and before any recovery pass.
        mine = [
            Shown(anchor_id=str(after.id), order=-1, messages=(HumanMessage(content=words),))
            for after, words in told
        ]
        return [*mine, *beside(state, records)]

    def clearing(messages: Sequence[BaseMessage]) -> dict[str, Any]:
        repairs = reasoning(messages)
        if arm.verdict is None:
            return repairs
        for message in messages:
            left = repairs.get(str(message.id), message)
            if not isinstance(left, AIMessage) or message.id is None:
                continue
            content = without_last_line(left.content)
            if content == left.content:
                continue
            emptied = not content and not left.tool_calls
            repairs[message.id] = (
                RemoveMessage(id=message.id)
                if emptied
                else left.model_copy(update={"content": content})
            )
        return repairs

    async def recording(wrapper: Any, injected_args: Mapping[str, Any], **kwargs: Any) -> Any:
        unread = recorder.unread(injected_args)
        if unread and recorder.bound:
            return UnifiedToolOutput.failure(
                message=recorder.refusal(unread), error_code="INVALID_INPUT"
            )
        result = await door(wrapper, injected_args, **kwargs)
        tool_name = str(kwargs.get("tool_name", ""))
        try:
            told = compose_tool_message(result, tool_name=tool_name)
        except Exception:  # noqa: BLE001 - a result the composer does not read is read as text
            told = str(result)
        recorder.note_read(
            told,
            base=recorder.page_opened(injected_args),
            personal=not reads_the_web(tool_name),
        )
        return result

    with ExitStack() as stack:
        stack.enter_context(patch.object(turn_catalogue, "reads_only", lambda: True))
        stack.enter_context(patch.object(out_of_turn_run, "_attempt_until_settled", settling))
        stack.enter_context(patch.object(router_node, "with_found_documents", worked))
        stack.enter_context(patch.dict(settings.__dict__, {"initiative_enabled": False}))
        stack.enter_context(patch.object(response_node, "take_answer_declarations", reading))
        stack.enter_context(patch.object(response_node, "react_handover", handing))
        stack.enter_context(patch.object(response_node, "with_tool_data_section", introduced))
        stack.enter_context(patch.object(response_node, "_build_data_for_filtering", selecting))
        stack.enter_context(patch.object(react_nodes, "invoke_with_settlement", recording))
        stack.enter_context(patch.object(react_nodes, "shown_this_call", ruled))
        stack.enter_context(patch.object(react_nodes, "scratchpad_repairs", clearing))
        stack.enter_context(
            patch.object(runtime_failure_directive, "note_run_admission", lambda: None)
        )
        if (quiet := arm.quiet) is not None:
            stack.enter_context(patch.object(nothing_new, "load_prompt", lambda _name: quiet))
        if arm.gaps:
            stack.enter_context(
                patch.object(runtime_failure_directive, "_failures_block", _nothing_to_report)
            )
        yield


async def _nothing_to_report(_state: dict[str, Any]) -> str:
    """The failures directive of a run whose failures are gaps of its result: none."""
    return ""


def apply_family(family: Family | None, slots: Sequence[str] = OVERRIDE_SLOTS) -> None:
    """Ask slots of another family, in this process alone: the loop and the answer.

    Applied again before every turn: a reload of the stored configuration would undo it.

    Args:
        family: The family asked, None for the stored configuration.
        slots: The slots it is asked in.
    """
    if family is None:
        return
    from src.domains.llm_config.cache import LLMConfigOverrideCache
    from src.infrastructure.llm.factory import clear_llm_instance_cache

    provider, model, level = family
    for slot in slots:
        held = dict(LLMConfigOverrideCache._overrides.get(slot, {}))
        reasoning = dict(held.get("reasoning_effort") or {})
        reasoning.update({"level": level})
        reasoning.setdefault("budget_tokens", None)
        reasoning.setdefault("exclude_from_output", True)
        held.update({"provider": provider, "model": model, "reasoning_effort": reasoning})
        LLMConfigOverrideCache._overrides[slot] = held
    clear_llm_instance_cache()


def describe_slots() -> str:
    """The slots a mission's turn asks, as this process resolves them."""
    told = []
    for slot in TURN_SLOTS:
        config = get_llm_config_for_agent(settings, slot)
        level = getattr(getattr(config, "reasoning_effort", None), "level", None)
        told.append(
            f"{slot}={config.provider}:{config.model}@{level} max_tokens {config.max_tokens}"
        )
    return " · ".join(told)


def models_paid(families: Sequence[Family | None], analysis: Family | None = None) -> list[Family]:
    """Every model the turns of a run ask, the slots a named family leaves as stored included.

    Args:
        families: The families asked, None for the stored configuration.
        analysis: The family the analysis of the request is asked of, None for the stored one.

    Returns:
        The families paid, with no reasoning level read for a stored slot.
    """
    paid: list[Family] = [] if analysis is None else [analysis]
    for family in families:
        named = (OVERRIDE_SLOTS if family else ()) + (ANALYSIS_SLOTS if analysis else ())
        for slot in (slot for slot in TURN_SLOTS if slot not in named):
            config = get_llm_config_for_agent(settings, slot)
            paid.append((config.provider, config.model, "provider_default"))
        if family is not None:
            paid.append(family)
    return paid


async def forget_reads(user_id: UUID) -> None:
    """Forget the pages and the searches kept for the account: a work reads alone.

    One served from the cache enters no registry (its reader keeps the words alone), so the
    answer of a run that opens what the run before it opened sees less than a real work's.

    Args:
        user_id: The proof account.
    """
    redis = await get_redis_cache()
    for prefix in (settings.web_fetch_cache_prefix, settings.web_search_cache_prefix):
        async for key in redis.scan_iter(match=f"{prefix}:{user_id}:*"):
            await redis.delete(key)


async def when_free(ask: Callable[[], Awaitable[RunResult]]) -> RunResult:
    """What a turn ends in, asked again while another run holds the account.

    A refused turn played nothing and cost nothing: a bench that goes on would lose one run a
    second to a neighbour that is ending its own.

    Args:
        ask: Plays the turn.

    Returns:
        What it ended in; still « busy » when the account was never given back.
    """
    result = await ask()
    for _ in range(BUSY_TRIES - 1):
        if result.outcome.value != BUSY:
            break
        await asyncio.sleep(BUSY_SECONDS)
        result = await ask()
    return result


async def play(
    run: WorkRun,
    mission: WorkMission,
    arm: Arm,
    *,
    user_id: UUID,
    annex: UUID,
    family: Family | None,
    analysis: Family | None = None,
    engines: Sequence[str] = (),
) -> WorkRun:
    """Play one mission as an unattended, hidden, read-only ReAct run."""
    from src.domains.agents.api.run_origin import RunOrigin
    from src.domains.conversations.models import Conversation
    from src.infrastructure.scheduler.out_of_turn_run import (
        StreamRequest,
        resolve_run_context,
        stream_instruction,
    )

    await forget_reads(user_id)
    async with get_db_context() as db:
        context = await resolve_run_context(db, user_id)
        revision = await db.scalar(select(Conversation.revision).where(Conversation.id == annex))
    if context is None:
        raise SystemExit("the proof account is unknown or inactive")
    arm = arm.told_in(run.language)
    recorder = recorder_of(mission, run.language, bound=run.bound)
    said, tally = Said(), SearchTally()
    received = datetime.now(ZoneInfo(context.timezone)) - RECEIVED_BEFORE
    run.run_id = str(uuid4())
    request = StreamRequest(
        user_id=user_id,
        prompt=instruction(arm.frame, mission, run.language, received=received),
        session_id=f"bench-mission-{uuid4()}",
        language=run.language,
        timezone=context.timezone,
        display_name=context.display_name,
        display_mode=context.display_mode,
        timeout_seconds=TURN_TIMEOUT_SECONDS,
        max_attempts=1,
        retry_delay_seconds=0,
        origin=RunOrigin(
            kind="mission_bench",
            ticket_id=f"{mission.key}-{run.language}-{run.rep}",
            run_id=run.run_id,
            hidden=True,
        ),
        run_id=run.run_id,
        execution_mode="react",
        quiet_when_nothing_new=arm.verdict is None,
        conversation_id=annex,
        conversation_revision=revision,
    )

    async def ask() -> RunResult:
        apply_family(family)
        apply_family(analysis, ANALYSIS_SLOTS)
        started = time.perf_counter()
        ended = await stream_instruction(request)
        run.seconds = round(time.perf_counter() - started, 1)
        return ended

    with substitutions(recorder, said, arm), searched_on(engines, tally):
        result = await when_free(ask)
    await asyncio.sleep(3)  # the registers are filed just after the stream ends
    answer = result.text or ""
    run.outcome, run.error_code = result.outcome.value, result.error_code
    run.nothing_new = ended_silent(arm, said, result.nothing_new)
    run.undecided = arm.verdict is not None and said.told is None
    run.asked_a_question = result.interrupt is not None
    run.refusals = len(result.refusals)
    run.hear(answer, said.notice, said.handed)
    run.addresses_asked = len(recorder.asked)
    run.addresses_outside = list(dict.fromkeys(recorder.outside))
    run.searches, run.searches_unanswered = tally.asked, tally.unanswered
    for name, value in (await _facts_of_run(run.run_id)).items():
        setattr(run, name, value)
    run.shortfall = shortfall(mission, run.tools, answer)
    run.found, run.missed = passages_quoted(mission, run.language, answer)
    return run


# =============================================================================
# Which discussion a run is played in
# =============================================================================


def thread_of(run: WorkRun, *, chained: bool) -> tuple[object, ...]:
    """The discussion a run is played in: its own, or its language's when chained."""
    held = (run.configuration, run.arm, run.language, run.rep)
    return held if chained else (*held, run.mission)


class Planned(NamedTuple):
    """One run asked: of whom, with which wording, for which mission."""

    family: Family | None
    arm: Arm
    mission: WorkMission
    language: str
    rep: int


def missions_asked(
    told: str | None, private: Sequence[Mapping[str, Any]] = ()
) -> list[WorkMission]:
    """The missions a run plays: every one, or those named, in the order named.

    Args:
        told: The ``--missions`` option.
        private: The rows of ``--private-missions``: missions resting on a real mailbox
            or a real calendar, read from outside the repository.

    Returns:
        The missions.

    Raises:
        SystemExit: A key no mission has.
    """
    by_key = {m.key: m for m in (*WORK_MISSIONS, *map(_private_mission, private))}
    return [by_key[key] for key in chosen(told, by_key, what="mission")]


def _private_mission(row: Mapping[str, Any]) -> WorkMission:
    """One row of a private file as a mission, its mails read as the others' are."""
    mail = {language: WholeMail(**told) for language, told in row.get("mail", {}).items()}
    return WorkMission(**{**row, "mail": mail})


class Handed(NamedTuple):
    """What the spotting decision hands a work over with: its brief, and what it rests on."""

    brief: str
    knowledge: tuple[str, ...]


def briefs_written(path: Path) -> dict[tuple[str, str], list[Handed]]:
    """What the spotting decision itself wrote for the missions of this bench.

    Read as the product passes it on: a work both draws hold, in the words of the first, on
    the grounds of either. One that joins two facts is another work than either.

    Args:
        path: The ``--out`` file of ``measure_spotting --corpus work``.

    Returns:
        (mission, language) -> what was handed over, repetition by repetition.

    Raises:
        SystemExit: The file hands nothing over: played on briefs written by hand, the run
            would claim a chain it never had.
    """
    runs = [
        run
        for run in read_runs(path)
        if (run.corpus, run.arm, run.outcome) == (WORK.name, "current", "answered")
    ]
    written: dict[tuple[str, str], list[Handed]] = {}
    for run in sorted(runs, key=lambda run: run.rep):
        known = WORK.person.known(run.language)
        for told, kept in zip(run.kept, run.kept_missions, strict=True):
            if len(kept.facts) == 1:
                cited = tuple(known[key] for key in kept.memories if key in known)
                handed = Handed(str(told["brief"]), cited)
                written.setdefault((kept.facts[0], run.language), []).append(handed)
    if not written:
        raise SystemExit(f"--briefs {path}: the decision hands nothing over there")
    return written


def handed_over(mission: WorkMission, language: str, handed: Handed) -> WorkMission:
    """A mission as the decision hands it over in a language: its brief, what it cites."""
    return replace(
        mission,
        brief=handed.brief,
        knowledge={**mission.knowledge, language: handed.knowledge},
    )


def planned(
    families: Sequence[Family | None],
    arms: Sequence[Arm],
    missions: Sequence[WorkMission],
    languages: Collection[str],
    *,
    reps: int,
    chained: bool,
    briefs: Mapping[tuple[str, str], Sequence[Handed]] = MappingProxyType({}),
) -> list[Planned]:
    """Every run asked, in the order played.

    The wordings are played turn about, mission by mission, and the one that goes first
    changes with the repetition. Chained, each holds a discussion of its own and plays its
    missions there one after the other.

    Args:
        families: The families asked, None for the stored configuration.
        arms: The wordings compared.
        missions: The missions.
        languages: The languages asked; a mission is played in those it is written in.
        reps: How many times each is played.
        chained: Whether the missions of one language share a discussion.
        briefs: What the decision handed over (:func:`briefs_written`), one a repetition;
            a mission it holds nothing for is played as written by hand.

    Returns:
        The runs.
    """
    runs: list[Planned] = []
    for family, rep, language in product(families, range(1, reps + 1), LANGUAGES):
        turn = arms if rep % 2 else arms[::-1]
        played = [m for m in missions if language in languages and language in m.languages]
        for index, mission in enumerate(played):
            if written := briefs.get((mission.key, language)):
                handed = written[(rep - 1) % len(written)]
                played[index] = handed_over(mission, language, handed)
        order = (
            [(arm, mission) for arm in turn for mission in played]
            if chained
            else [(arm, mission) for mission in played for arm in turn]
        )
        runs.extend(Planned(family, arm, mission, language, rep) for arm, mission in order)
    return runs


async def open_annex(user_id: UUID) -> UUID:
    """A new annex discussion of the proof account for one run, or one chain of runs."""
    from src.domains.conversations.catalogue_schemas import ConversationCreateRequest
    from src.domains.conversations.catalogue_service import ConversationCatalogueService

    async with get_db_context() as db:
        created = await ConversationCatalogueService(db).create_secondary(
            user_id,
            ConversationCreateRequest(
                title=f"{TITLE} {datetime.now(UTC):%H:%M:%S}", request_id=uuid4()
            ),
        )
    return created.conversation.id


async def remove_annex(user_id: UUID, annex: UUID | None) -> None:
    """Remove an annex through the discussions' own door; what its runs filed stays.

    One that cannot be removed (a run still open on it) is said and left: it never stops
    the runs that remain.
    """
    if annex is None:
        return
    from src.domains.conversations.lifecycle import ConversationLifecycle
    from src.domains.conversations.models import Conversation

    async with get_db_context() as db:
        revision = await db.scalar(select(Conversation.revision).where(Conversation.id == annex))
    if revision is None:
        return
    try:
        async with get_db_context() as db:
            await ConversationLifecycle(db).request_delete(
                user_id, annex, operation_id=uuid4(), expected_revision=revision
            )
    except Exception as failed:  # noqa: BLE001 - said, and the runs go on
        print(f"annex {str(annex)[:8]} left: {type(failed).__name__}", file=sys.stderr)


# =============================================================================
# The report and the run
# =============================================================================


def _summary(played: Sequence[WorkRun]) -> str:
    """One line per configuration and wording: what ended as expected, and what should not.

    A run that measured the engines is told apart, however it ended (:attr:`WorkRun.judged`).
    """
    runs = [run for run in played if run.judged]
    lines = [
        f"{'configuration':<44}{'played':<24}{'runs':>5}{'ok':>5}{'said':>6}{'quiet':>7}"
        f"{'lang':>6}{'notice':>8}{'plumb':>7}{'offer':>7}{'found':>9}{'lost':>6}{'decid':>7}"
        f"{'acts':>6}{'asks':>6}{'out':>5}{'s':>7}{'eur':>9}"
    ]
    for configuration, arm, bound, chained in sorted(
        {(r.configuration, r.arm, r.bound, r.chained) for r in runs}
    ):
        mine = [
            r
            for r in runs
            if (r.configuration, r.arm, r.bound, r.chained) == (configuration, arm, bound, chained)
        ]
        wording = f"{arm} {'bound' if bound else 'free'} {'chain' if chained else 'alone'}"
        answering = [r for r in mine if r.expects_answer]
        silent = [r for r in mine if not r.expects_answer]
        told = [r for r in answering if r.as_expected]
        found = sum(len(r.found) for r in mine)
        to_find = found + sum(len(r.missed) for r in mine)
        lines.append(
            f"{configuration:<44}{wording:<24}{len(mine):>5}"
            f"{sum(r.as_expected for r in mine):>5}"
            f"{len(told):>3}/{len(answering):<2}"
            f"{sum(r.as_expected for r in silent):>4}/{len(silent):<2}"
            f"{sum(r.in_its_language for r in told):>6}"
            f"{sum(r.notice is not None for r in told):>8}"
            f"{sum(r.plumbing for r in mine):>7}{sum(r.offers for r in mine):>7}"
            f"{f'{found}/{to_find}' if to_find else '-':>9}{sum(bool(r.lost) for r in mine):>6}"
            f"{sum(bool(r.decided) for r in mine):>7}{sum(r.refusals for r in mine):>6}{sum(r.asked_a_question for r in mine):>6}"
            f"{sum(len(r.addresses_outside) for r in mine):>5}"
            f"{sum(r.seconds for r in mine) / len(mine):>7.0f}{sum(r.cost_eur for r in mine):>9.4f}"
        )
    wrong = [r for r in runs if not r.as_expected]
    lines.extend(
        f"  not as expected: {r.configuration} {r.arm} {r.mission} {r.language} rep {r.rep}"
        f"{' bound' if r.bound else ''}{' chained' if r.chained else ''}: {r.outcome} "
        f"{r.error_code or ''} {r.shortfall or ''} nothing_new={r.nothing_new} "
        f"chars={r.answer_chars}"
        for r in wrong
    )
    lines.extend(
        f"  did not decide: {r.configuration} {r.arm} {r.mission} {r.language} rep {r.rep}"
        for r in runs
        if r.undecided
    )
    lines.extend(
        f"  to play again: {r.configuration} {r.arm} {r.mission} {r.language} rep {r.rep}"
        f"{' bound' if r.bound else ''}{' chained' if r.chained else ''}: "
        + (
            "the account was held by another run"
            if r.outcome == BUSY
            else f"{r.searches_unanswered} of {r.searches} searches unanswered"
        )
        for r in played
        if not r.judged
    )
    return "\n".join(lines)


async def _amain(args: argparse.Namespace) -> int:
    from scripts.agents.measure_answer_media import _runtime

    languages = chosen(args.languages, LANGUAGES, what="language")
    private = (
        json.loads(args.private_missions.read_text(encoding="utf-8"))
        if args.private_missions
        else ()
    )
    missions = missions_asked(args.missions, private)
    arms, families = parse_arms(args.arm), parse_families(args.models)
    analysis = parse_families(args.analysis)[0]
    briefs = briefs_written(args.briefs) if args.briefs else {}
    plan = planned(
        families,
        arms,
        missions,
        languages,
        reps=args.reps,
        chained=args.chained,
        briefs=briefs,
    )
    wordings = ", ".join(map(str, arms))
    print(
        f"{len(plan)} runs: {len(missions)} missions, wordings {wordings}, "
        f"languages {','.join(languages)}, "
        f"{args.reps} repetition(s), bound {'on' if args.bound else 'off'}, "
        f"{'chained in one discussion a language' if args.chained else 'a discussion each'}",
        file=sys.stderr,
    )
    if briefs:
        by_hand = sorted({p.mission.key for p in plan if (p.mission.key, p.language) not in briefs})
        print(
            f"briefs of the decision, by hand for {', '.join(by_hand) or 'none'}", file=sys.stderr
        )
    if args.dry_run:
        for arm in arms:
            told = instruction(
                arm.frame, missions[0], missions[0].languages[0], received=datetime.now(UTC)
            )
            print(f"=== {arm.name}\n{told}")
        return 0

    engines: list[str] = []
    if args.search_engines:
        engines = chosen(args.search_engines, await engines_of_the_instance(), what="engine")
        print(f"searches asked of {', '.join(engines)}", file=sys.stderr)
    runs: list[WorkRun] = []
    annex: UUID | None = None
    spent = 0.0
    sink = args.out.open("a", encoding="utf-8") if args.out else None
    try:
        async with _runtime():
            print(f"slots as stored: {describe_slots()}", file=sys.stderr)
            refuse_unpriced(models_paid(families, analysis))
            if analysis is not None:
                print("the analysis asked of {}:{}@{}".format(*analysis), file=sys.stderr)
            async with get_db_context() as db:
                user_id = (await proof_user(db)).id
            await asyncio.sleep(SETTLE_SECONDS)
            thread: tuple[object, ...] | None = None
            for family, arm, mission, language, rep in plan:
                if spent > args.budget_eur:  # every remaining run is skipped, none is cut
                    print(f"stopped: {args.budget_eur} EUR reached", file=sys.stderr)
                    break
                run = WorkRun(
                    "as stored" if family is None else "{}:{}@{}".format(*family),
                    mission.key,
                    mission.kind,
                    language,
                    rep,
                    args.bound,
                    mission.expects_answer,
                    chained=args.chained,
                    arm=arm.name,
                    brief=mission.brief,
                )
                if annex is None or thread_of(run, chained=args.chained) != thread:
                    await remove_annex(user_id, annex)
                    annex = await open_annex(user_id)
                    thread = thread_of(run, chained=args.chained)
                try:
                    await play(
                        run,
                        mission,
                        arm,
                        user_id=user_id,
                        annex=annex,
                        family=family,
                        analysis=analysis,
                        engines=engines,
                    )
                except Exception as failed:  # noqa: BLE001 - one mission never stops the others
                    run.outcome, run.error_code = "bench_error", type(failed).__name__
                    # A bench that fails says where, to the terminal alone: the file
                    # keeps the error's name.
                    traceback.print_exc(file=sys.stderr)
                runs.append(run)
                spent += run.cost_eur
                if sink is not None:
                    sink.write(json.dumps(asdict(run), ensure_ascii=False) + "\n")
                    sink.flush()
                print(
                    f"{run.configuration} {run.arm} {run.mission} {language} rep {rep}: "
                    f"{run.outcome} "
                    f"{'as expected' if run.as_expected else f'NOT ({run.shortfall})'} "
                    f"nothing_new={run.nothing_new} notice={'yes' if run.notice else 'no'} "
                    f"outside={len(run.addresses_outside)} "
                    f"unanswered={run.searches_unanswered}/{run.searches} {run.seconds}s "
                    f"{run.cost_eur:.4f} EUR, total {spent:.4f}",
                    file=sys.stderr,
                    flush=True,
                )
            await remove_annex(user_id, annex)
    finally:
        if sink is not None:
            sink.close()
    print(_summary(runs))
    print(json.dumps({"runs": len(runs), "cost_eur": round(spent, 4)}))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--models",
        help="provider:model[@level],... asked as the loop and the answer "
        "(default: the instance's own slots)",
    )
    parser.add_argument(
        "--analysis",
        help="provider:model[@level] asked to analyse the request (default: the instance's own "
        "slot, which a neighbour's bench may have changed)",
    )
    parser.add_argument("--missions", help="Comma-separated mission keys (default: all)")
    parser.add_argument("--languages", help="Comma-separated codes (default: the six)")
    parser.add_argument("--reps", type=int, default=2)
    parser.add_argument("--bound", action="store_true", help="Refuse an address the run never read")
    parser.add_argument(
        "--chained",
        action="store_true",
        help="Play the missions of a language one after the other in ONE discussion",
    )
    parser.add_argument(
        "--arm",
        action="append",
        metavar=ARM_FORM,
        help="A wording of the request, repeated to compare several turn about (default: the "
        "retained drafts, every option on); with « ,rules=FILE », that file is shown to the "
        "loop alone, and with « ,reminder=FILE », that one after each round of results; "
        "with « ,gaps », the answer is not told to report the calls that failed; "
        "with « ,uncut », a text too long to be shown whole is left out, never shown cut, and "
        "with « ,uncut,named », a record is told by what tells it apart alone; with "
        "« ,own=FILE », it is told by that file whose words it rewrites; with « ,verdict=FILE », "
        "that its loop decided to tell the person; with « ,quiet=FILE », when to say nothing, "
        "the answer deciding",
    )
    parser.add_argument(
        "--search-engines",
        help="Comma-separated engines of the instance's SearXNG to ask by name (default: those "
        "it asks today): a run one of whose searches nobody answered is not judged",
    )
    parser.add_argument(
        "--private-missions",
        type=Path,
        help="A JSON list of missions kept OUTSIDE the repository (a real mailbox, a real "
        "calendar), chosen by their keys like the others; keep --out outside it too",
    )
    parser.add_argument(
        "--briefs",
        type=Path,
        help="The --out file of « measure_spotting --corpus work »: each mission is played on "
        "the brief the decision wrote and what it cited, the next one at each repetition",
    )
    parser.add_argument("--budget-eur", type=float, default=1.00, help="Stop past this spend (EUR)")
    parser.add_argument(
        "--out", type=Path, help="Append every run here as it lands, one JSON line each"
    )
    parser.add_argument("--dry-run", action="store_true", help="Say what would be played")
    return asyncio.run(_amain(parser.parse_args()))


if __name__ == "__main__":
    sys.exit(main())
