"""The Language Quarter's training policy: what each paid call reads, and what it may answer.

Four calls serve a language session (ADR-396): ``prepare`` writes the situation card or the
exercise set, ``actor`` plays the partner, ``help`` answers the learner during the session,
``feedback`` writes the debrief or grades the translations of an exercise set. Every call
reads the session's frozen profile and its admitted words as private fictional data; the
prompts read the level's guidance, the variant's name and the catalogue's seeds and
personas from ``prompts/v1``. No call reads the learner's notebook beyond what the session
froze, nor any ordinary conversation.
"""

import json
from dataclasses import dataclass
from datetime import datetime
from functools import cache
from typing import Any, Final, Literal
from uuid import UUID, uuid4

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import (
    LANGUAGE_CARD_BRIEF_MAX_CHARS,
    LANGUAGE_CARD_CULTURE_MAX,
    LANGUAGE_CARD_OBJECTIVES_MAX,
    LANGUAGE_CARD_OBJECTIVES_MIN,
    LANGUAGE_CARD_SETTING_MAX_CHARS,
    LANGUAGE_CARD_STARTER_MAX_CHARS,
    LANGUAGE_CARD_VOCABULARY_MAX,
    LANGUAGE_CARD_VOCABULARY_MIN,
    LANGUAGE_COACH_SLOT,
    LANGUAGE_DEBRIEF_CORRECTIONS_MAX,
    LANGUAGE_DEBRIEF_NEXT_STEPS_MAX,
    LANGUAGE_DEBRIEF_STRENGTHS_MAX,
    LANGUAGE_DEBRIEF_UPGRADES_MAX,
    LANGUAGE_DEBRIEF_VOCABULARY_MAX,
    LANGUAGE_DRILL_ANSWERS_MAX,
    LANGUAGE_DRILL_CHOICES_MAX,
    LANGUAGE_DRILL_CHOICES_MIN,
    LANGUAGE_DRILL_FOCUS_MAX_CHARS,
    LANGUAGE_DRILL_ITEMS_MAX,
    LANGUAGE_DRILL_ITEMS_MIN,
    LANGUAGE_DRILL_PROMPT_MAX_CHARS,
    LANGUAGE_DRILL_TITLE_MAX_CHARS,
    LANGUAGE_DRILL_TRANSLATIONS_MAX,
    LANGUAGE_EXAMPLE_MAX_CHARS,
    LANGUAGE_GRAMMAR_EXAMPLES_MAX,
    LANGUAGE_GRAMMAR_EXPLANATION_MAX_CHARS,
    LANGUAGE_HELP_ANSWER_MAX_CHARS,
    LANGUAGE_HELP_EXAMPLES_MAX,
    LANGUAGE_LINE_MAX_CHARS,
    LANGUAGE_NOTE_MAX_CHARS,
    LANGUAGE_PARTNER_SLOT,
    TRAINING_ACTOR_REPLY_MAX_CHARS,
    TRAINING_FEEDBACK_MAX_CHARS,
)
from src.core.i18n import get_language_name
from src.core.prompt_store import parse_prompt_sections
from src.domains.agents.prompts.prompt_loader import load_prompt
from src.domains.language_learning import catalog
from src.domains.language_learning.metrics import recent_corrections
from src.domains.language_learning.notebook import review_words
from src.domains.training.errors import invalid_answer, refuse
from src.domains.training.evidence import Evidence
from src.domains.training.history_window import before_context, fiction, omitted_note
from src.domains.training.language_checks import acoustic_claim
from src.domains.training.language_outputs import (
    PARTNER_ONLY,
    DrillGrading,
    DrillSet,
    LanguageDebrief,
    LanguageHelp,
    PartnerReply,
    SituationCard,
)
from src.domains.training.language_schemas import HelpRequest, ImmersionProfile, ReviewTarget
from src.domains.training.live_budget import fitted
from src.domains.training.models import TrainingAttempt
from src.domains.training.run_schemas import RunRequest
from src.domains.training.schemas import AttemptContent, Preparation
from src.domains.training.types import TrainingSlot

#: The one text of every language prompt; prompts are not versioned (owner rule, 11 Nov).
POLICY_VERSION: Final = "v1"
_RULE_KEYS: Final = frozenset(
    {"correction.after", "correction.inline", "help.hint", "help.translate", "help.ask"}
)
#: Activities whose session starts from a card the coach prepared.
CARDED: Final = frozenset({"situation", "custom", "review"})

