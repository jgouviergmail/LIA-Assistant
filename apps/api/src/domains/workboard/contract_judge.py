"""The check of a ticket's contract: one short structured call after a run (lot 29b).

What the check reads is EVIDENCE, and the evidence is what the TICKET holds: every
answer LIA filed on it and the acts of every run that ran it
(:mod:`src.domains.workboard.record_queries`) — a point an earlier pass kept is
still kept, and one run's silence about it proves nothing. Both travel inside the
external-content envelope — an answer may quote a mail or a page, and an act's
line carries what a tool was given — so nothing a stranger wrote can tell the
check what to report. A cut of either is said to the model, outside any envelope.
The points are the owner's own words. The static rules sit above the prompt's
marker and only the data changes below it (ADR-309).

The call bills through the handler its CALLER hands it (``LLM_SPEND_ROADS``:
CALLER — the runner's accounting under the ticket's own run, a bench's capture),
and both ceilings are asked at the structured door, which raises past one. A
failure is never absorbed here: what a check that did not answer decides is the
contract's rule (« not verified »), not this module's.
"""

from __future__ import annotations

from collections.abc import Sequence
from functools import lru_cache
from typing import Literal
from uuid import UUID

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.runnables import RunnableConfig
from pydantic import Field

from src.core.config import settings
from src.core.constants import (
    WORKBOARD_CONTRACT_ACTS_MAX,
    WORKBOARD_CONTRACT_JUDGE_LLM_TYPE,
    WORKBOARD_CONTRACT_NOTE_MAX_CHARS,
    WORKBOARD_CONTRACT_QUESTION_MAX_CHARS,
)
from src.core.external_content import wrap_external_content
from src.core.i18n import get_language_name
from src.core.llm_agent_config import LLMAgentConfig
from src.core.llm_config_helper import get_llm_config_for_agent
from src.core.prompt_layout import single_call_messages
from src.core.prompt_store import parse_prompt_sections, read_prompt_file
from src.domains.workboard.contract import Finding
from src.infrastructure.llm import get_llm
from src.infrastructure.llm.output_schema import OutputSchema
from src.infrastructure.llm.structured_output import get_structured_output
from src.infrastructure.owner_identity import OwnerIdentity, owner_identity_block
from src.infrastructure.owner_identity_reader import load_owner_identity

#: How the evidence is named in its envelopes.
_ANSWER_SOURCE = "workboard run answer"
_ANSWER_TYPE = "workboard_answer"
_ACTS_SOURCE = "workboard run acts"
_ACTS_TYPE = "workboard_acts"


class JudgedPoint(OutputSchema):
    """What the check found for one point."""

    number: int = Field(description="The point's number, as listed.")
    status: Literal["met", "missing", "blocked"] = Field(
        description="What the evidence shows for this point."
    )
    evidence: str = Field(
        description="What proves it, what is missing, or why only the person can unblock it."
    )


class ContractJudgement(OutputSchema):
    """The check's whole report, sent fixed-shape and read leniently (ADR-306 amendment).

    No length bound lives here: the verdict CUTS what the check wrote
    (``WORKBOARD_CONTRACT_NOTE_MAX_CHARS``, ``..._QUESTION_MAX_CHARS``), which the
    prompt states, so a long note costs no verdict. ``question`` is sent required
    (the prompt says it is empty when nothing is blocked); a model that leaves it
    out is read as asking nothing.
    """

    findings: list[JudgedPoint] = Field(description="One entry per point listed, in their order.")
    question: str = Field(
        default="", description="What the person must answer when a point is blocked; else empty."
    )


@lru_cache(maxsize=1)
def _lines() -> dict[str, str]:
    """The check's one-line scaffolds, read once from the store."""
    return dict(parse_prompt_sections(read_prompt_file("workboard_contract_judge_lines"), 2))


def _acts_block(acts: Sequence[str]) -> str:
    """The ticket's acts as data: the latest ones, the cut said before the envelope."""
    lines = _lines()
    shown = list(acts[-WORKBOARD_CONTRACT_ACTS_MAX:])
    if not shown:
        return lines["no_acts"]
    block = wrap_external_content(
        "\n".join(f"- {act}" for act in shown), source_url=_ACTS_SOURCE, source_type=_ACTS_TYPE
    )
    if len(acts) > len(shown):
        block = lines["acts_cut"].format(count=len(acts) - len(shown)) + "\n" + block
    return block


