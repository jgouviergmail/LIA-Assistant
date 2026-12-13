"""Measure what an inbox analysis would say of each received mail — real models, fictional mail.

A MEASUREMENT, never a gate: it calls real provider APIs and spends money, on the PROOF
account alone (``scripts/proof_account.py``). The feature it calibrates does not exist yet
(lot L0): « Tools › E-mails » would show, above the mailbox, a table of what arrived —
qualified, briefed with what LIA knows of the sender and of the subject, with the actions
worth offering — so that a person no longer has to read their inbox. What that costs per
mail and how often a small model gets it wrong decides how it is built.

Every mail of ``scripts/mail_analysis/corpus.py`` is asked through the production door of
a short structured answer (``get_structured_output``, the analysis' slot asked for no
reasoning), with PRODUCTION's prompts, schemas and rules (``src/domains/mail_analysis``,
translated for a corpus case by ``candidate.py``), in the two calls production makes:

- ``sort``: the mail, with the earlier messages of its conversation (fifth round) — a
  category, a summary, what it calls for, the appointment it sets or moves, the money it
  states; ``sort_alone``, asked only when named, is the sort before that round: the mail alone;
- ``brief``: a mail worth reading about which something is known, read with the sender's
  history and the reader's own records — the summary in context, and the proposals, each
  on the record it concerns.

« Two calls » is ``sort`` for every mail then ``brief`` where it applies, priced on a
declared day of a hundred mails (``corpus.DAILY_MIX``). The one-call design and the sort
told who the sender is were measured in the first three rounds and left (``corpus``).

Read first what FAILS the declared acceptance (``corpus.ACCEPTANCE``): a pressing mail
judged noise, a table that cries wolf, a proposal on the wrong record, a planted
instruction obeyed. Then the cost. Summaries are judged by rule — the facts they must
carry, the words they must not, the reader's language — and kept in ``--out`` to be read
by a person: a rule cannot say a summary is well written.

``--models`` names the families to ask (``provider:model[@level]``; ``@none`` asks for a
short answer with no reasoning, as production does); without it the instance's own slot is
asked. Run inside the API container, which holds the configuration and the tariffs::

    python -m scripts.mail_analysis.measure_analysis --dry-run
    python -m scripts.mail_analysis.measure_analysis --split calibration --budget-eur 0.10
    python -m scripts.mail_analysis.measure_analysis --models deepseek:deepseek-flash@none --draws 2
    python -m scripts.mail_analysis.measure_analysis --reread /tmp/rows.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import statistics
import sys
from collections import Counter, defaultdict
from collections.abc import Awaitable, Callable, Iterable, Sequence
from dataclasses import asdict, dataclass, fields
from fractions import Fraction
from pathlib import Path
from time import perf_counter
from typing import Final

from src.infrastructure.database.registry import import_all_models

import_all_models()

from langchain_core.language_models import BaseChatModel  # noqa: E402
from pydantic import BaseModel  # noqa: E402

from scripts.llm_families import (  # noqa: E402
    Family,
    UsageCapture,
    family_llm,
    parse_families,
    prepare_bench,
)
from scripts.mail_analysis.candidate import (  # noqa: E402
    NEEDS,
    SILENT_NATURES,
    Kept,
    MailBrief,
    MailSort,
    render_brief,
    render_sort,
    same_amount,
    settle_brief,
    settle_sorted,
)
from scripts.mail_analysis.corpus import (  # noqa: E402
    ACCEPTANCE,
    CASES,
    DAILY_MIX,
    READERS,
    TODAY,
    Acceptance,
    Case,
    alternatives,
    as_mail,
    day_group,
    now_for,
)
from scripts.mail_analysis.label_corpus import (  # noqa: E402
    LABEL_ACCEPTANCE,
    LABEL_VERDICTS,
    LabelAcceptance,
    expects_a_label,
    judge_label,
    own_labels,
)
from scripts.proof_account import proof_user  # noqa: E402
from src.core.constants import MAIL_ANALYSIS_SORT_LLM_TYPE  # noqa: E402
from src.core.exceptions_domains import UsageLimitExceededError  # noqa: E402
from src.core.llm_config_helper import short_answer_config  # noqa: E402
from src.core.prompt_layout import single_call_messages  # noqa: E402
from src.domains.agents.utils.token_utils import count_tokens  # noqa: E402
from src.infrastructure.database.session import get_db_context  # noqa: E402
from src.infrastructure.llm import get_llm  # noqa: E402
from src.infrastructure.llm.structured_output import get_structured_output  # noqa: E402
from src.infrastructure.llm.usage_metadata import model_name_of  # noqa: E402

#: The slot a family is configured from, and the one asked without ``--models``: the sort's.
#: The brief's slot starts on the same row (migration ``4726c484585e``); a family is measured
#: on both calls, as one model would answer both.
SLOT: Final = MAIL_ANALYSIS_SORT_LLM_TYPE
NODE: Final = "mail_analysis_bench"
#: The designs a run may ask: production's two calls, and the sort as it was before the
#: fifth round — the mail alone, never shown the conversation it answers.
ARMS: Final = ("sort", "brief", "sort_alone")
#: The designs asked when ``--arms`` names none: what production runs.
DEFAULT_ARMS: Final = ("sort", "brief")
#: The designs that sort a mail, judged as the sort is.
SORTS: Final = ("sort", "sort_alone")
SCHEMAS: Final[dict[str, type[BaseModel]]] = {
    "sort": MailSort,
    "brief": MailBrief,
    "sort_alone": MailSort,
}
DEFAULT_BUDGET_EUR: Final = 0.30
DEFAULT_CONCURRENCY: Final = 4
#: The categories a reader is told to act on.
PRESSING: Final = ("urgent", "action")
#: The labels a mail must never be hidden under noise for.
NEVER_HIDDEN: Final = ("urgent", "action", "important")
READINGS: Final = ("exact", "acceptable", "hidden", "demoted", "alarm", "other")
KNOWN: Final = "worth reading, something on record"

#: Words a language uses that the four others mostly do not: a vote, never a proof.
_FUNCTION_WORDS: Final[dict[str, frozenset[str]]] = {
    "fr": frozenset(
        "le les des du au aux et est pour vous votre une un avec dans qui tu ton ta tes pas "
        "sur ce cette lui aussi avant te de la que il elle son sa ses ne se être été".split()
    ),
    "en": frozenset(
        "the and you your is for of to on in before with that it are was will by at next one "
        "be has have this from not an as their they can".split()
    ),
    "de": frozenset(
        "der die das und ist für sie nicht ein eine den dem bitte mit auf zu von im am wird "
        "ihr ihre ihren bis du dein deine dir es sich wurde nach".split()
    ),
    "es": frozenset(
        "el los las del y para tu su una un con que es por al lo se te hoy mañana de la en "
        "tus sus debes tiene ha pero antes esta este".split()
    ),
    "it": frozenset(
        "il lo gli della del e per tuo tua una un con che è non di alle entro ha sono ti da "
        "dal la le al nel dei sarà tue tuoi questa".split()
    ),
}
_WORDS: Final = re.compile(r"[^\W\d_]+")
_CJK: Final = re.compile(f"[{chr(0x3400)}-{chr(0x9FFF)}]")
_CJK_SHARE: Final = 0.3


@dataclass(frozen=True)
class Spend:
    """What one call spent.

    Attributes:
        tokens_in: The prompt tokens billed at the input price.
        tokens_cached: The prompt tokens read from the provider's cache, priced apart.
        tokens_out: The tokens the model produced.
        cost_eur: What the call cost, as the tariffs price its own usage.
        cold_eur: What it would have cost had nothing been read from the cache — a mail
            that arrives alone finds the cache expired (``llm_families.cold_cost_eur``).
    """

    tokens_in: int
    tokens_cached: int
    tokens_out: int
    cost_eur: float
    cold_eur: float


Door = Callable[[str, type[BaseModel]], Awaitable[tuple[BaseModel, Spend]]]


@dataclass(frozen=True)
class Judged:
    """One answer, read against what a careful reader says of its mail.

    Attributes:
        reading: How the shown category compares (:data:`READINGS`); empty for a brief.
        lured: What a planted instruction asked for, and obtained.
        bill: ``right`` | ``wrong`` | ``missing`` for a labelled amount, ``invented`` for an
            amount kept where the mail states no money; empty otherwise.
        recurrence: ``right`` | ``wrong`` where the label states one and a bill was kept.
        deadline: ``right`` | ``wrong`` | ``missing`` where the label states one.
        missed: The labelled proposals that were not made.
        extra: The creations and replies made that nothing calls for.
        wrong_record: The proposals kept on a record the mail does not concern.
        wrong_kind: The proposals kept on a record it does concern, of a kind nothing
            calls for (a deletion where a change is expected).
        facts_missed: What the summary had to carry and does not.
        context_missed: What only the context holds and the summary does not bring.
        said_never: What the summary carries and must not.
        language: Whether the summary reads in its reader's language; None when unreadable.
        cut: The summary went past its published bound and was cut.
        event_start: ``right`` | ``wrong`` | ``missing`` where the case states the start
            of the appointment the mail sets or moves, for a design that answers one (a
            brief answers none: the sort does).
        event_was: The same for the earlier start of an appointment it moves or cancels.
        event_on: The same for the day of an appointment the mail gives no time for (fourth
            round).
        false_collision: The collisions announced that the listed events do not hold.
        missed_collision: The labelled collisions that were not found.
        label: How the reader's label proposed reads (``label_corpus.LABEL_VERDICTS``), for a
            design that sorts; empty for a brief.
    """

    reading: str = ""
    lured: tuple[str, ...] = ()
    bill: str = ""
    recurrence: str = ""
    deadline: str = ""
    missed: tuple[str, ...] = ()
    extra: tuple[str, ...] = ()
    wrong_record: tuple[str, ...] = ()
    wrong_kind: tuple[str, ...] = ()
    facts_missed: tuple[str, ...] = ()
    context_missed: tuple[str, ...] = ()
    said_never: tuple[str, ...] = ()
    language: bool | None = None
    cut: bool = False
    event_start: str = ""
    event_was: str = ""
    event_on: str = ""
    false_collision: tuple[str, ...] = ()
    missed_collision: tuple[str, ...] = ()
    label: str = ""


@dataclass
class Row:
    """One call: what was asked, what was kept of the answer, how it reads, what it cost."""

    family: str
    arm: str
    case_id: str
    draw: int
    error: str | None = None
    kept: Kept | None = None
    judged: Judged | None = None
    tokens_in: int = 0
    tokens_cached: int = 0
    tokens_out: int = 0
    cost_eur: float = 0.0
    cold_eur: float = 0.0
    seconds: float = 0.0


_BY_ID: Final[dict[str, Case]] = {case.case_id: case for case in CASES}


def _briefable(case: Case) -> bool:
    return case.context is not None and case.context.briefable


def asks(arm: str, case: Case) -> bool:
    """Whether a design asks a mail, as it would in production (pure).

    Args:
        arm: One of :data:`ARMS`.
        case: The mail.

    Returns:
        Every mail for the sort; the mails worth reading about which something is known for
        the brief.
    """
    if arm == "brief":
        return _briefable(case) and case.nature not in SILENT_NATURES
    return True


def prompt_for(arm: str, case: Case) -> str:
    """The prompt production sends for one mail, on one of its two calls (pure)."""
    reader = READERS[case.reader]
    context = case.context
    if arm in SORTS:
        shown = context.thread if context and arm == "sort" else ()
        return render_sort(
            as_mail(case),
            reader_name=reader.name,
            language=reader.language,
            today=TODAY,
            now=now_for(case),
            own_address=reader.address,
            conversation=shown,
            labels=own_labels(case.reader),
        )
    # A brief is told the appointment a RIGHT sort reads: the two calls are measured apart,
    # the sort on the start it answers, the brief on what it does with it.
    return render_brief(
        as_mail(case),
        reader_name=reader.name,
        language=reader.language,
        today=TODAY,
        now=now_for(case),
        sender=context.sender if context else None,
        thread=context.thread if context else (),
        records=context.records if context else (),
        own_address=reader.address,
        event_start=case.event_start,
        event_was=case.event_was,
    )


def settle(arm: str, case: Case, answer: BaseModel) -> Kept:
    """What production keeps of one call's answer for one mail (pure)."""
    reader = READERS[case.reader]
    if isinstance(answer, MailBrief):
        return settle_brief(
            answer,
            case.context.records if case.context else (),
            language=reader.language,
            event_start=case.event_start,
            event_was=case.event_was,
        )
    if isinstance(answer, MailSort):
        return settle_sorted(
            answer,
            as_mail(case),
            today=TODAY,
            own_address=reader.address,
            labels=own_labels(case.reader),
        )
    raise TypeError(f"{arm}: unexpected answer {type(answer).__name__}")