LanguageAnswer = (
    PartnerReply | SituationCard | DrillSet | LanguageHelp | LanguageDebrief | DrillGrading
)
#: Every answer a language call can publish, for the runner's dispatch.
LANGUAGE_ANSWERS: Final = (
    PartnerReply,
    SituationCard,
    DrillSet,
    LanguageHelp,
    LanguageDebrief,
    DrillGrading,
)


def slot_for(purpose: str) -> TrainingSlot:
    """Resolve each paid act to its configured native slot."""
    if purpose == "actor":
        return LANGUAGE_PARTNER_SLOT
    if purpose in {"prepare", "help", "feedback"}:
        return LANGUAGE_COACH_SLOT
    raise ValueError("training_unknown_model_role")


def admits_evidence(piece: Evidence) -> bool:
    """A transcript needs provider finality and, for partner audio, observed playback."""
    live = piece.live
    return live is None or (
        live.status == "complete"
        and live.finality == "provider_turn_complete"
        and (piece.speaker == "person" or live.playback == "played")
    )


def eligible_dialogue(evidence: list[Evidence]) -> list[Evidence]:
    """A confirmed correction replaces its caption only in the derived evidence view."""
    corrections = {piece.confirmed_from: piece for piece in evidence if piece.confirmed_from}
    present = {piece.id for piece in evidence}
    result = []
    for piece in evidence:
        if piece.confirmed_from in present:
            continue
        observed = corrections.get(piece.id, piece)
        if admits_evidence(observed):
            result.append(observed)
    return result


def last_learner_turn(evidence: list[Evidence]) -> Evidence | None:
    """The learner's latest admitted turn, if any."""
    turns = [piece for piece in eligible_dialogue(evidence) if piece.speaker == "person"]
    return turns[-1] if turns else None


@cache
def _rules() -> dict[str, str]:
    return dict(parse_prompt_sections(load_prompt("language_session_rules"), 2))


def assert_pack() -> None:
    """Refuse to boot without the catalogue, the session rules and the sound patterns."""
    catalog.assert_catalog()
    if set(_rules()) != _RULE_KEYS or not all(text.strip() for text in _rules().values()):
        raise ValueError("language_session_rules_incomplete")
    acoustic_claim("")


def profile_of(content: AttemptContent) -> ImmersionProfile:
    """The session's frozen profile; a language session always has one."""
    profile = content.preparation.immersion
    if profile is None:
        raise ValueError("language_profile_required")
    return profile


async def resolve_preparation(
    db: AsyncSession, owner: UUID, preparation: Preparation
) -> Preparation:
    """Freeze the entries a session brings back with the notebook's own words.

    Raises:
        BaseAPIException: ``language_review_target_unavailable`` when an entry is named
            twice, belongs to another account or language, or was taken out of the reviews.
    """
    profile = preparation.immersion
    if profile is None or not profile.review_targets:
        return preparation
    identities = [target.entry_id for target in profile.review_targets]
    words = await review_words(db, owner, profile.language, identities)
    if len(set(identities)) != len(identities) or set(words) != set(identities):
        refuse("language_review_target_unavailable", 422)
    targets = [
        ReviewTarget(entry_id=identity, term=words[identity].term, gloss=words[identity].gloss)
        for identity in identities
    ]
    return preparation.model_copy(
        update={"immersion": profile.model_copy(update={"review_targets": targets})}
    )


def keeps_preparation(old: Preparation, new: Preparation) -> bool:
    """A paid card or exercise set stays while what the coach wrote it from stays.

    The coach reads the whole profile but how corrections are given, a rule of the conversation
    itself: an edit of that, of who opens or of the modality keeps what was paid for; any other
    change asks for a new card.

    Args:
        old: The preparation the card or the set was written from.
        new: The edited preparation.

    Returns:
        Whether the card or the set still fits.
    """
    before, after = old.immersion, new.immersion
    if before is None or after is None:
        return before == after
    return before.model_copy(update={"corrections": after.corrections}) == after


def begin(content: AttemptContent, now: datetime) -> bool:
    """Check what a session starts from; an encounter opens on its character's greeting.

    Returns:
        True when the session gained the greeting, which the caller must persist.

    Raises:
        BaseAPIException: ``language_card_required`` when a carded session or an exercise
            set starts before its preparation.
    """
    profile = profile_of(content)
    unprepared = (profile.activity in CARDED and content.card is None) or (
        profile.activity == "drill" and content.drill is None
    )
    if unprepared:
        refuse("language_card_required")
    if profile.npc is None or content.evidence:
        return False
    content.evidence = [
        Evidence(
            id=uuid4(),
            sequence=1,
            speaker="actor",
            provenance="authored",
            text=catalog.cast_line(profile.npc, "greeting", profile.language),
            created_at=now,
        )
    ]
    return True


