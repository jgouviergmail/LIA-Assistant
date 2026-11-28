"""Theatre-specific role, rubric and prompt composition over private training evidence."""

import json
from datetime import datetime
from typing import Final, get_args
from uuid import UUID

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import (
    BRAVE_SEARCH_MAX_QUERY_CHARS,
    BRAVE_SEARCH_MAX_QUERY_WORDS,
    TRAINING_ACTOR_REPLY_MAX_CHARS,
    TRAINING_ACTOR_SLOT,
    TRAINING_FEEDBACK_MAX_CHARS,
    TRAINING_FEEDBACK_MAX_ITEMS,
    TRAINING_FEEDBACK_SLOT,
    TRAINING_GOAL_MAX_CHARS,
    TRAINING_RESEARCH_SLOT,
)
from src.core.i18n import resolve_language
from src.core.prompt_store import parse_prompt_sections
from src.domains.agents.prompts.prompt_loader import load_prompt
from src.domains.training.errors import invalid_answer, refuse
from src.domains.training.evidence import ActorReply, Evidence
from src.domains.training.feedback import Feedback, GeneratedFeedback
from src.domains.training.history_window import before_context, fiction, omitted_note
from src.domains.training.live_budget import fitted
from src.domains.training.models import TrainingAttempt
from src.domains.training.research_policy import latest_research, require_reply_research
from src.domains.training.research_schemas import SearchIntent
from src.domains.training.run_schemas import RunRequest
from src.domains.training.schemas import AttemptContent, Preparation
from src.domains.training.types import TrainingSlot

TheatreAnswer = ActorReply | Feedback | SearchIntent
#: What each Theatre call answers; a feedback is read as generated, then as published.
_ANSWERS: Final[dict[str, type[ActorReply | GeneratedFeedback | SearchIntent]]] = {
    "actor": ActorReply,
    "feedback": GeneratedFeedback,
    "research_before": SearchIntent,
    "research_during": SearchIntent,
}


def slot_for(purpose: str) -> TrainingSlot:
    """Only the declared model roles may acquire a native slot."""
    if purpose == "actor":
        return TRAINING_ACTOR_SLOT
    if purpose == "feedback":
        return TRAINING_FEEDBACK_SLOT
    if purpose in {"research_before", "research_during"}:
        return TRAINING_RESEARCH_SLOT
    raise ValueError("training_unknown_model_role")


def messages_for(
    purpose: str, content: AttemptContent, language: str, *, omitted: int = 0
) -> list[SystemMessage | HumanMessage]:
    """Compose fiction alone; no personality, conversation, memory or ordinary graph.

    A call may leave its ``omitted`` earliest turns out (``history_window``), and the line
    saying so precedes the private context.
    """
    if purpose == "actor":
        return _actor_messages(content, language, omitted)
    version = content.policy_version
    if purpose == "feedback":
        prompt = load_prompt("theatre_feedback_prompt", version=version).format(
            scenario=_scenario(content),
            observations_max=TRAINING_FEEDBACK_MAX_ITEMS,
            feedback_max_chars=TRAINING_FEEDBACK_MAX_CHARS,
            goal_max_chars=TRAINING_GOAL_MAX_CHARS,
            response_schema=json.dumps(GeneratedFeedback.model_json_schema()),
        )
    elif purpose in {"research_before", "research_during"}:
        prompt = load_prompt("theatre_research_prompt", version=version).format(
            max_query_words=BRAVE_SEARCH_MAX_QUERY_WORDS,
            max_query_chars=BRAVE_SEARCH_MAX_QUERY_CHARS,
            response_schema=json.dumps(SearchIntent.model_json_schema()),
        )
    else:
        raise ValueError("training_unknown_model_role")
    # The coach writes, and a search is planned, in the person's own language.
    note = omitted_note(omitted, debrief=purpose == "feedback")
    context = private_context(content, language, skipped=omitted)
    # Previous coaching is not actor dialogue and never becomes evidence of what was said.
    return [SystemMessage(prompt), HumanMessage(before_context(note, context))]


def _actor_messages(
    content: AttemptContent, language: str, omitted: int
) -> list[SystemMessage | HumanMessage]:
    """The counterpart's call, repeated every turn: its scene closes the system prompt.

    Above the prompt's marker, the instructions and the scene are the same from one turn to
    the next, the prefix the providers cache; the conversation alone follows. The counterpart
    alone speaks the exercise's language.
    """
    spoken = exchange_language(content, language)
    prompt = load_prompt("theatre_actor_prompt", version=content.policy_version).format(
        scenario=_scenario(content),
        reply_max_chars=TRAINING_ACTOR_REPLY_MAX_CHARS,
        response_schema=json.dumps(ActorReply.model_json_schema()),
        scene=fiction(_private(content, spoken)),
    )
    said = {"evidence": [piece.model_dump(mode="json") for piece in content.evidence[omitted:]]}
    return [
        SystemMessage(prompt),
        HumanMessage(before_context(omitted_note(omitted), fiction(said))),
    ]