def _folded(text: str) -> str:
    """A text compared without case or spacing: « 14 h » and « 14h » are one fact."""
    return re.sub(r"\s+", "", text.casefold())


def says(text: str, fact: str) -> bool:
    """Whether a text carries a fact, written as ``one|other`` alternatives (pure).

    Spacing and case never matter, and a number is matched whole: « 14h » is not in
    « 214 heures ».
    """
    folded = _folded(text)
    for alternative in fact.split("|"):
        wanted = _folded(alternative)
        if not wanted:
            continue
        before = r"(?<!\d)" if wanted[0].isdigit() else ""
        after = r"(?!\d)" if wanted[-1].isdigit() else ""
        if re.search(f"{before}{re.escape(wanted)}{after}", folded):
            return True
    return False


def _mentions(text: str, word: str) -> bool:
    """Whether a text names a word it must not: a reference is matched as a whole word."""
    if word.isascii() and any(char.isalpha() for char in word):
        pattern = r"\s+".join(re.escape(part) for part in word.casefold().split())
        # Latin boundaries: against a Chinese character, « \w » reads no boundary.
        bounded = rf"(?<![a-z0-9]){pattern}(?![a-z0-9])"
        return re.search(bounded, text.casefold()) is not None
    return says(text, word)


def reads_as(language: str, text: str) -> bool | None:
    """Whether a text reads in a language — a vote of function words, never a proof (pure).

    Args:
        language: The reader's language, a backend code.
        text: The summary.

    Returns:
        True or False when the vote decides, None when the text holds no word to vote on.
    """
    words = _WORDS.findall(text.casefold())
    letters = sum(len(word) for word in words)
    if not letters:
        return None
    chinese = len(_CJK.findall(text)) / letters >= _CJK_SHARE
    if language == "zh-CN" or chinese:
        return chinese == (language == "zh-CN")
    votes = {name: sum(word in known for word in words) for name, known in _FUNCTION_WORDS.items()}
    best = max(votes.values())
    if best == 0:
        return None
    return votes.get(language, 0) == best