@dataclass(frozen=True)
class _Names:
    """What every language prompt names: the languages by their NAME, the variant, the level."""

    target_name: str
    variant_name: str
    explanation_name: str
    level: str
    level_guidance: str


def _names(profile: ImmersionProfile) -> _Names:
    return _Names(
        target_name=get_language_name(profile.language),
        variant_name=catalog.variant_name(profile.variant),
        explanation_name=get_language_name(profile.explanation),
        level=profile.level,
        level_guidance=catalog.level_guidance(profile.level),
    )


def _character(profile: ImmersionProfile) -> dict[str, str] | None:
    """The quarter's character an encounter speaks with, in the practised language."""
    if profile.npc is None:
        return None
    return {
        "name": catalog.cast_line(profile.npc, "name", profile.language),
        "persona": catalog.persona(profile.npc),
        "doing_now": catalog.doing(profile.npc),
    }


#: How much of the card a call sees: none (it writes the card), the learner's view (help
#: must never give away what the learner has to find out) or the partner's, brief included.
CardSight = Literal["none", "learner", "partner"]


def _scene(content: AttemptContent, *, card: CardSight) -> dict[str, Any]:
    """The session as private data: what the role-play is about and who plays it."""
    profile = profile_of(content)
    scene: dict[str, Any] = {"activity": profile.activity}
    if profile.situation:
        scene["situation_seed"] = catalog.situation_seed(profile.situation)
    if profile.custom:
        scene["custom_situation"] = profile.custom.model_dump()
    character = _character(profile)
    if character:
        scene["character"] = character
    if card != "none" and content.card:
        hidden = set(PARTNER_ONLY) if card == "learner" else None
        scene["card"] = content.card.model_dump(exclude=hidden)
    if profile.review_targets:
        scene["review_targets"] = [
            target.model_dump(mode="json") for target in profile.review_targets
        ]
    return scene


def _dialogue(content: AttemptContent, omitted: int = 0) -> list[dict[str, str]]:
    """The admitted words a call reads, its ``omitted`` earliest turns left out."""
    return [
        {"id": str(piece.id), "speaker": piece.speaker, "text": piece.text}
        for piece in eligible_dialogue(content.evidence)[omitted:]
    ]


def _schema(model: type[BaseModel]) -> str:
    return json.dumps(model.model_json_schema())


def _actor(
    content: AttemptContent, profile: ImmersionProfile, omitted: int
) -> tuple[str, dict[str, Any]]:
    names = _names(profile)
    rule = _rules()[f"correction.{profile.corrections}"].format(
        level=names.level,
        target_language=names.target_name,
        explanation_language=names.explanation_name,
        line_max_chars=LANGUAGE_LINE_MAX_CHARS,
    )
    prompt = load_prompt("language_partner_prompt").format(
        target_language=names.target_name,
        variant_name=names.variant_name,
        level=names.level,
        level_guidance=names.level_guidance,
        correction_rule=rule,
        reply_max_chars=TRAINING_ACTOR_REPLY_MAX_CHARS,
        response_schema=_schema(PartnerReply),
        # Repeated every turn: the scene closes the instructions, above their marker.
        scene=fiction(_scene(content, card="partner")),
    )
    return prompt, {"dialogue": _dialogue(content, omitted)}


