"""Builders of language sessions shared by the unit and integration suites (ADR-396)."""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.security.utils import decrypt_data, encrypt_data
from src.domains.training.evidence import Evidence
from src.domains.training.language_outputs import (
    DrillItem,
    DrillSet,
    SituationCard,
)
from src.domains.training.language_schemas import ImmersionProfile
from src.domains.training.models import TrainingPayload
from src.domains.training.schemas import AttemptContent, Preparation

#: A situation every test can name: changing a train ticket.
SITUATION = "change_ticket"


def profile(**overrides: Any) -> ImmersionProfile:
    """An Italian B1 session explained in French, from the catalogue, unless overridden."""
    fields: dict[str, Any] = {
        "language": "it",
        "variant": "it-IT",
        "level": "B1",
        "explanation": "fr",
        "activity": "situation",
        "situation": SITUATION,
    }
    return ImmersionProfile.model_validate({**fields, **overrides})


def preparation(**overrides: Any) -> Preparation:
    """A language preparation around :func:`profile`."""
    return Preparation(
        title="Changer mon billet",
        goal="Prendre le train de ce soir",
        immersion=profile(**overrides),
    )


def card(**overrides: Any) -> SituationCard:
    """A complete situation card with a private partner brief."""
    fields: dict[str, Any] = {
        "partner_name": "Marco",
        "partner_role": "Guichetier",
        "setting": "Le guichet de la gare de Bologne, en fin d'après-midi.",
        "objectives": ["Expliquer ton problème", "Comparer les options", "Confirmer un choix"],
        "vocabulary": [
            {"term": "il biglietto", "gloss": "le billet", "kind": "word"},
            {"term": "il supplemento", "gloss": "le supplément", "kind": "word"},
            {"term": "il binario", "gloss": "le quai", "kind": "word"},
            {"term": "vorrei cambiare", "gloss": "je voudrais changer", "kind": "expression"},
        ],
        "culture": ["En Italie, on composte encore certains billets régionaux."],
        "starter": "",
        "partner_brief": "PARTNER_BRIEF: the 19:10 costs a 10 euro supplement, the 21:40 is free.",
    }
    return SituationCard.model_validate({**fields, **overrides})


def turn(text: str, *, speaker: str = "person", sequence: int = 1) -> Evidence:
    """One typed learner turn, or one generated partner turn."""
    return Evidence(
        id=uuid4(),
        sequence=sequence,
        speaker="person" if speaker == "person" else "actor",
        provenance="typed" if speaker == "person" else "generated",
        text=text,
        created_at=datetime.now(UTC),
    )


def item(kind: str, text: str, answers: list[str], **overrides: Any) -> DrillItem:
    """One exercise item with an instruction and an explanation."""
    fields: dict[str, Any] = {
        "kind": kind,
        "prompt": "Complète",
        "text": text,
        "answers": answers,
        "explanation": "Explication.",
    }
    return DrillItem.model_validate({**fields, **overrides})


def drill(*items: DrillItem) -> DrillSet:
    """An exercise set of the given items."""
    return DrillSet(title="Exercices", focus="Le passé composé", items=list(items))


def closed_items(entry: UUID | None = None) -> list[DrillItem]:
    """Six answerable closed items; the first practises ``entry`` when given."""
    return [
        item("cloze", "Ho ___ il treno.", ["perso"], entry_id=entry),
        item("choice", "Quale?", ["il binario"], choices=["il binario", "la binaria", "il binari"]),
        item("reorder", "treno / il / è / partito", ["il treno è partito"]),
        item("cloze", "Vorrei ___ il biglietto.", ["cambiare"]),
        item("cloze", "A che ora ___ il treno?", ["parte"]),
        item("cloze", "Il ___ è di dieci euro.", ["supplemento"]),
    ]


async def install_card(db: AsyncSession, attempt: UUID, **overrides: Any) -> None:
    """Arrange a prepared session: the card a paid preparation would have published.

    For suites whose subject is not the preparation (Live ownership, captions); the
    preparation itself is proven end to end by ``test_language_journey``. ``overrides``
    are fields of the card (the gender of the partner it invents).
    """
    payload = await db.get(TrainingPayload, attempt)
    assert payload is not None
    content = AttemptContent.model_validate_json(decrypt_data(payload.content_encrypted))
    content.card = card(**overrides)
    payload.content_encrypted = encrypt_data(content.model_dump_json())