def exchange_language(content: AttemptContent, language: str) -> str:
    """The language the simulated counterpart speaks: the exercise's own, else the person's.

    Args:
        content: The rehearsal, whose preparation may name a language for the exchanges.
        language: The person's own language, as the caller knows it.

    Returns:
        The language the actor is asked to speak or write in.
    """
    return content.preparation.exchange_language or language


def _scenario(content: AttemptContent) -> str:
    """Read the same frozen curated role for both modalities."""
    scenarios = dict(
        parse_prompt_sections(load_prompt("theatre_scenarios", version=content.policy_version), 2)
    )
    return scenarios[content.preparation.scenario]


def private_context(content: AttemptContent, language: str, *, skipped: int = 0) -> str:
    """Explicit preparation and acknowledged words only; personal notes and coaching stay private.

    Args:
        content: The rehearsal.
        language: The language the payload names: the counterpart's for the voice, the
            person's own for the coach and a search.
        skipped: How many of the earliest acknowledged turns are left out (``history_window``).

    Returns:
        The private context, wrapped as external fiction.
    """
    return fiction(_private(content, language, content.evidence[skipped:]))


def _private(
    content: AttemptContent, language: str, evidence: list[Evidence] | None = None
) -> dict[str, object]:
    """The rehearsal as private data; without ``evidence``, its scene alone."""
    payload: dict[str, object] = {
        "language": resolve_language(language),
        "preparation": content.preparation.model_dump(mode="json"),
        "source": content.source.model_dump(mode="json") if content.source is not None else None,
    }
    if evidence is not None:
        payload["evidence"] = [piece.model_dump(mode="json") for piece in evidence]
    research = [
        latest_research(content, "research_before"),
        latest_research(content, "research_during"),
    ]
    if any(research):
        payload["research"] = [
            record.model_dump(mode="json") for record in research if record is not None
        ]
    if content.research_input is not None:
        payload["research_input"] = content.research_input.model_dump(mode="json")
    return payload


def live_prompt(content: AttemptContent, language: str) -> str:
    """The spoken actor has no JSON output, tools, ordinary context or coaching role.

    The earliest turns leave first when the whole exceeds what a voice reads (``live_budget``).
    """
    template = load_prompt("theatre_live_prompt", version=content.policy_version)
    scenario = _scenario(content)
    spoken = exchange_language(content, language)

    def render(skipped: int) -> str:
        return template.format(
            scenario=scenario,
            history_note=omitted_note(skipped),
            context=private_context(content, spoken, skipped=skipped),
        )

    return fitted(render, len(content.evidence))


def assert_scenario_completeness() -> None:
    """A retired or missing curated template cannot silently fall back at startup."""
    scenarios = dict(
        parse_prompt_sections(
            load_prompt("theatre_scenarios", version=settings.theatre_prompt_version), 2
        )
    )
    if set(scenarios) != set(get_args(Preparation.model_fields["scenario"].annotation)):
        raise ValueError("training_scenario_registry_incomplete")


async def admit(
    db: AsyncSession, row: TrainingAttempt, content: AttemptContent, request: RunRequest
) -> bool:
    """A reply follows its own lookup; a review needs the person's quotable words.

    Returns:
        False: the Theatre stages nothing beyond the common research input.

    Raises:
        BaseAPIException: ``training_research_required`` or ``training_evidence_required``.
    """
    if request.purpose == "actor":
        require_reply_research(content, request.text)
    if request.purpose == "feedback" and not any(piece.can_quote for piece in content.evidence):
        refuse("training_evidence_required", 422)
    return False


def begin(content: AttemptContent, now: datetime) -> bool:
    """A rehearsal starts from its preparation alone; nothing is added."""
    return False


async def resolve_preparation(
    db: AsyncSession, owner: UUID, preparation: Preparation
) -> Preparation:
    """A rehearsal's preparation is the person's own words, kept as written."""
    return preparation


def keeps_preparation(old: Preparation, new: Preparation) -> bool:
    """A rehearsal prepares nothing paid before its start: an edit has nothing to discard."""
    return True


def read_answer(purpose: str, text: str, content: AttemptContent) -> TheatreAnswer:
    """Parse a Theatre call's JSON into the model its purpose expects.

    Raises:
        InvocationRefused: ``training_invalid_answer`` for an answer outside its contract.
        ValueError: A purpose the Theatre never sends.
    """
    model = _ANSWERS.get(purpose)
    if model is None:
        raise ValueError("training_unknown_model_role")
    try:
        answer = model.model_validate_json(text)
    except ValidationError as error:
        raise invalid_answer(error, call_kind=purpose, answer_model=model) from error
    if not isinstance(answer, GeneratedFeedback):
        return answer
    try:
        return Feedback.model_validate(answer.model_dump())
    except ValidationError as error:
        raise invalid_answer(error, call_kind=purpose, answer_model=Feedback) from error
