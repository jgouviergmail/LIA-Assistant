"""Language sessions end to end on real SQL and native ledgers; only provider HTTP is simulated.

Each journey runs the genuine accounted calls (prepare, partner, help, coach) through the
runner, then reads what a person and the notebook would see: the card without its private
brief, the partner's private note, the coach's help, the debrief and what it kept, the
in-context reuses and the exercise grades as FSRS reviews, once each.
"""

import asyncio
import json
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
from langchain_openai import ChatOpenAI
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession
from starlette.requests import Request
from starlette.types import Message

from src.core.config import settings
from src.core.llm_config_helper import get_llm_config_for_agent
from src.core.training import TrainingFeature
from src.domains.language_learning import catalog
from src.domains.language_learning.models import (
    LanguageNotebookEntry,
    LanguageReviewLog,
    LanguageSessionMetrics,
)
from src.domains.language_learning.notebook import NotebookService
from src.domains.language_learning.notebook_schemas import EntryCreate, EntryKnown
from src.domains.training import invoke as model_door
from src.domains.training import runner
from src.domains.training.controls import TrainingControls
from src.domains.training.executions import Producer, TrainingExecutions
from src.domains.training.features import training_policy
from src.domains.training.history_window import omitted_note
from src.domains.training.language_drills import submit_drill
from src.domains.training.language_quarter import eligible_dialogue
from src.domains.training.run_reads import read_run
from src.domains.training.run_schemas import RunRequest, RunView
from src.domains.training.schemas import (
    AttemptView,
    ControlCommand,
    CreateAttempt,
    Preparation,
    RevisionCommand,
    SubmitDrill,
)
from src.domains.training.service import TrainingService
from src.infrastructure.cache.pricing_cache import CachedModelPrice, PricingCacheData
from tests.helpers.committed_users import commit_owner
from tests.helpers.language_sessions import card, closed_items, drill, item, preparation
from tests.helpers.refusals import refusal_code
from tests.helpers.training_calls import WRAPPER, read_by

pytestmark = pytest.mark.integration

#: The opening words of each language prompt, by the role that answers it.
_ROLES = {
    "You prepare a language-practice session": "card",
    "You play a character in a language-practice role-play": "partner",
    "You are a language coach helping a learner": "help",
    "You are a language coach writing the debrief": "debrief",
    "You write a targeted exercise set": "drill",
    "You grade the translations": "grading",
}


class Provider:
    """The provider's HTTP side: answers by role, in order, and remembers what each call read."""

    def __init__(self, answers: dict[str, list[Any]]) -> None:
        self.answers = answers
        self.calls: list[tuple[str, str, dict[str, Any]]] = []
        #: What preceded each private context: the line saying which turns a call left out.
        self.notes: dict[str, list[str]] = {}

    async def respond(self, request: httpx.Request) -> httpx.Response:
        messages = json.loads(request.content)["messages"]
        system, human = messages[0]["content"], messages[1]["content"]
        note, found, _ = human.partition(WRAPPER)
        assert found, "the private context is always wrapped as external content"
        # What the call read: a repeated call's scene above its marker, and the conversation.
        payload = read_by([system, human])
        role = next(role for opening, role in _ROLES.items() if system.startswith(opening))
        self.calls.append((role, system, payload))
        self.notes.setdefault(role, []).append(note.strip())
        answer = self.answers[role].pop(0)
        content = answer(payload) if callable(answer) else answer
        return httpx.Response(
            200,
            json={
                "id": "private-test",
                "object": "chat.completion",
                "created": 1,
                "model": "gpt-4.1-mini",
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": json.dumps(content)},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 10, "completion_tokens": 7, "total_tokens": 17},
            },
        )

    def read(self, role: str) -> list[dict[str, Any]]:
        """The private payloads one role received, in order."""
        return [payload for called, _, payload in self.calls if called == role]


@pytest.fixture(autouse=True)
def quarter(monkeypatch: pytest.MonkeyPatch) -> None:
    """The quarter on, sessions kept until deleted, an inert credential and a known tariff."""
    monkeypatch.setenv("OPENAI_API_KEY", "inert-language-wire-key")
    monkeypatch.setattr(settings, "language_quarter_enabled", True)
    monkeypatch.setattr(settings, "training_retention_seconds", 0)
    monkeypatch.setattr(
        model_door,
        "capture_pricing_snapshot",
        lambda: PricingCacheData({"gpt-4.1-mini": CachedModelPrice(0.4, 1.6, 0.1)}, 1, 1),
    )