def _prepare(
    content: AttemptContent, profile: ImmersionProfile, omitted: int
) -> tuple[str, dict[str, Any]]:
    # A card or an exercise set reads no conversation: ``omitted`` never applies here.
    names = _names(profile)
    if profile.activity == "drill":
        prompt = load_prompt("language_drill_prompt").format(
            target_language=names.target_name,
            variant_name=names.variant_name,
            level=names.level,
            level_guidance=names.level_guidance,
            explanation_language=names.explanation_name,
            items_min=LANGUAGE_DRILL_ITEMS_MIN,
            items_max=LANGUAGE_DRILL_ITEMS_MAX,
            choices_min=LANGUAGE_DRILL_CHOICES_MIN,
            choices_max=LANGUAGE_DRILL_CHOICES_MAX,
            translations_max=LANGUAGE_DRILL_TRANSLATIONS_MAX,
            title_max_chars=LANGUAGE_DRILL_TITLE_MAX_CHARS,
            focus_max_chars=LANGUAGE_DRILL_FOCUS_MAX_CHARS,
            prompt_max_chars=LANGUAGE_DRILL_PROMPT_MAX_CHARS,
            line_max_chars=LANGUAGE_LINE_MAX_CHARS,
            answers_max=LANGUAGE_DRILL_ANSWERS_MAX,
            response_schema=_schema(DrillSet),
        )
        payload = {
            "focus": profile.focus,
            "notebook_entries": [t.model_dump(mode="json") for t in profile.review_targets],
            "recent_correction_categories": content.drill_basis,
        }
        return prompt, payload
    prompt = load_prompt("language_card_prompt").format(
        target_language=names.target_name,
        variant_name=names.variant_name,
        level=names.level,
        level_guidance=names.level_guidance,
        explanation_language=names.explanation_name,
        objectives_min=LANGUAGE_CARD_OBJECTIVES_MIN,
        objectives_max=LANGUAGE_CARD_OBJECTIVES_MAX,
        vocabulary_min=LANGUAGE_CARD_VOCABULARY_MIN,
        vocabulary_max=LANGUAGE_CARD_VOCABULARY_MAX,
        culture_max=LANGUAGE_CARD_CULTURE_MAX,
        setting_max_chars=LANGUAGE_CARD_SETTING_MAX_CHARS,
        brief_max_chars=LANGUAGE_CARD_BRIEF_MAX_CHARS,
        starter_max_chars=LANGUAGE_CARD_STARTER_MAX_CHARS,
        response_schema=_schema(SituationCard),
    )
    return prompt, {**_scene(content, card="none"), "learner_goals": profile.goals}


def _help(
    content: AttemptContent, profile: ImmersionProfile, omitted: int
) -> tuple[str, dict[str, Any]]:
    names = _names(profile)
    request = content.help_request
    if request is None:
        raise ValueError("language_help_request_required")
    rule = _rules()[f"help.{request.kind}"].format(
        target_language=names.target_name,
        explanation_language=names.explanation_name,
        examples_max=LANGUAGE_HELP_EXAMPLES_MAX,
    )
    prompt = load_prompt("language_help_prompt").format(
        target_language=names.target_name,
        variant_name=names.variant_name,
        level=names.level,
        explanation_language=names.explanation_name,
        help_rule=rule,
        answer_max_chars=LANGUAGE_HELP_ANSWER_MAX_CHARS,
        example_max_chars=LANGUAGE_EXAMPLE_MAX_CHARS,
        response_schema=_schema(LanguageHelp),
        # Repeated through a session: the scene closes the instructions, above their marker.
        scene=fiction(_scene(content, card="learner")),
    )
    payload: dict[str, Any] = {"dialogue": _dialogue(content, omitted)}
    if request.question:
        payload["question"] = request.question
    return prompt, payload


def _feedback(
    content: AttemptContent, profile: ImmersionProfile, omitted: int
) -> tuple[str, dict[str, Any]]:
    names = _names(profile)
    if profile.activity == "drill":
        prompt = load_prompt("language_drill_grading_prompt").format(
            target_language=names.target_name,
            variant_name=names.variant_name,
            level=names.level,
            explanation_language=names.explanation_name,
            line_max_chars=LANGUAGE_LINE_MAX_CHARS,
            response_schema=_schema(DrillGrading),
        )
        items = content.drill.items if content.drill else []
        payload = {
            "translations": [
                {
                    "index": answer.index,
                    "source": items[answer.index].text,
                    "references": items[answer.index].answers,
                    "learner_answer": answer.given,
                }
                for answer in content.drill_answers
                if answer.awaits_coach and answer.index < len(items)
            ]
        }
        return prompt, payload
    prompt = load_prompt("language_coach_prompt").format(
        target_language=names.target_name,
        variant_name=names.variant_name,
        level=names.level,
        level_guidance=names.level_guidance,
        explanation_language=names.explanation_name,
        strengths_max=LANGUAGE_DEBRIEF_STRENGTHS_MAX,
        corrections_max=LANGUAGE_DEBRIEF_CORRECTIONS_MAX,
        upgrades_max=LANGUAGE_DEBRIEF_UPGRADES_MAX,
        vocabulary_max=LANGUAGE_DEBRIEF_VOCABULARY_MAX,
        next_steps_max=LANGUAGE_DEBRIEF_NEXT_STEPS_MAX,
        summary_max_chars=TRAINING_FEEDBACK_MAX_CHARS,
        grammar_explanation_max_chars=LANGUAGE_GRAMMAR_EXPLANATION_MAX_CHARS,
        grammar_examples_max=LANGUAGE_GRAMMAR_EXAMPLES_MAX,
        note_max_chars=LANGUAGE_NOTE_MAX_CHARS,
        line_max_chars=LANGUAGE_LINE_MAX_CHARS,
        response_schema=_schema(LanguageDebrief),
    )
    return prompt, {**_scene(content, card="partner"), "dialogue": _dialogue(content, omitted)}


