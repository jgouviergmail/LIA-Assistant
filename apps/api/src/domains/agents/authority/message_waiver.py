"""Whether the person's own message dispenses THIS act from its card (ADR-418, C4).

Two readings, in this order, and both must say yes:

- a STRUCTURAL one (C3): every target the act reaches is named in the person's own
  message — the very address, the very number; the person's own space needs no name. A
  target that only content read during the turn named (an e-mail, a page) is not in their
  words, so it always asks: an injected address is never reached without a card.
- a reading by MEANING: a model reads ONLY the person's message and the act, never what a
  tool read, and answers whether those words dispense this act from its confirmation,
  citing them; the citation is checked against the message. Never a list of words in six
  languages.

Any doubt asks — a failed call, a citation the message does not hold, a target it does
not name. Nothing here grants anything: a waiver answers one card, once.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Final

import structlog
from langchain_core.runnables import RunnableConfig
from pydantic import Field

from src.core.config import settings
from src.core.llm_config_helper import get_llm_config_for_agent
from src.core.prompt_layout import single_call_messages
from src.core.prompt_store import parse_prompt_sections, read_prompt_file
from src.domains.agents.authority.acts import (
    Act,
    ActReach,
    Target,
    TargetKind,
    act_reach,
    normalize_target,
)
from src.domains.agents.effects.draft_approval import MESSAGE_WAIVER_KIND
from src.domains.agents.prompts import load_prompt
from src.infrastructure.llm.factory import get_llm
from src.infrastructure.llm.output_schema import OutputSchema
from src.infrastructure.llm.structured_output import get_structured_output

logger = structlog.get_logger(__name__)

#: The slot whose model reads the person's words about a confirmation.
WAIVER_SLOT: Final = "hitl_classifier"
#: Shorter, a citation could be found in any message by chance.
WAIVER_PASSAGE_MIN_CHARS: Final = 6
#: An address as a person types it, whatever text surrounds it (CJK included).
_ADDRESS: Final = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
#: A run that may be a phone number: digits and the separators people write between them.
_PHONE: Final = re.compile(r"\+?\d[\d\s().\-]{6,}\d")


class WaiverVerdict(OutputSchema):
    """What the model read in the person's message about THIS act's confirmation."""

    waives_confirmation: bool = Field(
        ...,
        description="True only when the person's own words dispense this act from its "
        "confirmation.",
    )
    passage: str = Field(
        default="",
        description="The exact words of the message that waive the confirmation, copied "
        "verbatim; empty when there are none.",
    )


@dataclass(frozen=True)
class MessageWaiver:
    """A card the person's own words answered: the act, and the words that did."""

    act: Act
    passage: str

    def decision_fields(self) -> dict[str, str]:
        """How a decision entry says the person's words approved it, for the executor to file.

        The draft it decides is its reference, as for the card (``draft_executor``).
        """
        return {"approval_kind": MESSAGE_WAIVER_KIND}


@lru_cache(maxsize=1)
def _act_texts() -> dict[str, str]:
    """What each act does, as the model is told it (a versioned lines file)."""
    return dict(parse_prompt_sections(read_prompt_file("act_message_waiver_acts"), 2))


def named_targets(message: str) -> frozenset[Target]:
    """Every address and number the message itself names, in the form a reach yields.

    Args:
        message: The person's own message.

    Returns:
        The targets the message names; the person's own space is never among them.
    """
    found: set[Target] = set()
    for match in _ADDRESS.finditer(message):
        address = normalize_target(TargetKind.ADDRESS, match.group(0).rstrip("."))
        if address is not None:
            found.add(address)
    for match in _PHONE.finditer(message):
        line = normalize_target(TargetKind.PHONE, match.group(0))
        if line is not None:
            found.add(line)
    return frozenset(found)


def targets_in_words(message: str, reach: ActReach) -> bool:
    """Whether every target the act reaches is named in the person's own message (C3).

    Args:
        message: The person's own message.
        reach: The act and its targets.

    Returns:
        True when each address and number is in the message; the own space needs no name.
    """
    named = named_targets(message)
    return all(target.kind is TargetKind.OWN or target in named for target in reach.targets)


def cites_the_message(message: str, passage: str) -> bool:
    """Whether a citation is the message's own words, spacing and case aside.

    Args:
        message: The person's own message.
        passage: What the model cited.

    Returns:
        True when the citation, long enough to mean something, is in the message.
    """
    cited = " ".join(passage.split()).casefold()
    return len(cited) >= WAIVER_PASSAGE_MIN_CHARS and cited in " ".join(message.split()).casefold()


def _rendered(message: str, reach: ActReach) -> str:
    """The prompt the model reads: the act, its targets, the message — nothing else."""
    targets = "\n".join(f"- {target.kind.value}: {target.key}" for target in reach.targets)
    return load_prompt("act_message_waiver_prompt").format(
        act=_act_texts()[reach.act.value], targets=targets, message=message
    )


async def _read(
    message: str, reach: ActReach, config: RunnableConfig | None
) -> WaiverVerdict | None:
    """The model's reading of the message, or None when it could not be had."""
    try:
        return await get_structured_output(
            llm=get_llm(llm_type=WAIVER_SLOT),
            messages=single_call_messages(_rendered(message, reach)),
            schema=WaiverVerdict,
            provider=get_llm_config_for_agent(settings, WAIVER_SLOT).provider,
            node_name="act_message_waiver",
            config=config,
        )
    except Exception as exc:  # doubt asks: a failed reading is no waiver
        logger.warning(
            "act_message_waiver_unread", act=reach.act.value, error_type=type(exc).__name__
        )
        return None


async def message_waiver(
    message: str,
    draft_type: str,
    content: Mapping[str, Any],
    config: RunnableConfig | None = None,
) -> MessageWaiver | None:
    """The person's own words that dispense this draft from its card, if they do.

    Args:
        message: The person's own message of the turn.
        draft_type: The draft's type.
        content: What the card would show.
        config: The run's configuration, for the call's accounting.

    Returns:
        The waiver, or None: the card asks.
    """
    reach = act_reach(draft_type, content)
    if reach is None or not message.strip() or not targets_in_words(message, reach):
        return None
    verdict = await _read(message, reach, config)
    if verdict is None or not verdict.waives_confirmation:
        return None
    if not cites_the_message(message, verdict.passage):
        logger.info("act_message_waiver_citation_refused", act=reach.act.value)
        return None
    return MessageWaiver(reach.act, verdict.passage.strip())