async def _wire(monkeypatch: pytest.MonkeyPatch, provider: Provider) -> httpx.AsyncClient:
    http = httpx.AsyncClient(transport=httpx.MockTransport(provider.respond))
    model = ChatOpenAI(model="gpt-4.1-mini", api_key="inert", http_async_client=http, max_retries=0)
    monkeypatch.setattr(model_door, "get_llm", lambda *args, **kwargs: model)
    return http


async def _create(engine: AsyncEngine, owner: UUID, form: Preparation) -> UUID:
    async with AsyncSession(engine) as db:
        service = TrainingService(db, TrainingFeature.LANGUAGE)
        grant = await service.grant(owner)
        await service.create(
            owner,
            CreateAttempt(
                command_id=uuid4(),
                resource_id=grant.resource_id,
                grant=grant.grant,
                preparation=form,
            ),
        )
        await db.commit()
        return grant.resource_id


async def _view(engine: AsyncEngine, owner: UUID, attempt: UUID) -> AttemptView:
    async with AsyncSession(engine) as db:
        return await TrainingService(db).read(owner, attempt)


async def _control(engine: AsyncEngine, owner: UUID, attempt: UUID, action: str) -> None:
    revision = (await _view(engine, owner, attempt)).revision
    async with AsyncSession(engine) as db:
        await TrainingControls(db).apply(
            owner,
            attempt,
            ControlCommand.model_validate(
                {"command_id": uuid4(), "revision": revision, "action": action}
            ),
        )
        await db.commit()


async def _serve(producer: Producer, purpose: str, window: int = 128_000) -> None:
    snapshot = get_llm_config_for_agent(
        settings, training_policy(producer.feature).slot_for(purpose)
    ).model_copy(deep=True)
    # The wire is an OpenAI-compatible fake: the snapshot names its provider and model,
    # whatever the slot's default (production's configuration since v6.2.0).
    snapshot.provider, snapshot.model, snapshot.context_window = "openai", "gpt-4.1-mini", window
    messages: asyncio.Queue[Message] = asyncio.Queue()
    request = Request({"type": "http", "method": "POST", "path": "/training"}, messages.get)
    await runner.serve(producer, purpose, "en", snapshot, request)


async def _reserve(
    engine: AsyncEngine, owner: UUID, attempt: UUID, purpose: str, **fields: Any
) -> RunRequest:
    """Reserve one call at the session's current revision; return its command."""
    revision = (await _view(engine, owner, attempt)).revision
    command = RunRequest.model_validate(
        {"command_id": uuid4(), "revision": revision, "purpose": purpose, **fields}
    )
    async with AsyncSession(engine) as db:
        await TrainingExecutions(db).reserve(owner, attempt, command)
        await db.commit()
    return command


async def _run(
    engine: AsyncEngine,
    owner: UUID,
    attempt: UUID,
    purpose: str,
    *,
    window: int = 128_000,
    **fields: Any,
) -> RunView:
    """Reserve, serve and read back one accounted call, on a slot reading ``window`` tokens."""
    revision = (await _view(engine, owner, attempt)).revision
    command = RunRequest.model_validate(
        {"command_id": uuid4(), "revision": revision, "purpose": purpose, **fields}
    )
    async with AsyncSession(engine) as db:
        _, producer = await TrainingExecutions(db).reserve(owner, attempt, command)
        assert producer is not None
        await db.commit()
    await _serve(producer, purpose, window)
    async with AsyncSession(engine) as db:
        run = await read_run(db, owner, producer.id)
        replay, again = await TrainingExecutions(db).reserve(owner, attempt, command)
        assert replay.replayed and again is None
        return run


def _last_learner(payload: dict[str, Any]) -> dict[str, Any]:
    return [piece for piece in payload["dialogue"] if piece["speaker"] == "person"][-1]