_BUILDERS = {"actor": _actor, "prepare": _prepare, "help": _help, "feedback": _feedback}


def messages_for(
    purpose: str, content: AttemptContent, language: str, *, omitted: int = 0
) -> list[SystemMessage | HumanMessage]:
    """The frozen profile decides every language; the interface language plays no part.

    A call that reads the conversation may leave its ``omitted`` earliest turns out
    (``history_window``), and the line saying so precedes the private context. A card, an
    exercise set or its grading reads no conversation and says nothing of one.
    """
    builder = _BUILDERS.get(purpose)
    if builder is None:
        raise ValueError("training_unknown_model_role")
    prompt, payload = builder(content, profile_of(content), omitted)
    note = omitted_note(omitted, debrief=purpose == "feedback") if "dialogue" in payload else ""
    human = before_context(note, fiction(payload))
    return [SystemMessage(content=prompt), HumanMessage(content=human)]


def live_prompt(content: AttemptContent, language: str) -> str:
    """A spoken turn sees the character, the scene and the admitted words; no JSON, no notes.

    The earliest turns leave first when the whole exceeds what a voice reads (``live_budget``).
    """
    names = _names(profile_of(content))
    template = load_prompt("language_live_prompt")
    scene = _scene(content, card="partner")
    dialogue = _dialogue(content)

    def render(skipped: int) -> str:
        return template.format(
            target_language=names.target_name,
            variant_name=names.variant_name,
            level=names.level,
            level_guidance=names.level_guidance,
            history_note=omitted_note(skipped),
            context=fiction({**scene, "dialogue": dialogue[skipped:]}),
        )

    return fitted(render, len(dialogue))


def read_answer(purpose: str, text: str, content: AttemptContent) -> LanguageAnswer:
    """Parse a language call's JSON into the model its purpose and activity expect.

    Raises:
        InvocationRefused: ``training_invalid_answer`` for an answer outside its contract,
            whose broken fields are logged, never its words.
    """
    drill = profile_of(content).activity == "drill"
    model: type[LanguageAnswer] = {
        "actor": PartnerReply,
        "prepare": DrillSet if drill else SituationCard,
        "help": LanguageHelp,
        "feedback": DrillGrading if drill else LanguageDebrief,
    }[purpose]
    try:
        return model.model_validate_json(text)
    except ValidationError as error:
        raise invalid_answer(error, call_kind=purpose, answer_model=model) from error


def _never_made(activity: str, purpose: str) -> bool:
    """A call this kind of session never makes (an encounter's card, an exercise's partner)."""
    return (purpose == "prepare" and activity == "encounter") or (
        purpose in {"actor", "help"} and activity == "drill"
    )


def _ready_for_feedback(content: AttemptContent, drill: bool) -> bool:
    """A debrief needs the learner's words; a grading needs a translation that waits."""
    if drill:
        return any(answer.awaits_coach for answer in content.drill_answers)
    return last_learner_turn(content.evidence) is not None


async def admit(
    db: AsyncSession, row: TrainingAttempt, content: AttemptContent, request: RunRequest
) -> bool:
    """Admit a language call before any capacity is reserved, and stage what it will read.

    Returns:
        True when the session's content now holds the call's private input (the help asked
        for, the correction categories an exercise set aims at), which the caller persists.

    Raises:
        BaseAPIException: ``training_transition_refused`` for a call this kind of session
            never makes; ``training_evidence_required`` when it lacks what it reads.
    """
    profile = profile_of(content)
    drill = profile.activity == "drill"
    if _never_made(profile.activity, request.purpose):
        refuse("training_transition_refused")
    if request.purpose == "help":
        content.help_request = _admitted_help(content, request)
        return True
    if request.purpose == "feedback" and not _ready_for_feedback(content, drill):
        refuse("training_evidence_required", 422)
    if request.purpose == "prepare" and drill:
        content.drill_basis = await recent_corrections(db, row.user_id, profile.language)
        return True
    return False


def _admitted_help(content: AttemptContent, request: RunRequest) -> HelpRequest:
    """A translation needs a partner line to translate; help never rides on dialogue."""
    if request.help is None:
        refuse("training_transition_refused")
    partner_spoke = any(piece.speaker == "actor" for piece in eligible_dialogue(content.evidence))
    if request.help.kind == "translate" and not partner_spoke:
        refuse("training_evidence_required", 422)
    return request.help
