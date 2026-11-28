"""The Language Quarter's policy: profiles, prompts per activity, answers and session openings."""

import json
import re
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import pytest
import structlog
from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, ValidationError

from src.core.constants import (
    LANGUAGE_EXAMPLE_MAX_CHARS,
    LANGUAGE_HELP_QUESTION_MAX_CHARS,
    LANGUAGE_LINE_MAX_CHARS,
    TRAINING_CONTEXT_MAX_CHARS,
    TRAINING_DOCUMENT_MAX_CHARS,
    TRAINING_GOAL_MAX_CHARS,
)
from src.core.exceptions import BaseAPIException
from src.core.i18n_types import Language
from src.core.training import TrainingFeature
from src.domains.language_learning import catalog
from src.domains.training.errors import InvocationRefused
from src.domains.training.evidence import Evidence, LiveEvidenceOrigin
from src.domains.training.features import assert_training_policies, training_policy
from src.domains.training.grants import issue_grant, verify_grant
from src.domains.training.language_outputs import (
    DrillSet,
    LanguageDebrief,
    LanguageHelp,
    PartnerReply,
    SituationCard,
)
from src.domains.training.language_quarter import admits_evidence, begin, read_answer
from src.domains.training.language_schemas import (
    DrillAnswer,
    HelpRecord,
    HelpRequest,
    ImmersionProfile,
)
from src.domains.training.partner_language import require_partner_language
from src.domains.training.schemas import AttemptContent, CreateAttempt
from tests.helpers.language_sessions import card, closed_items, drill, item, preparation, turn
from tests.helpers.training_calls import read_by

pytestmark = pytest.mark.unit

_POLICY = training_policy(TrainingFeature.LANGUAGE)


def _content(**overrides: Any) -> AttemptContent:
    """A session's content with private notes that must never reach a model."""
    return AttemptContent(preparation=preparation(**overrides), notes="SECRET_NOTE")


def _rendered(purpose: str, content: AttemptContent) -> tuple[str, dict[str, Any]]:
    """The system prompt and the private data one call read, wherever its layout put it."""
    system, human = _POLICY.messages_for(purpose, content, "de")
    assert isinstance(system, SystemMessage) and isinstance(human, HumanMessage)
    texts = str(system.content), str(human.content)
    assert not any("SECRET_NOTE" in text for text in texts)
    return texts[0], read_by(texts)


def test_the_language_policy_prepares_plays_helps_and_debriefs_on_its_own_slots() -> None:
    assert_training_policies()
    assert _POLICY.purposes == frozenset({"prepare", "actor", "help", "feedback"})
    assert _POLICY.slot_for("actor") == "language_partner"
    assert {_POLICY.slot_for(p) for p in ("prepare", "help", "feedback")} == {"language_coach"}
    assert _POLICY.prompt_version() == "v1"
    assert _POLICY.validate_feedback is None
    with pytest.raises(BaseAPIException):
        _POLICY.require_source("workboard_ticket")


@pytest.mark.parametrize(
    "fields",
    [
        {"activity": "situation", "situation": "order_coffee"},
        {
            "activity": "custom",
            "situation": None,
            "custom": {"setting": "Un entretien d'embauche", "objective": "Négocier le salaire"},
        },
        {"activity": "encounter", "situation": None, "npc": "resident.painter"},
        {
            "activity": "review",
            "review_targets": [{"entry_id": str(uuid4()), "term": "il binario", "gloss": "quai"}],
        },
        {"activity": "drill", "situation": None, "focus": "Le passé composé"},
    ],
)
def test_each_kind_of_session_names_exactly_what_it_needs(fields: dict[str, Any]) -> None:
    preparation(**fields)