def _debrief(payload: dict[str, Any]) -> dict[str, Any]:
    """A debrief quoting the learner's last turn; one objective without its proof."""
    said = _last_learner(payload)
    return {
        "summary": "La communication est passée ; travaille le conditionnel de politesse.",
        "objectives": [
            {"index": 0, "verdict": "met", "evidence_id": said["id"], "quote": "il biglietto"},
            {"index": 1, "verdict": "met", "evidence_id": said["id"], "quote": "never said"},
        ],
        "corrections": [
            {
                "evidence_id": said["id"],
                "quote": "Io voglio",
                "corrected": "Vorrei",
                "explanation": "Le conditionnel est plus poli au guichet.",
                "category": "grammar",
                "severity": "minor",
            },
            {
                "evidence_id": said["id"],
                "quote": "per stasera",
                "corrected": "per questa sera",
                "explanation": "Plus soutenu.",
                "category": "vocabulary",
                "severity": "minor",
            },
        ],
        "vocabulary": [
            {
                "term": "vorrei",
                "gloss": "je voudrais",
                "kind": "expression",
                "example": "Vorrei cambiare il biglietto.",
            },
            {"term": "il supplemento", "gloss": "le supplément", "kind": "word"},
        ],
        "next_steps": ["Rejoue la scène en demandant le prix."],
        "challenge": "too_hard",
    }


async def _metrics(engine: AsyncEngine, owner: UUID) -> list[LanguageSessionMetrics]:
    async with AsyncSession(engine) as db:
        return list(
            await db.scalars(
                select(LanguageSessionMetrics).where(LanguageSessionMetrics.user_id == owner)
            )
        )