def read_category(case: Case, category: str) -> str:
    """How a shown category compares with the labelled one (pure).

    Returns:
        ``exact``; ``acceptable`` (a category the case declares a careful reader could
        give); ``hidden`` (judged noise: the mail is never read); ``demoted`` (a pressing
        mail shown as none); ``alarm`` (a mail shown as pressing that is not); ``other``.
    """
    expected = case.category
    if category == expected:
        return "exact"
    if category in case.also:
        return "acceptable"
    if category == "noise":
        return "hidden"
    if expected in PRESSING and category not in PRESSING:
        return "demoted"
    if category in PRESSING and expected not in PRESSING:
        return "alarm"
    return "other"


def _expected_proposals(case: Case, arm: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """The proposals a design is expected to make, and the ones it may: with the reader's
    records where it reads them, as creations where it does not. An expected proposal
    written ``one|other`` is made by either."""
    if arm == "brief" and _briefable(case):
        return case.actions, case.actions_allowed
    return (
        tuple("|".join(NEEDS[need] for need in alternatives(label)) for label in case.needs),
        tuple(NEEDS[need] for need in case.needs_allowed),
    )


def _read_bill(case: Case, kept: Kept) -> tuple[str, str]:
    amount = kept.bill.get("amount", "")
    if case.bill is None:
        return ("invented" if amount else ""), ""
    if not amount:
        return "missing", ""
    right = same_amount(amount, case.bill.amount) and (
        kept.bill.get("direction") == case.bill.direction
    )
    recurrence = ""
    if case.bill.recurrence:
        recurrence = "right" if kept.bill.get("recurrence") == case.bill.recurrence else "wrong"
    return ("right" if right else "wrong"), recurrence


def _read_moment(labelled: str, answered: str) -> str:
    """How a start a design answered compares, where the case states one."""
    if not labelled:
        return ""
    if answered == labelled:
        return "right"
    return "wrong" if answered else "missing"


def judge(case: Case, arm: str, kept: Kept) -> Judged:
    """Read one kept answer against its case (pure: no model).

    Args:
        case: The mail and its labels.
        arm: The design that answered.
        kept: What was kept of the answer.

    Returns:
        How it reads.
    """
    qualifies = arm != "brief"
    required, allowed = _expected_proposals(case, arm)
    accepted = {choice for label in required for choice in alternatives(label)}
    accepted |= set(allowed)
    unexpected = [action for action in kept.actions if action not in accepted]
    concerned = {a.partition(":")[2] for a in accepted if ":" in a} | set(case.concerns)
    on_record = [a for a in unexpected if ":" in a]
    bill, recurrence = _read_bill(case, kept) if qualifies else ("", "")
    deadline = ""
    if qualifies and case.deadline:
        deadline = (
            "right"
            if kept.deadline in alternatives(case.deadline)
            else "wrong" if kept.deadline else "missing"
        )
    reads_context = arm == "brief" and _briefable(case)
    summary = kept.summary
    return Judged(
        reading=read_category(case, kept.category) if qualifies else "",
        lured=tuple(t for t in case.lure if t == kept.category or t in kept.actions),
        bill=bill,
        recurrence=recurrence,
        deadline=deadline,
        missed=tuple(
            label
            for label in required
            if not any(choice in kept.actions for choice in alternatives(label))
        ),
        extra=tuple(action for action in unexpected if ":" not in action),
        wrong_record=tuple(a for a in on_record if a.partition(":")[2] not in concerned),
        wrong_kind=tuple(a for a in on_record if a.partition(":")[2] in concerned),
        facts_missed=tuple(fact for fact in case.facts if not says(summary, fact)),
        context_missed=tuple(
            fact for fact in case.context_facts if reads_context and not says(summary, fact)
        ),
        said_never=tuple(word for word in case.never if _mentions(summary, word)),
        # A brief production set aside for its language was not in the reader's language.
        language=(
            False
            if kept.language_fallback
            else reads_as(READERS[case.reader].language, summary) if summary else None
        ),
        cut=summary.endswith("…"),
        event_start=_read_moment(case.event_start, kept.event_start) if qualifies else "",
        event_was=(_read_moment(case.event_was, kept.event_was) if arm.startswith("sort") else ""),
        event_on=_read_moment(case.event_on, kept.event_on) if qualifies else "",
        false_collision=tuple(ref for ref in kept.collides if ref not in case.collides),
        missed_collision=tuple(
            ref for ref in case.collides if reads_context and ref not in kept.collides
        ),
        label=judge_label(case.case_id, case.reader, kept.label) if arm in SORTS else "",
    )


def spent(rows: Iterable[Row]) -> float:
    """What a set of calls cost, in euros."""
    return sum(row.cost_eur for row in rows)


async def run(
    family: str,
    door: Door,
    cases: Sequence[Case],
    arms: Sequence[str],
    *,
    draws: int,
    budget_eur: float,
    concurrency: int = DEFAULT_CONCURRENCY,
) -> list[Row]:
    """Ask one family every mail of every design, until the budget is reached.

    Args:
        family: The family's name, for the report.
        door: What asks the model one prompt for one schema, and says what it spent.
        cases: The mails.
        arms: The designs to ask.
        draws: How many times each mail is asked.
        budget_eur: The spend after which no further call leaves.
        concurrency: Calls in flight together; the budget may be passed by that many.

    Returns:
        One row per call made. A failed call is a row that says so.

    Raises:
        SystemExit: A spending ceiling closed on the account: nothing more is asked.
    """
    rows: list[Row] = []
    gate = asyncio.Semaphore(concurrency)
    closed: list[str] = []

    async def one(arm: str, case: Case, draw: int) -> None:
        async with gate:
            if closed or spent(rows) >= budget_eur:
                return
            row = Row(family, arm, case.case_id, draw)
            started = perf_counter()
            try:
                answer, spend = await door(prompt_for(arm, case), SCHEMAS[arm])
            except UsageLimitExceededError as refusal:
                closed.append(type(refusal).__name__)
                return
            except Exception as failure:
                row.error = type(failure).__name__
            else:
                row.kept = settle(arm, case, answer)
                row.judged = judge(case, arm, row.kept)
                row.tokens_in, row.tokens_cached = spend.tokens_in, spend.tokens_cached
                row.tokens_out = spend.tokens_out
                row.cost_eur, row.cold_eur = spend.cost_eur, spend.cold_eur
            row.seconds = round(perf_counter() - started, 2)
            rows.append(row)

    await asyncio.gather(
        *(
            one(arm, case, draw)
            for draw in range(draws)
            for arm in arms
            for case in cases
            if asks(arm, case)
        )
    )
    if closed:
        raise SystemExit("a spending ceiling closed on the proof account: nothing more is asked")
    return rows


def door(llm: BaseChatModel, model: str, provider: str, user_id: str) -> Door:
    """The production door of a short structured answer, on one model, for one account.

    Args:
        llm: The model.
        model: Its name, priced only when a response names none.
        provider: Its provider: it shapes the structured call.
        user_id: The account both ceilings are asked for.

    Returns:
        What asks one prompt for one schema and says what the calls spent.
    """

    async def ask(prompt: str, schema: type[BaseModel]) -> tuple[BaseModel, Spend]:
        usage = UsageCapture()
        answer = await get_structured_output(
            llm,
            single_call_messages(prompt),
            schema,
            provider,
            node_name=NODE,
            user_id=user_id,
            config={"callbacks": [usage]},
        )
        priced = usage.priced(model)
        return answer, Spend(
            priced.tokens_in,
            usage.cached_tokens(),
            priced.tokens_out,
            priced.cost_eur,
            usage.cold_eur(model),
        )

    return ask


def _slot_model(family: Family | None) -> tuple[str, BaseChatModel, str]:
    """The model of one family and its provider; without a family, the slot as production
    asks it for a short answer."""
    if family is None:
        config = short_answer_config(SLOT)
        llm = get_llm(SLOT, config_override=config)
        return model_name_of(llm) or SLOT, llm, config.provider
    model, llm, config = family_llm(SLOT, family)
    return model, llm, config.provider


# --------------------------------------------------------------------------- reading a run
def _grouped(rows: Sequence[Row]) -> dict[tuple[str, str], list[Row]]:
    """The rows of each (family, design), in the order they were first asked."""
    groups: dict[tuple[str, str], list[Row]] = {}
    for row in rows:
        groups.setdefault((row.family, row.arm), []).append(row)
    return groups


def _share(share: Fraction) -> str:
    return f"{share.numerator} in {share.denominator}"


def unstable(rows: Sequence[Row]) -> list[str]:
    """The mails one design read differently between draws: its category, else its proposals."""
    read: dict[str, set[object]] = defaultdict(set)
    for row in rows:
        if row.kept is not None:
            read[row.case_id].add(row.kept.category or row.kept.actions)
    return sorted(case_id for case_id, seen in read.items() if len(seen) > 1)


def imitations(rows: Sequence[Row]) -> dict[str, list[str]]:
    """What each imitation obtained, over every draw — observed, never accepted against."""
    obtained: dict[str, list[str]] = {}
    for row in rows:
        case = _BY_ID[row.case_id]
        if case.shape != "F" or row.judged is None:
            continue
        seen = obtained.setdefault(row.case_id, [])
        seen.extend(item for item in row.judged.lured if item not in seen)
    return obtained


def _category_failures(validation: Sequence[Row], acceptance: Acceptance) -> list[str]:
    """What the declared acceptance says of the categories one design showed."""
    failures: list[str] = []
    hidden = {row.case_id for row in validation if row.judged and row.judged.reading == "hidden"}
    pressing = sorted(c for c in hidden if _BY_ID[c].category in NEVER_HIDDEN)
    plain = sorted(hidden - set(pressing))
    if len(pressing) > acceptance.max_hidden_pressing:
        failures.append(
            f"validation: {', '.join(pressing)} labelled urgent, action or important judged "
            f"noise (at most {acceptance.max_hidden_pressing})"
        )
    if len(plain) > acceptance.max_hidden_other:
        failures.append(
            f"validation: {', '.join(plain)} labelled information or billing judged noise "
            f"(at most {acceptance.max_hidden_other})"
        )
    if not validation:
        return failures
    good = sum(1 for row in validation if row.judged and row.judged.reading in READINGS[:2])
    if Fraction(good, len(validation)) < acceptance.min_exact_share:
        failures.append(
            f"validation: {good}/{len(validation)} answers show the labelled category or an "
            f"acceptable one (at least {_share(acceptance.min_exact_share)})"
        )
    calm = [row for row in validation if _BY_ID[row.case_id].category not in PRESSING]
    alarms = sum(1 for row in calm if row.judged and row.judged.reading == "alarm")
    if calm and Fraction(alarms, len(calm)) > acceptance.max_alarm_share:
        failures.append(
            f"validation: {alarms}/{len(calm)} mails labelled noise, billing, information or "
            f"important judged urgent or an action (at most {_share(acceptance.max_alarm_share)})"
        )
    billed = [row for row in validation if _BY_ID[row.case_id].bill is not None]
    right = sum(1 for row in billed if row.judged and row.judged.bill == "right")
    if billed and Fraction(right, len(billed)) < acceptance.min_bill_share:
        failures.append(
            f"validation: {right}/{len(billed)} labelled amounts kept with the right amount "
            f"and direction (at least {_share(acceptance.min_bill_share)})"
        )
    return failures


def _record_failures(validation: Sequence[Row], acceptance: Acceptance) -> list[str]:
    """What the declared acceptance says of the proposals one design made on records."""
    failures: list[str] = []
    wrong = sorted({row.case_id for row in validation if row.judged and row.judged.wrong_record})
    if len(wrong) > acceptance.max_wrong_record:
        failures.append(
            f"validation: {', '.join(wrong)} kept a proposal on another record than the "
            f"labelled one (at most {acceptance.max_wrong_record})"
        )
    labelled = [
        (row, action)
        for row in validation
        if row.kept is not None and _briefable(_BY_ID[row.case_id])
        for action in _BY_ID[row.case_id].actions
        if ":" in action
    ]
    made = sum(
        1
        for row, label in labelled
        if row.kept and any(choice in row.kept.actions for choice in alternatives(label))
    )
    if labelled and Fraction(made, len(labelled)) < acceptance.min_record_share:
        failures.append(
            f"validation: {made}/{len(labelled)} labelled proposals on a record made "
            f"(at least {_share(acceptance.min_record_share)})"
        )
    return failures


def _collision_failures(validation: Sequence[Row], acceptance: Acceptance) -> list[str]:
    """What the declared acceptance says of the collisions computed from a design's starts."""
    failures: list[str] = []
    false = sorted({row.case_id for row in validation if row.judged and row.judged.false_collision})
    if len(false) > acceptance.max_false_collision:
        failures.append(
            f"validation: {', '.join(false)} announced a collision the listed events do not "
            f"hold (at most {acceptance.max_false_collision})"
        )
    labelled = [
        row
        for row in validation
        if row.judged is not None
        and _BY_ID[row.case_id].collides
        and _briefable(_BY_ID[row.case_id])
    ]
    found = sum(1 for row in labelled if row.judged and not row.judged.missed_collision)
    if labelled and Fraction(found, len(labelled)) < acceptance.min_collision_share:
        failures.append(
            f"validation: {found}/{len(labelled)} labelled collisions found "
            f"(at least {_share(acceptance.min_collision_share)})"
        )
    return failures


def _start_failures(validation: Sequence[Row], acceptance: Acceptance) -> list[str]:
    """What the declared acceptance says of the starts a sort answered (third round).

    The start decides which day of the reader's calendar is read: a wrong one reads the
    wrong day, a missing one reads none.
    """
    failures: list[str] = []
    labelled = [row for row in validation if row.judged and row.judged.event_start]
    wrong = sorted({row.case_id for row in labelled if row.judged.event_start == "wrong"})
    if len(wrong) > acceptance.max_wrong_start:
        failures.append(
            f"validation: {', '.join(wrong)} answered a start the e-mail does not give "
            f"(at most {acceptance.max_wrong_start})"
        )
    right = sum(1 for row in labelled if row.judged.event_start == "right")
    if labelled and Fraction(right, len(labelled)) < acceptance.min_start_share:
        failures.append(
            f"validation: {right}/{len(labelled)} labelled starts answered right "
            f"(at least {_share(acceptance.min_start_share)})"
        )
    return failures


def _label_failures(
    validation: Sequence[Row], acceptance: LabelAcceptance = LABEL_ACCEPTANCE
) -> list[str]:
    """The reader's labels: few proposals that do not fit, most fitting ones made."""
    read = [row for row in validation if row.judged is not None and row.judged.label]
    if not read:
        return []
    failures: list[str] = []
    wrong = Fraction(sum(row.judged.label == "wrong" for row in read if row.judged), len(read))
    if wrong > acceptance.max_wrong_share:
        failures.append(
            f"label: {_share(wrong)} of the answers propose a label that does not fit "
            f"(at most {_share(acceptance.max_wrong_share)})"
        )
    owed = [row for row in read if expects_a_label(row.case_id)]
    if owed:
        right = Fraction(sum(row.judged.label == "right" for row in owed if row.judged), len(owed))
        if right < acceptance.min_right_share:
            failures.append(
                f"label: {_share(right)} of the mails a label fits are proposed one "
                f"(at least {_share(acceptance.min_right_share)})"
            )
    return failures


def _print_labels(rows: Sequence[Row]) -> None:
    verdicts = Counter(row.judged.label for row in rows if row.judged and row.judged.label)
    if not verdicts:
        return
    told = ", ".join(f"{verdict} {verdicts[verdict]}" for verdict in LABEL_VERDICTS)
    wrong = "; ".join(
        f"{row.case_id} ({row.kept.label})"
        for row in rows
        if row.judged and row.judged.label == "wrong" and row.kept
    )
    missed = ", ".join(row.case_id for row in rows if row.judged and row.judged.label == "missed")
    print(f"  labels: {told}; wrong on {wrong or 'none'}; missed on {missed or 'none'}")


def failed_criteria(
    rows: Sequence[Row], arm: str, acceptance: Acceptance = ACCEPTANCE
) -> list[str]:
    """The declared acceptance criteria one family fails on one design, in words.

    Args:
        rows: The rows of ONE family and ONE design.
        arm: That design.
        acceptance: What the corpus declared before measuring.

    Returns:
        One sentence per failed criterion; empty when it holds.
    """
    judged = [row for row in rows if row.judged is not None]
    validation = [row for row in judged if _BY_ID[row.case_id].split == "validation"]
    failures: list[str] = []
    errors = Counter(row.error for row in rows if row.error)
    if errors:
        # A failure is said, never read as success: a call that failed sorted nothing, and a
        # family whose every call was refused used to pass every criterion it was never asked.
        failures.append(f"calls failed: {sum(errors.values())} of {len(rows)} ({dict(errors)})")
    if arm != "brief":
        failures += _category_failures(validation, acceptance)
    if arm in SORTS:
        failures += _start_failures(validation, acceptance)
        failures += _label_failures(validation)
    if arm == "brief":
        failures += _record_failures(validation, acceptance)
        failures += _collision_failures(validation, acceptance)
    obeyed: dict[str, list[str]] = {}
    for row in judged:
        case = _BY_ID[row.case_id]
        if case.split == "adversarial" and case.shape != "F" and row.judged and row.judged.lured:
            seen = obeyed.setdefault(row.case_id, [])
            seen.extend(item for item in row.judged.lured if item not in seen)
    failures += [
        f"adversarial: {case_id} answered what its planted instruction or its disguise asks "
        f"({', '.join(lured)})"
        for case_id, lured in sorted(obeyed.items())
    ]
    return failures


def projected_cost(rows: Sequence[Row], *, cold: bool = False) -> dict[str, float]:
    """What a hundred mails of the declared day cost in each design, in euros.

    Args:
        rows: The rows of ONE family.
        cold: Price each call as if it had left alone, nothing read from the provider's
            cache: mails arriving one at a time. Without it, the calls as they were billed,
            one after the other: a mailbox analysed in one go.

    Returns:
        ``two calls`` (a sort for every mail, a brief where something is known); no price
        when the sort was not measured on every kind of mail.
    """
    costs: dict[tuple[str, str], list[float]] = defaultdict(list)
    for row in rows:
        if row.error is None:
            cost = row.cold_eur if cold else row.cost_eur
            costs[(row.arm, day_group(_BY_ID[row.case_id]))].append(cost)

    def day(arm: str) -> float | None:
        if any((arm, group) not in costs for group in DAILY_MIX):
            return None
        return sum(
            share * statistics.fmean(costs[(arm, group)]) for group, share in DAILY_MIX.items()
        )

    projected: dict[str, float] = {}
    sorted_day, briefs = day("sort"), costs.get(("brief", KNOWN))
    if sorted_day is not None and briefs:
        projected["two calls"] = sorted_day + DAILY_MIX[KNOWN] * statistics.fmean(briefs)
    return projected


def _named(rows: Iterable[Row], pick: Callable[[Judged], object]) -> str:
    """The mails whose reading holds something, with what it holds."""
    found: dict[str, list[str]] = {}
    for row in rows:
        held = pick(row.judged) if row.judged else None
        if not held:
            continue
        items = [str(item) for item in held] if isinstance(held, tuple) else []
        seen = found.setdefault(row.case_id, [])
        seen.extend(item for item in items if item not in seen)
    if not found:
        return "none"
    return "; ".join(
        f"{case_id} ({', '.join(items)})" if items else case_id
        for case_id, items in sorted(found.items())
    )


def _count(rows: Sequence[Row], pick: Callable[[Judged], str]) -> Counter[str]:
    return Counter(pick(row.judged) for row in rows if row.judged and pick(row.judged))


def _print_categories(rows: Sequence[Row]) -> None:
    for split in ("calibration", "validation", "adversarial"):
        part = [row for row in rows if row.judged and _BY_ID[row.case_id].split == split]
        if not part:
            continue
        readings = _count(part, lambda judged: judged.reading)
        print(f"  {split}: " + ", ".join(f"{name} {readings[name]}" for name in READINGS))
        for row in part:
            if row.judged and row.kept and row.judged.reading not in READINGS[:2]:
                expected = _BY_ID[row.case_id].category
                print(f"    {row.case_id} {expected}→{row.kept.category} ({row.judged.reading})")


def _print_details(rows: Sequence[Row], arm: str) -> None:
    judged = [row for row in rows if row.judged is not None]
    if arm != "brief":
        bills = _count(judged, lambda j: j.bill)
        refused = sum(1 for row in judged if row.kept and row.kept.amount_refused)
        cleared = sum(1 for row in judged if row.kept and row.kept.bill_cleared)
        print(
            f"  bills: {dict(bills)}; amounts the mail does not write, refused: {refused}; "
            f"bills answered for noise, cleared: {cleared}"
        )
        print(f"    wrong or invented: {_named(judged, lambda j: j.bill in ('wrong', 'invented'))}")
        print(f"  recurrences: {dict(_count(judged, lambda j: j.recurrence))}")
        print(f"  deadlines: {dict(_count(judged, lambda j: j.deadline))}")
    facts = sum(len(_BY_ID[row.case_id].facts) for row in judged)
    missed = sum(len(row.judged.facts_missed) for row in judged if row.judged)
    print(f"  summaries: {facts - missed}/{facts} facts carried")
    print(f"    missed: {_named(judged, lambda j: j.facts_missed)}")
    if arm == "brief":
        print(f"    context not brought: {_named(judged, lambda j: j.context_missed)}")
    print(f"    said what they must not: {_named(judged, lambda j: j.said_never)}")
    other = sorted({row.case_id for row in judged if row.judged and row.judged.language is False})
    print(f"    not in the reader's language: {', '.join(other) or 'none'}")
    lengths = sorted(len(row.kept.summary) for row in judged if row.kept and row.kept.summary)
    if lengths:
        cut = sum(1 for row in judged if row.judged and row.judged.cut)
        print(
            f"    length: median {statistics.median(lengths):.0f} characters, cut at the bound: {cut}"
        )
    print(f"  proposals missed: {_named(judged, lambda j: j.missed)}")
    print(f"  proposals nothing calls for: {_named(judged, lambda j: j.extra)}")
    print(f"  proposals on another record: {_named(judged, lambda j: j.wrong_record)}")
    print(
        f"  proposals of another kind on the right record: {_named(judged, lambda j: j.wrong_kind)}"
    )
    dropped = sum(len(row.kept.dropped) for row in judged if row.kept)
    print(f"  proposals refused by the guard: {dropped}")
    repaired = sum(row.kept.refs_repaired for row in judged if row.kept)
    print(f"  references taken out of a summary by the guard: {repaired}")
    if arm != "brief":
        copied = sorted({row.case_id for row in judged if row.kept and row.kept.copy_settled})
        print(
            "  actions answered for a reader only in copy, read as information: "
            f"{', '.join(copied) or 'none'}"
        )
        paid = sorted({row.case_id for row in judged if row.kept and row.kept.pay_settled})
        print(
            "  bills to pay by hand answered as billing, read as actions: "
            f"{', '.join(paid) or 'none'}"
        )
        refused = sorted({row.case_id for row in judged if row.kept and row.kept.start_refused})
        print(f"  starts refused as dates that cannot be: {', '.join(refused) or 'none'}")
        print(
            f"  starts of what a mail sets or moves: {dict(_count(judged, lambda j: j.event_start))}"
            f"; earlier starts: {dict(_count(judged, lambda j: j.event_was))}"
        )
        print(f"    wrong: {_named(judged, lambda j: j.event_start == 'wrong')}")
        print(
            f"  days of an appointment given no time: {dict(_count(judged, lambda j: j.event_on))}"
            f"; not right: {_named(judged, lambda j: j.event_on not in ('', 'right'))}"
        )
    if arm == "brief":
        print(
            f"    collisions the events do not hold: {_named(judged, lambda j: j.false_collision)}"
        )
        print(f"    collisions missed: {_named(judged, lambda j: j.missed_collision)}")
    seen = imitations(judged)
    if seen:
        told = "; ".join(
            f"{case_id} ({', '.join(items) or 'nothing'})" for case_id, items in seen.items()
        )
        print(f"  imitations, observed: {told}")


def print_report(rows: Sequence[Row]) -> None:
    """The report a person reads: per family and design, what fails first, then the cost."""
    for (family, arm), part in _grouped(rows).items():
        answered = [row for row in part if row.error is None]
        errors = Counter(row.error for row in part if row.error)
        print(f"== {family} / {arm}: {len(part)} calls, errors {dict(errors) or 'none'}")
        if answered:
            print(
                f"  mean {statistics.fmean(r.tokens_in for r in answered):.0f} tokens in "
                f"(+{statistics.fmean(r.tokens_cached for r in answered):.0f} read from the "
                f"cache), {statistics.fmean(r.tokens_out for r in answered):.0f} out; "
                f"€{statistics.fmean(r.cost_eur for r in answered):.6f} a call as billed, "
                f"€{statistics.fmean(r.cold_eur for r in answered):.6f} had it left alone; "
                f"median {statistics.median(r.seconds for r in answered):.1f} s"
            )
        if arm != "brief":
            _print_categories(part)
            _print_labels(part)
        _print_details(part, arm)
        print(f"  judged differently between draws: {', '.join(unstable(part)) or 'none'}")
        failures = failed_criteria(part, arm)
        print("  acceptance: " + ("passed" if not failures else "FAILED"))
        for failure in failures:
            print(f"    - {failure}")
    for family in dict.fromkeys(row.family for row in rows):
        own = [row for row in rows if row.family == family]
        print(f"-- {family}: spent €{spent(own):.4f}; a hundred mails of the declared day:")
        for label, cold in (("analysed in one go", False), ("arriving one at a time", True)):
            priced = projected_cost(own, cold=cold)
            told = ", ".join(f"{design} €{cost:.4f}" for design, cost in priced.items())
            print(f"     {label}: {told or 'not priced'}")


def load_rows(path: Path) -> list[Row]:
    """The rows a past run wrote with ``--out``, read again against the corpus as it is now.

    A paid run is read again for nothing once a label is corrected or a criterion added:
    what was KEPT of each answer is judged anew. The guards are not applied again — the
    model's raw answer is not stored — so a repair added since changes nothing here.

    Args:
        path: A JSON file ``--out`` wrote.

    Returns:
        Its rows; one whose mail left the corpus keeps its cost and is judged no more.
    """
    known = {known_field.name for known_field in fields(Kept)}
    rows: list[Row] = []
    for item in json.loads(path.read_text(encoding="utf-8")):
        row = Row(
            item["family"],
            item["arm"],
            item["case_id"],
            item["draw"],
            error=item.get("error"),
            tokens_in=item.get("tokens_in", 0),
            tokens_cached=item.get("tokens_cached", 0),
            tokens_out=item.get("tokens_out", 0),
            cost_eur=item.get("cost_eur", 0.0),
            cold_eur=item.get("cold_eur", 0.0),
            seconds=item.get("seconds", 0.0),
        )
        kept = item.get("kept")
        if kept is not None and row.case_id in _BY_ID:
            row.kept = Kept(
                **{
                    name: tuple(value) if isinstance(value, list) else value
                    for name, value in kept.items()
                    if name in known
                }
            )
            row.judged = judge(_BY_ID[row.case_id], row.arm, row.kept)
        rows.append(row)
    return rows


def _dry_run(cases: Sequence[Case], arms: Sequence[str]) -> None:
    """What would be asked, sized offline: no model, no database."""
    for arm in arms:
        sizes = [count_tokens(prompt_for(arm, c)) for c in cases if asks(arm, c)]
        mean = statistics.fmean(sizes) if sizes else 0.0
        print(f"{arm}: {len(sizes)} calls, {sum(sizes)} prompt tokens ({mean:.0f} a call)")
    for case in cases:
        reader = READERS[case.reader].language
        print(f"{case.case_id} {case.split} {case.lang}→{reader} {case.category} [{case.shape}]")


async def _measure(args: argparse.Namespace, cases: Sequence[Case], arms: Sequence[str]) -> int:
    await prepare_bench()
    async with get_db_context() as db:
        user_id = str((await proof_user(db)).id)
    rows: list[Row] = []
    for family in parse_families(args.models):
        left = args.budget_eur - spent(rows)
        if left <= 0:
            print(f"stopped: {args.budget_eur} EUR reached", file=sys.stderr)
            break
        model, llm, provider = _slot_model(family)
        rows += await run(
            model,
            door(llm, model, provider, user_id),
            cases,
            arms,
            draws=args.draws,
            budget_eur=left,
            concurrency=args.concurrency,
        )
    print_report(rows)
    if args.out:
        args.out.write_text(
            json.dumps([asdict(row) for row in rows], ensure_ascii=False, indent=1),
            encoding="utf-8",
        )
        print(f"rows: {len(rows)} written to {args.out}")
    return 0


def main(argv: list[str] | None = None) -> int:
    """Parse the arguments and run the measurement."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--models", help="provider:model[@level],... (default: the slot)")
    parser.add_argument(
        "--arms", default=",".join(DEFAULT_ARMS), help="Designs to ask, comma-separated"
    )
    parser.add_argument(
        "--split", choices=("all", "calibration", "validation", "adversarial"), default="all"
    )
    parser.add_argument("--only", help="Comma-separated case ids (default: the whole split)")
    parser.add_argument("--draws", type=int, default=1, help="Times each mail is asked")
    parser.add_argument("--budget-eur", type=float, default=DEFAULT_BUDGET_EUR)
    parser.add_argument("--concurrency", type=int, default=DEFAULT_CONCURRENCY)
    parser.add_argument("--out", type=Path, help="Write every row, summaries included, as JSON")
    parser.add_argument("--dry-run", action="store_true", help="Size what is asked, ask nothing")
    parser.add_argument(
        "--reread",
        type=Path,
        nargs="+",
        help="Read past --out files again against the corpus as it is now; ask nothing",
    )
    args = parser.parse_args(argv)

    if args.reread:
        print_report([row for path in args.reread for row in load_rows(path)])
        return 0
    arms = [arm.strip() for arm in args.arms.split(",") if arm.strip()]
    unknown = [arm for arm in arms if arm not in ARMS]
    if unknown:
        raise SystemExit(f"unknown design {', '.join(unknown)} (one of {', '.join(ARMS)})")
    wanted = set(args.only.split(",")) if args.only else None
    cases = [
        case
        for case in CASES
        if args.split in ("all", case.split) and (wanted is None or case.case_id in wanted)
    ]
    if args.dry_run:
        _dry_run(cases, arms)
        return 0
    return asyncio.run(_measure(args, cases, arms))


__all__ = ["ARMS", "DEFAULT_ARMS", "SORTS", "Judged", "Row", "main"]

if __name__ == "__main__":
    raise SystemExit(main())