@pytest.mark.parametrize(
    "fields",
    [
        {"activity": "situation", "situation": "no_such_situation"},
        {"activity": "situation", "situation": None},
        {"activity": "custom"},
        {"activity": "encounter", "situation": None, "npc": "resident.nobody"},
        {"activity": "encounter", "situation": None},
        {"activity": "review"},
        {"activity": "drill"},
        {"activity": "situation", "npc": "keeper.cafe"},
        {"variant": "es-MX"},
    ],
)
def test_an_incoherent_profile_is_refused(fields: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        preparation(**fields)


def test_an_exercise_set_is_answered_in_writing_only() -> None:
    exercise = preparation(activity="drill", situation=None, focus="Les articles")
    fields = {"command_id": uuid4(), "resource_id": uuid4(), "grant": "g", "preparation": exercise}
    CreateAttempt.model_validate({**fields, "modality": "written"})
    CreateAttempt.model_validate({**fields, "preparation": preparation(), "modality": "live"})
    with pytest.raises(ValidationError, match="language_drill_written_only"):
        CreateAttempt.model_validate({**fields, "modality": "live"})


def test_a_first_release_profile_and_hint_read_as_their_closest_v2_form() -> None:
    legacy = ImmersionProfile.model_validate(
        {"venue": "station", "target": "zh-CN", "explanation": "fr", "level": "guided"}
    )
    assert (legacy.language, legacy.variant, legacy.level) == ("zh-CN", "zh-CN", "A2")
    assert (legacy.activity, legacy.situation) == ("situation", "change_ticket")
    execution = uuid4()
    hint = HelpRecord.model_validate({"execution_id": str(execution), "hint": "Dis « vorrei »."})
    assert (hint.kind, hint.answer, hint.execution_id) == ("hint", "Dis « vorrei ».", execution)


def test_a_help_question_belongs_to_ask_alone() -> None:
    HelpRequest(kind="ask", question="Comment dire « composter » ?")
    for invalid in ({"kind": "ask"}, {"kind": "hint", "question": "Pourquoi ?"}):
        with pytest.raises(ValidationError):
            HelpRequest.model_validate(invalid)


def test_a_situation_card_is_prepared_from_its_seed_at_the_level_in_both_languages() -> None:
    content = _content(goals="Je pars vivre à Bologne en janvier.")
    system, payload = _rendered("prepare", content)
    assert "Italian as spoken in Italy" in system and "French" in system
    assert catalog.level_guidance("B1") in system
    assert json.dumps(SituationCard.model_json_schema()) in system
    assert payload["activity"] == "situation"
    assert payload["situation_seed"] == catalog.situation_seed("change_ticket")
    assert payload["learner_goals"] == "Je pars vivre à Bologne en janvier."
    assert "card" not in payload and "dialogue" not in payload


def test_the_bounds_a_prompt_states_are_the_bounds_its_answer_is_held_to() -> None:
    card_system, _ = _rendered("prepare", _content())
    card_schema = SituationCard.model_json_schema()["properties"]
    vocabulary = card_schema["vocabulary"]
    assert f"{vocabulary['minItems']} to {vocabulary['maxItems']} items" in card_system
    objectives = card_schema["objectives"]
    assert f"{objectives['minItems']} to {objectives['maxItems']} observable" in card_system
    # The two prose fields: a bound only the JSON schema carried was overrun (24 Nov 2026).
    setting, brief = card_schema["setting"], card_schema["partner_brief"]
    assert f"Setting: at most {setting['maxLength']} characters" in card_system
    assert f"for the partner only, at most {brief['maxLength']} characters" in card_system
    drill_system, _ = _rendered("prepare", _content(activity="drill", situation=None, focus="x"))
    items = DrillSet.model_json_schema()["properties"]["items"]
    assert f"Give {items['minItems']} to {items['maxItems']} items" in drill_system
    content = _content()
    content.card = card()
    coach_system, _ = _rendered("feedback", content)
    debrief = LanguageDebrief.model_json_schema()["properties"]
    assert f"up to {debrief['corrections']['maxItems']} errors" in coach_system
    assert f"one to {debrief['next_steps']['maxItems']} concrete" in coach_system
    assert not re.search(r"\{\w+\}", card_system + drill_system + coach_system)


def _schema_of(model: type[BaseModel], *path: str) -> dict[str, Any]:
    """One property of a model's published schema, references followed."""
    schema = model.model_json_schema()
    node: dict[str, Any] = schema
    for name in path:
        node = node["properties"][name]
        if "$ref" in node:
            node = schema["$defs"][node["$ref"].rsplit("/", 1)[-1]]
        elif "anyOf" in node:
            ref = next(part["$ref"] for part in node["anyOf"] if "$ref" in part)
            node = schema["$defs"][ref.rsplit("/", 1)[-1]]
    return node


def test_every_long_field_a_prompt_asks_for_states_the_bound_its_answer_is_held_to() -> None:
    # 24 Nov 2026: bounds the JSON schema alone carried were overrun by prose (the card's brief);
    # each prompt now says the bound of every long field it asks a model to write.
    content = _content()
    content.card = card()
    coach, _ = _rendered("feedback", content)
    debrief = LanguageDebrief.model_json_schema()["properties"]
    assert f"at most {debrief['summary']['maxLength']} characters" in coach
    grammar = _schema_of(LanguageDebrief, "grammar_focus")["properties"]
    assert f"at most {grammar['explanation']['maxLength']} characters" in coach
    assert f"one to {grammar['examples']['maxItems']} examples" in coach
    assert f"at most {debrief['culture_note']['maxLength']} characters" in coach
    correction = LanguageDebrief.model_json_schema()["$defs"]["DebriefCorrection"]["properties"]
    assert correction["quote"]["maxLength"] == LANGUAGE_LINE_MAX_CHARS
    assert f"at most {LANGUAGE_LINE_MAX_CHARS} characters" in coach
    drill_system, _ = _rendered("prepare", _content(activity="drill", situation=None, focus="x"))
    drill_schema = DrillSet.model_json_schema()
    item = drill_schema["$defs"]["DrillItem"]["properties"]
    assert f"at most {drill_schema['properties']['title']['maxLength']} characters" in drill_system
    assert f"at most {drill_schema['properties']['focus']['maxLength']} characters" in drill_system
    assert f"at most {item['prompt']['maxLength']} characters" in drill_system
    assert f"at most {item['text']['maxLength']}" in drill_system
    assert f"up to {item['answers']['maxItems']} answers" in drill_system
    content.help_request = HelpRequest(kind="ask", question="Come si dice ?")
    help_system, _ = _rendered("help", content)
    help_schema = LanguageHelp.model_json_schema()["properties"]
    assert f"at most {help_schema['answer']['maxLength']} characters" in help_system
    assert f"each at most {LANGUAGE_EXAMPLE_MAX_CHARS} characters" in help_system
    inline = _content(corrections="inline")
    inline.card = card()
    partner, _ = _rendered("actor", inline)
    reply = PartnerReply.model_json_schema()["properties"]["text"]["maxLength"]
    assert f"in at most {reply} characters" in partner
    assert f"each at most {LANGUAGE_LINE_MAX_CHARS} characters" in partner
    assert not re.search(r"\{\w+\}", coach + drill_system + help_system + partner)


def test_a_pasted_text_fits_every_field_that_sets_a_session_s_context() -> None:
    # Owner rule, 24 Nov 2026: a vocabulary list or a written text pasted to set the scene.
    custom = {
        "setting": "s" * TRAINING_CONTEXT_MAX_CHARS,
        "objective": "o" * TRAINING_GOAL_MAX_CHARS,
    }
    assert _content(activity="custom", situation=None, custom=custom)
    focus = "f" * TRAINING_CONTEXT_MAX_CHARS
    assert _content(
        activity="drill", situation=None, focus=focus, goals="g" * TRAINING_GOAL_MAX_CHARS
    )
    assert TRAINING_CONTEXT_MAX_CHARS >= TRAINING_DOCUMENT_MAX_CHARS
    assert HelpRequest(kind="ask", question="q" * LANGUAGE_HELP_QUESTION_MAX_CHARS)


def test_a_card_holds_the_brief_a_situation_of_ones_own_needs() -> None:
    # Measured in production on 24 Nov 2026 for one custom situation: briefs of 1 724, 1 739
    # and 1 904 characters, each refusing a whole paid card, then 2 161 once a bound was stated.
    for measured in (1904, 2161):
        assert card(partner_brief="b" * measured).partner_brief == "b" * measured


def test_a_refused_answer_names_the_fields_it_broke_never_their_words() -> None:
    limit = SituationCard.model_json_schema()["properties"]["partner_brief"]["maxLength"]
    overlong = card().model_dump() | {"partner_brief": "WORDS " * (limit // 5)}
    with structlog.testing.capture_logs() as logs:
        with pytest.raises(InvocationRefused, match="training_invalid_answer"):
            read_answer("prepare", json.dumps(overlong), _content())
    (entry,) = [log for log in logs if log["event"] == "training_answer_invalid"]
    assert entry["call_kind"] == "prepare" and entry["answer_model"] == "SituationCard"
    assert entry["fields"] == ["partner_brief"] and entry["error_types"] == ["string_too_long"]
    assert entry["error_count"] == 1 and "WORDS" not in json.dumps(logs, default=str)


def test_an_answer_that_is_not_json_is_refused_and_said_as_such() -> None:
    with structlog.testing.capture_logs() as logs:
        with pytest.raises(InvocationRefused, match="training_invalid_answer"):
            read_answer("prepare", "Here is the card: {", _content())
    (entry,) = [log for log in logs if log["event"] == "training_answer_invalid"]
    assert entry["error_types"] == ["json_invalid"] and entry["fields"] == [""]
    assert "Here is" not in json.dumps(logs, default=str)


def test_a_custom_situation_reaches_the_card_in_the_persons_own_words() -> None:
    custom = {"setting": "Un entretien chez un éditeur", "objective": "Défendre mon manuscrit"}
    _, payload = _rendered("prepare", _content(activity="custom", situation=None, custom=custom))
    assert payload["custom_situation"] == custom and "situation_seed" not in payload


def test_an_encounter_speaks_as_its_character_in_the_practised_language() -> None:
    content = _content(
        language="de", variant="de-DE", activity="encounter", situation=None, npc="keeper.cafe"
    )
    system, payload = _rendered("actor", content)
    assert "Speak only German" in system
    assert payload["character"] == {
        "name": catalog.cast_line("keeper.cafe", "name", "de"),
        "persona": catalog.persona("keeper.cafe"),
        "doing_now": "behind the bar, steaming milk for a cappuccino",
    }


def test_the_partner_plays_from_the_card_and_its_brief_never_from_the_persons_notes() -> None:
    content = _content()
    content.card = card()
    content.evidence = [turn("Buonasera, vorrei cambiare il biglietto.")]
    system, payload = _rendered("actor", content)
    assert "Speak only Italian" in system and "Leave note empty" in system
    assert "PARTNER_BRIEF" in payload["card"]["partner_brief"]
    assert payload["dialogue"][0]["text"] == "Buonasera, vorrei cambiare il biglietto."


def test_inline_corrections_ask_the_partner_for_one_private_note() -> None:
    content = _content(corrections="inline")
    content.card = card()
    system, _ = _rendered("actor", content)
    assert "add one note" in system and "B1" in system and "French" in system


def test_a_review_brings_back_the_entries_frozen_at_preparation() -> None:
    entry = uuid4()
    targets = [{"entry_id": str(entry), "term": "il binario", "gloss": "le quai"}]
    _, payload = _rendered("prepare", _content(activity="review", review_targets=targets))
    assert payload["review_targets"] == targets


@pytest.mark.parametrize(
    "request_,rule",
    [
        (HelpRequest(kind="hint"), "Suggest what the learner could say next"),
        (HelpRequest(kind="translate"), "Translate the partner's last turn into French"),
        (HelpRequest(kind="ask", question="Comment dire « quai » ?"), "Answer the learner's"),
    ],
)
def test_each_kind_of_help_renders_its_own_rule(request_: HelpRequest, rule: str) -> None:
    content = _content()
    content.card = card()
    content.help_request = request_
    system, payload = _rendered("help", content)
    assert rule in system and "Never continue the role-play" in system
    assert payload.get("question", "") == request_.question
    # Help never gives away what the learner has to find out.
    assert payload["card"]["objectives"] == card().objectives
    assert "partner_brief" not in payload["card"]


def test_the_coach_debriefs_from_the_card_and_the_admitted_dialogue_only() -> None:
    content = _content()
    content.card = card()
    quiet = Evidence(
        id=uuid4(),
        sequence=2,
        speaker="person",
        provenance="transcribed",
        text="QUIET_CAPTION",
        created_at=datetime.now(UTC),
        live=LiveEvidenceOrigin(
            session_id=uuid4(),
            generation=1,
            segment_id=uuid4(),
            sequence=1,
            status="complete",
            finality="client_quiet",
            playback="unknown",
        ),
    )
    content.evidence = [turn("Vorrei cambiare il biglietto."), quiet]
    system, payload = _rendered("feedback", content)
    assert "never judge pronunciation" in system
    assert payload["card"]["objectives"] == card().objectives
    assert [piece["text"] for piece in payload["dialogue"]] == ["Vorrei cambiare il biglietto."]


def test_an_exercise_set_aims_at_the_focus_the_entries_and_the_recent_corrections() -> None:
    entry = uuid4()
    targets = [{"entry_id": str(entry), "term": "il binario", "gloss": "le quai"}]
    content = _content(
        activity="drill", situation=None, focus="Le passé composé", review_targets=targets
    )
    content.drill_basis = {"conjugation": 4, "article": 1}
    system, payload = _rendered("prepare", content)
    assert json.dumps(DrillSet.model_json_schema()) in system
    assert payload == {
        "focus": "Le passé composé",
        "notebook_entries": targets,
        "recent_correction_categories": {"conjugation": 4, "article": 1},
    }


def test_only_translations_awaiting_the_coach_are_sent_for_grading() -> None:
    content = _content(activity="drill", situation=None, focus="Traduire")
    content.drill = drill(
        *closed_items()[:4],
        item("translate", "Je voudrais un billet.", ["Vorrei un biglietto."]),
        item("translate", "Le train part.", ["Il treno parte."]),
    )
    content.drill_answers = [
        DrillAnswer(index=0, given="perso", grade="exact"),
        DrillAnswer(index=4, given="Voglio un biglietto.", grade="pending"),
        DrillAnswer(index=5, given="Il treno parte.", grade="pending", verdict="correct"),
    ]
    _, payload = _rendered("feedback", content)
    assert payload == {
        "translations": [
            {
                "index": 4,
                "source": "Je voudrais un billet.",
                "references": ["Vorrei un biglietto."],
                "learner_answer": "Voglio un biglietto.",
            }
        ]
    }


def test_the_live_voice_reads_its_scene_and_the_dialogue_without_any_json_contract() -> None:
    content = _content()
    content.card = card()
    content.evidence = [turn("Buonasera!")]
    spoken = _POLICY.live_prompt(content, "fr")
    assert "Speak only Italian" in spoken and "PARTNER_BRIEF" in spoken
    assert "Buonasera!" in spoken and "SECRET_NOTE" not in spoken and "schema" not in spoken
    # Where a vendor binds no language to a voice, the mandate alone guides the accent.
    assert "as a native speaker of that variant does" in spoken


def test_a_prepared_answer_is_a_card_or_an_exercise_set_by_activity() -> None:
    situation = _content()
    assert isinstance(read_answer("prepare", card().model_dump_json(), situation), SituationCard)
    exercise = _content(activity="drill", situation=None, focus="Les articles")
    sets = drill(*closed_items())
    assert read_answer("prepare", sets.model_dump_json(), exercise) == sets
    for text in ("not json", card().model_dump_json()):
        with pytest.raises(InvocationRefused, match="training_invalid_answer"):
            read_answer("prepare", text, exercise)


def test_a_carded_session_or_an_exercise_set_cannot_start_unprepared() -> None:
    now = datetime.now(UTC)
    for content in (_content(), _content(activity="drill", situation=None, focus="Articles")):
        with pytest.raises(BaseAPIException) as refused:
            begin(content, now)
        assert refused.value.detail == {"error_code": "language_card_required"}
    prepared = _content()
    prepared.card = card()
    assert begin(prepared, now) is False and prepared.evidence == []


def test_an_encounter_opens_once_on_its_characters_authored_greeting() -> None:
    now = datetime.now(UTC)
    content = _content(activity="encounter", situation=None, npc="resident.painter")
    assert begin(content, now) is True
    (greeting,) = content.evidence
    assert greeting.speaker == "actor" and greeting.provenance == "authored"
    assert greeting.text == catalog.cast_line("resident.painter", "greeting", "it")
    assert not greeting.can_quote
    assert begin(content, now) is False and len(content.evidence) == 1


def test_a_language_grant_cannot_cross_into_the_theatre() -> None:
    account, now = uuid4(), datetime.now(UTC)
    grant = issue_grant(account, now, TrainingFeature.LANGUAGE)
    verify_grant(grant.grant, account, grant.resource_id, now, TrainingFeature.LANGUAGE)
    with pytest.raises(BaseAPIException):
        verify_grant(grant.grant, account, grant.resource_id, now)


def test_a_quiet_caption_is_visible_but_never_language_evidence() -> None:
    live = LiveEvidenceOrigin(
        session_id=uuid4(),
        generation=1,
        segment_id=uuid4(),
        sequence=1,
        status="complete",
        finality="client_quiet",
        playback="unknown",
    )
    piece = Evidence(
        id=uuid4(),
        sequence=1,
        speaker="person",
        provenance="transcribed",
        text="After five",
        created_at=datetime.now(UTC),
        live=live,
    )
    assert piece not in _POLICY.dialogue([piece])
    final = live.model_copy(update={"finality": "provider_turn_complete"})
    assert admits_evidence(piece.model_copy(update={"live": final}))
    unplayed = final.model_copy(update={"playback": "not_played"})
    assert not admits_evidence(piece.model_copy(update={"speaker": "actor", "live": unplayed}))


@pytest.mark.parametrize(
    "target,reply",
    [
        ("en", "The 17:40 train is available for ten euros extra."),
        ("de", "Der nächste Zug fährt um siebzehn Uhr vierzig."),
        ("es", "¿Quiere cambiar su billete por el del próximo tren?"),
        ("it", "Il treno delle diciassette e quaranta costa dieci euro in più."),
        ("zh-CN", "您想改签哪趟车？"),
    ],
)
def test_the_offline_partner_guard_accepts_the_practised_language_only(
    target: Language, reply: str
) -> None:
    require_partner_language(reply, target)
    for ambiguous in ("OK", "17:40", "Paris Gare du Nord", "Americano"):
        require_partner_language(ambiguous, target)
    with pytest.raises(InvocationRefused, match="language_partner_wrong_language"):
        require_partner_language("Bien sûr. Quel lait souhaitez-vous dans votre café ?", target)