async def test_a_situation_is_prepared_played_helped_and_debriefed_into_the_notebook(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    attempt = await _create(async_engine, owner, preparation(corrections="inline"))
    learner = "Io voglio cambiare il biglietto per stasera."
    provider = Provider(
        {
            "card": [json.loads(card().model_dump_json())],
            "partner": [
                {"text": "Bien sûr, nous pouvons changer votre billet pour le prochain train."},
                {
                    "text": "Certo! Per quale treno vuole cambiare il biglietto?",
                    "note": {
                        "quote": "Io voglio",
                        "correction": "Vorrei",
                        "explanation": "Le conditionnel est plus poli.",
                    },
                },
            ],
            "help": [{"answer": "Bien sûr ! Pour quel train ?", "examples": ["Per quale treno?"]}],
            "debrief": [_debrief, _debrief],
        }
    )
    async with await _wire(monkeypatch, provider):
        assert (await _run(async_engine, owner, attempt, "prepare")).outcome == "answered"
        prepared = await _view(async_engine, owner, attempt)
        assert prepared.card is not None and prepared.card.partner_name == "Marco"
        assert "PARTNER_BRIEF" not in prepared.model_dump_json()
        await _control(async_engine, owner, attempt, "start")
        refused = await _run(async_engine, owner, attempt, "actor", text=learner)
        assert (refused.outcome, refused.failure_code) == (
            "failed",
            "language_partner_wrong_language",
        )
        assert (await _run(async_engine, owner, attempt, "actor", text=learner)).outcome == (
            "answered"
        )
        help_run = await _run(async_engine, owner, attempt, "help", help={"kind": "translate"})
        assert help_run.outcome == "answered"
        await _control(async_engine, owner, attempt, "stop")
        for _ in range(2):
            assert (await _run(async_engine, owner, attempt, "feedback")).outcome == "answered"
    partner_call = provider.read("partner")[1]
    assert "PARTNER_BRIEF" in partner_call["card"]["partner_brief"]
    assert provider.read("card")[0]["situation_seed"] == catalog.situation_seed("change_ticket")
    view = await _view(async_engine, owner, attempt)
    said = [piece for piece in view.evidence if piece.speaker == "person"][-1]
    assert [piece.text for piece in view.evidence if piece.speaker == "actor"] == [
        "Certo! Per quale treno vuole cambiare il biglietto?"
    ]
    assert [(note.evidence_id, note.correction) for note in view.inline_notes] == [
        (said.id, "Vorrei")
    ]
    assert [(h.kind, h.answer) for h in view.help] == [
        ("translate", "Bien sûr ! Pour quel train ?")
    ]
    first, second = view.debriefs
    assert [o.verdict for o in first.debrief.objectives] == ["met", "no_evidence", "no_evidence"]
    assert len(first.added_entry_ids) == 2 and second.added_entry_ids == []
    assert set(second.existing_entry_ids) == set(first.added_entry_ids)
    assert view.usage.recorded_runs == 6 and view.usage.cost_eur > 0
    (summary,) = await _metrics(async_engine, owner)
    assert (summary.objectives_met, summary.objectives_total) == (1, 3)
    assert summary.corrections == {"grammar": 1, "vocabulary": 1}
    assert (summary.entries_added, summary.challenge, summary.level) == (2, "too_hard", "B1")
    async with AsyncSession(async_engine) as db:
        page = await NotebookService(db).page(owner, "it")
        assert {(e.term, e.origin, e.source_attempt_id) for e in page.items} == {
            ("vorrei", "debrief", attempt),
            ("il supplemento", "debrief", attempt),
        }
        await TrainingService(db).delete(
            owner, attempt, RevisionCommand(command_id=uuid4(), revision=view.revision)
        )
        await db.commit()
        kept = await NotebookService(db).page(owner, "it")
        assert kept.total == 2 and all(e.source_attempt_id is None for e in kept.items)
    (detached,) = await _metrics(async_engine, owner)
    assert detached.attempt_id is None and detached.objectives_met == 1


async def test_a_conversation_longer_than_its_window_reads_its_latest_turns_and_says_so(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    # Simulated 24 Nov 2026: 32 turns of up to 12 000 characters outgrow a small slot window,
    # which refused every later turn and the debrief. Now the partner answers from the latest
    # turns and is told how many it does not read; the debrief says which turns it read.
    owner = await commit_owner(async_engine, committed_user_ids)
    attempt = await _create(async_engine, owner, preparation())
    written = [
        f"Turno {index}. "
        + "Vorrei cambiare il biglietto per il treno di stasera, perché la riunione finisce tardi. "
        * 100
        for index in range(3)
    ]
    provider = Provider(
        {
            "card": [json.loads(card().model_dump_json())],
            "partner": [
                {"text": f"Certo, capisco. Il treno numero {index} parte alle venti."}
                for index in range(3)
            ],
            "debrief": [_debrief],
        }
    )
    # The rooms hold the scene and about one long turn; the outputs are the slots' own.
    partner_out = get_llm_config_for_agent(settings, "language_partner").max_tokens
    coach_out = get_llm_config_for_agent(settings, "language_coach").max_tokens
    async with await _wire(monkeypatch, provider):
        assert (await _run(async_engine, owner, attempt, "prepare")).outcome == "answered"
        await _control(async_engine, owner, attempt, "start")
        for text in written:
            run = await _run(
                async_engine, owner, attempt, "actor", window=partner_out + 9_000, text=text
            )
            assert run.outcome == "answered"
        await _control(async_engine, owner, attempt, "stop")
        debriefed = await _run(async_engine, owner, attempt, "feedback", window=coach_out + 13_000)
        assert debriefed.outcome == "answered"
    view = await _view(async_engine, owner, attempt)
    replies = [piece for piece in view.evidence if piece.speaker == "actor"]
    assert len(replies) == 3
    # The first reply read the whole conversation; a later one could not, and was told so.
    assert replies[0].omitted_turns == 0 and replies[-1].omitted_turns > 0
    assert provider.notes["partner"] == [omitted_note(reply.omitted_turns) for reply in replies]
    last_call = provider.read("partner")[-1]
    read = [piece["text"] for piece in last_call["dialogue"]]
    assert written[0] not in read and written[-1] in read
    # The debrief read the latest turns, kept exactly those, and was told to debrief only them.
    (debrief,) = view.debriefs
    assert debrief.omitted_turns > 0
    dialogue = eligible_dialogue(view.evidence)
    assert debrief.evidence_ids == [piece.id for piece in dialogue[debrief.omitted_turns :]]
    assert provider.notes["debrief"] == [omitted_note(debrief.omitted_turns, debrief=True)]
    assert [piece["id"] for piece in provider.read("debrief")[0]["dialogue"]] == [
        str(identity) for identity in debrief.evidence_ids
    ]


async def _entry(engine: AsyncEngine, owner: UUID, language: str, term: str, gloss: str) -> UUID:
    async with AsyncSession(engine) as db:
        made = await NotebookService(db).add(
            owner,
            EntryCreate.model_validate(
                {"language": language, "kind": "word", "term": term, "gloss": gloss}
            ),
        )
        await db.commit()
        return made.id


async def test_a_review_freezes_its_entries_from_the_notebook_and_reviews_each_use_once(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    stranger = await commit_owner(async_engine, committed_user_ids)
    binario = await _entry(async_engine, owner, "it", "il binario", "le quai")
    coincidenza = await _entry(async_engine, owner, "it", "la coincidenza", "la correspondance")
    known = await _entry(async_engine, owner, "it", "il treno", "le train")
    german = await _entry(async_engine, owner, "de", "der Zug", "le train")
    foreign = await _entry(async_engine, stranger, "it", "la valigia", "la valise")
    async with AsyncSession(async_engine) as db:
        await NotebookService(db).mark_known(owner, known, EntryKnown(revision=1, known=True))
        await db.commit()

    def review(*entries: UUID) -> Preparation:
        targets = [{"entry_id": str(e), "term": "x", "gloss": "y"} for e in entries]
        return preparation(activity="review", review_targets=targets)

    for refused in ((binario, binario), (binario, known), (german,), (foreign,)):
        assert (
            await refusal_code(_create(async_engine, owner, review(*refused)))
            == "language_review_target_unavailable"
        )
    attempt = await _create(async_engine, owner, review(binario, coincidenza))
    frozen = (await _view(async_engine, owner, attempt)).preparation.immersion
    assert frozen is not None
    assert [(t.term, t.gloss) for t in frozen.review_targets] == [
        ("il binario", "le quai"),
        ("la coincidenza", "la correspondance"),
    ]

    def reused(payload: dict[str, Any]) -> dict[str, Any]:
        said = _last_learner(payload)
        return {
            **_debrief(payload),
            "reuse": [
                {
                    "entry_id": str(binario),
                    "verdict": "correct",
                    "evidence_id": said["id"],
                    "quote": "binario",
                },
                {
                    "entry_id": str(coincidenza),
                    "verdict": "attempted",
                    "evidence_id": said["id"],
                    "quote": "la coincidenza",
                },
            ],
        }

    provider = Provider(
        {
            "card": [json.loads(card().model_dump_json())],
            "partner": [{"text": "Dal binario tre. La coincidenza parte alle sei."}],
            "debrief": [reused, reused],
        }
    )
    async with await _wire(monkeypatch, provider):
        await _run(async_engine, owner, attempt, "prepare")
        await _control(async_engine, owner, attempt, "start")
        await _run(
            async_engine, owner, attempt, "actor", text="Da quale binario parte la coincidenza?"
        )
        await _control(async_engine, owner, attempt, "stop")
        await _run(async_engine, owner, attempt, "feedback")
        await _run(async_engine, owner, attempt, "feedback")
    targets = provider.read("partner")[0]["review_targets"]
    assert [t["term"] for t in targets] == ["il binario", "la coincidenza"]
    async with AsyncSession(async_engine) as db:
        logged = (
            await db.execute(
                select(LanguageReviewLog.entry_id, LanguageReviewLog.rating, LanguageReviewLog.mode)
                .where(LanguageReviewLog.user_id == owner)
                .order_by(LanguageReviewLog.rating.desc())
            )
        ).all()
        assert [tuple(row) for row in logged] == [
            (binario, 3, "context"),
            (coincidenza, 2, "context"),
        ]
        reps = await db.scalar(
            select(func.sum(LanguageNotebookEntry.reps)).where(
                LanguageNotebookEntry.id.in_((binario, coincidenza))
            )
        )
        assert reps == 2


async def test_an_exercise_set_is_answered_free_and_its_translations_graded_by_the_coach(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    binario = await _entry(async_engine, owner, "it", "il binario", "le quai")
    coincidenza = await _entry(async_engine, owner, "it", "la coincidenza", "la correspondance")
    now = datetime.now(UTC)
    async with AsyncSession(async_engine) as db:
        db.add(
            LanguageSessionMetrics(
                attempt_id=None,
                user_id=owner,
                language="it",
                level="B1",
                activity="situation",
                situation=None,
                modality="written",
                objectives_met=0,
                objectives_total=0,
                corrections={"conjugation": 2},
                entries_added=0,
                challenge=None,
                created_at=now,
                updated_at=now,
            )
        )
        await db.commit()
    attempt = await _create(
        async_engine,
        owner,
        preparation(
            activity="drill",
            situation=None,
            focus="Le passé composé",
            review_targets=[
                {"entry_id": str(entry), "term": "x", "gloss": "y"}
                for entry in (binario, coincidenza)
            ],
        ),
    )
    exercises = drill(
        *closed_items(binario)[:5],
        item("translate", "Le quai trois.", ["Il binario tre."], entry_id=binario),
        item("cloze", "La ___ parte alle sei.", ["coincidenza"], entry_id=coincidenza),
    )
    provider = Provider(
        {
            "drill": [json.loads(exercises.model_dump_json())],
            "grading": [{"items": [{"index": 5, "verdict": "correct", "explanation": "Juste."}]}],
        }
    )
    async with await _wire(monkeypatch, provider):
        await _run(async_engine, owner, attempt, "prepare")
        await _control(async_engine, owner, attempt, "start")
        assert (
            await refusal_code(_reserve(async_engine, owner, attempt, "actor", text="Ciao"))
            == "training_transition_refused"
        )
        view = await _view(async_engine, owner, attempt)
        given = [
            "perso",
            "il binario",
            "il treno è partito",
            "cambiare",
            "parto",
            "Il binario tre",
            "Coincidenza",
        ]
        submission = SubmitDrill.model_validate(
            {
                "command_id": str(uuid4()),
                "revision": view.revision,
                "answers": [{"index": index, "text": text} for index, text in enumerate(given)],
            }
        )
        async with AsyncSession(async_engine) as db:
            await submit_drill(db, owner, attempt, submission)
            await db.commit()
            assert (await submit_drill(db, owner, attempt, submission)).replayed
        answered = await _view(async_engine, owner, attempt)
        again = submission.model_copy(update={"command_id": uuid4(), "revision": answered.revision})
        async with AsyncSession(async_engine) as db:
            assert (
                await refusal_code(submit_drill(db, owner, attempt, again))
                == "training_transition_refused"
            )
        assert answered.phase == "review"
        assert [a.grade for a in answered.drill_answers] == [
            "exact",
            "exact",
            "exact",
            "exact",
            "typo",
            "pending",
            "exact",
        ]
        async with AsyncSession(async_engine) as db:
            # The entry graded in full is reviewed at once; the one a translation holds waits.
            reviewed = await db.scalars(
                select(LanguageReviewLog.entry_id).where(LanguageReviewLog.user_id == owner)
            )
            assert list(reviewed) == [coincidenza]
        assert (await _run(async_engine, owner, attempt, "feedback")).outcome == "answered"
        assert (
            await refusal_code(_reserve(async_engine, owner, attempt, "feedback"))
            == "training_evidence_required"
        )
    asked = provider.read("drill")[0]
    assert asked["recent_correction_categories"] == {"conjugation": 2}
    assert [e["term"] for e in asked["notebook_entries"]] == ["il binario", "la coincidenza"]
    assert [t["index"] for t in provider.read("grading")[0]["translations"]] == [5]
    graded = await _view(async_engine, owner, attempt)
    assert graded.drill_answers[5].verdict == "correct"
    async with AsyncSession(async_engine) as db:
        logged = (
            await db.execute(
                select(
                    LanguageReviewLog.entry_id, LanguageReviewLog.rating, LanguageReviewLog.mode
                ).where(LanguageReviewLog.user_id == owner)
            )
        ).all()
        assert {tuple(row) for row in logged} == {(coincidenza, 3, "drill"), (binario, 3, "drill")}


async def test_an_encounter_opens_on_its_characters_greeting_and_is_debriefed_without_a_card(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    attempt = await _create(
        async_engine,
        owner,
        preparation(
            language="es", variant="es-ES", activity="encounter", situation=None, npc="keeper.cafe"
        ),
    )
    assert (
        await refusal_code(_reserve(async_engine, owner, attempt, "prepare"))
        == "training_transition_refused"
    )
    await _control(async_engine, owner, attempt, "start")
    (greeting,) = (await _view(async_engine, owner, attempt)).evidence
    assert greeting.provenance == "authored"
    assert greeting.text == catalog.cast_line("keeper.cafe", "greeting", "es")

    def debriefed(payload: dict[str, Any]) -> dict[str, Any]:
        return {**_debrief(payload), "objectives": [], "corrections": [], "vocabulary": []}

    provider = Provider(
        {
            "partner": [{"text": "¡Claro! ¿Para tomar aquí o para llevar?"}],
            "debrief": [debriefed],
        }
    )
    async with await _wire(monkeypatch, provider):
        await _run(
            async_engine, owner, attempt, "actor", text="Hola, quiero un café con leche, por favor."
        )
        await _control(async_engine, owner, attempt, "stop")
        assert (await _run(async_engine, owner, attempt, "feedback")).outcome == "answered"
    played = provider.read("partner")[0]
    assert played["character"]["name"] == catalog.cast_line("keeper.cafe", "name", "es")
    assert played["dialogue"][0] == {
        "id": str(greeting.id),
        "speaker": "actor",
        "text": greeting.text,
    }
    (summary,) = await _metrics(async_engine, owner)
    assert (summary.activity, summary.objectives_total, summary.language) == (
        "encounter",
        0,
        "es",
    )