def _answers_block(answers: Sequence[str], left_out: int) -> str:
    """LIA's answers as data, one envelope each, numbered oldest first."""
    lines = _lines()
    filed = [answer for answer in answers if answer.strip()]
    parts = [lines["answers_cut"].format(count=left_out)] if left_out > 0 else []
    for number, answer in enumerate(filed, start=1):
        parts.append(lines["answer_head"].format(number=number, total=len(filed)))
        parts.append(
            wrap_external_content(answer, source_url=_ANSWER_SOURCE, source_type=_ANSWER_TYPE)
        )
    return "\n".join(parts)


def render_judge_prompt(
    *,
    criteria: Sequence[str],
    answers: Sequence[str],
    acts: Sequence[str],
    language: str,
    answers_left_out: int = 0,
    identity: OwnerIdentity | None = None,
) -> str:
    """The check's prompt, its data below the marker.

    Args:
        criteria: The owner's points, in order.
        answers: What LIA filed on the ticket, oldest first, the checked run's last.
        acts: The succeeded acts of the ticket's runs, oldest first, one sentence each.
        language: The holder's language: the notes and the question are theirs.
        answers_left_out: How many older answers the ticket holds beyond ``answers``.
        identity: Who the person is (ADR-412): « send me the report » is met by an act
            aimed at their own address; None states nothing.

    Returns:
        The rendered prompt.
    """
    return read_prompt_file("workboard_contract_judge_prompt").format(
        owner_identity=owner_identity_block(identity) if identity else "",
        evidence_max_chars=WORKBOARD_CONTRACT_NOTE_MAX_CHARS,
        question_max_chars=WORKBOARD_CONTRACT_QUESTION_MAX_CHARS,
        language_name=get_language_name(language),
        criteria="\n".join(f'{number}. "{text}"' for number, text in enumerate(criteria, 1)),
        acts=_acts_block(acts),
        answers=_answers_block(answers, answers_left_out),
    )


async def judge_contract(
    *,
    criteria: Sequence[str],
    answers: Sequence[str],
    acts: Sequence[str],
    language: str,
    user_id: UUID,
    tokens: BaseCallbackHandler,
    config: LLMAgentConfig | None = None,
    answers_left_out: int = 0,
) -> tuple[list[Finding], str]:
    """Ask the contract's slot what the evidence shows, point by point.

    Args:
        criteria: The owner's points, in order.
        answers: What LIA filed on the ticket, oldest first, the checked run's last.
        acts: The succeeded acts of the ticket's runs, oldest first, one sentence each.
        language: The holder's language.
        user_id: The account the run executed on: it pays, and its ceilings ask.
        tokens: What records the call's tokens — the run's accounting, a bench's
            capture.
        config: The slot's settings, another family on them when a bench says so;
            the slot as the database configures it otherwise.
        answers_left_out: How many older answers the ticket holds beyond ``answers``.

    Returns:
        The findings as the model wrote them, and its question.

    Raises:
        UsageLimitExceededError: A ceiling refused the call; nothing was asked.
        StructuredOutputError: The model gave no answer the schema reads.
    """
    asked = (
        get_llm_config_for_agent(settings, WORKBOARD_CONTRACT_JUDGE_LLM_TYPE)
        if config is None
        else config
    )
    report = await get_structured_output(
        get_llm(WORKBOARD_CONTRACT_JUDGE_LLM_TYPE, config_override=config),
        single_call_messages(
            render_judge_prompt(
                criteria=criteria,
                answers=answers,
                acts=acts,
                language=language,
                answers_left_out=answers_left_out,
                identity=await load_owner_identity(user_id),
            )
        ),
        ContractJudgement,
        asked.provider,
        node_name=WORKBOARD_CONTRACT_JUDGE_LLM_TYPE,
        user_id=user_id,
        config=RunnableConfig(callbacks=[tokens]),
    )
    findings = [Finding(point.number, point.status, point.evidence) for point in report.findings]
    return findings, report.question
