"""Tests for ``DraftCritiqueInteraction._generate_batch_critique``.

Covers the critical HITL confirmation bug (both facets):

- Facet 1 (wording): a NON-destructive batch (send / create / update) must not
  inherit the deletion wording. Before the fix, a batch of emails rendered
  "Cette action est irréversible." + "Confirmes-tu cette suppression ?" — a
  deletion prompt for a send. Destructive (delete) batches must keep that
  wording.
- Facet 2 (recipient): a batch email confirmation must show WHO each email goes
  to, so two same-subject rows are distinguishable (informed consent).

The renderer is action-type driven by the draft display registry (ADR-085),
so the assertions are grammar/locale aware but the logic covers every draft
type via its ``verb_past_key``.
"""

from __future__ import annotations

import pytest

from src.core.i18n_drafts import get_draft_preview_labels
from src.domains.agents.services.hitl.interactions.draft_critique import (
    DraftCritiqueInteraction,
)
from src.domains.shared.markdown_literal import read_as_markdown
from tests.unit.domains.agents.application.cards.drafts import (
    reminder_creation,
    reminder_removal,
    reshaped,
    routine_removal,
)


def _batch(draft_type: str) -> list[dict]:
    """Two same-subject email drafts to two distinct recipients."""
    return [
        {
            "draft_id": "d1",
            "draft_type": draft_type,
            "draft_content": {"to": "leo@example.com", "subject": "Compte rendu"},
        },
        {
            "draft_id": "d2",
            "draft_type": draft_type,
            "draft_content": {"to": "hua@example.com", "subject": "Compte rendu"},
        },
    ]


@pytest.fixture
def interaction() -> DraftCritiqueInteraction:
    """``_generate_batch_critique`` does not touch the question generator."""
    return DraftCritiqueInteraction(question_generator=None)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("language", "header"),
    [
        ("fr", "**Éléments concernés\u00a0:**"),
        ("en", "**Affected items:**"),
        ("zh-CN", "**受影响的项目：**"),
    ],
)
def test_the_items_header_takes_its_languages_punctuation(
    interaction: DraftCritiqueInteraction, language: str, header: str
) -> None:
    """« label : » was written with the French space in every language."""
    msg = interaction._generate_batch_critique(
        draft_type="email_delete",
        batch_drafts=_batch("email_delete"),
        batch_total=2,
        user_language=language,
    )

    assert header in msg, msg


# =============================================================================
# Facet 1 — non-destructive batch must not use deletion wording
# =============================================================================


def test_email_batch_uses_send_wording_not_deletion_fr(
    interaction: DraftCritiqueInteraction,
) -> None:
    msg = interaction._generate_batch_critique(
        draft_type="email",
        batch_drafts=_batch("email"),
        batch_total=2,
        user_language="fr",
    )
    # Correct send title, no deletion wording anywhere.
    assert "Confirmation d'envoi" in msg, msg
    assert "suppression" not in msg.lower(), msg
    assert "irréversible" not in msg.lower(), msg
    # Neutral FOR_EACH question.
    assert "Veux-tu continuer" in msg, msg


def test_email_batch_uses_send_wording_not_deletion_en(
    interaction: DraftCritiqueInteraction,
) -> None:
    msg = interaction._generate_batch_critique(
        draft_type="email",
        batch_drafts=_batch("email"),
        batch_total=2,
        user_language="en",
    )
    assert "Confirm sending" in msg, msg
    assert "deletion" not in msg.lower(), msg
    assert "cannot be undone" not in msg.lower(), msg
    assert "Do you want to continue?" in msg, msg


@pytest.mark.parametrize(
    "draft_type,title_fr",
    [
        ("event", "Confirmation de création"),
        ("event_update", "Confirmation de modification"),
        ("contact", "Confirmation de création"),
        ("task", "Confirmation de création"),
    ],
)
def test_non_destructive_types_never_say_deletion(
    interaction: DraftCritiqueInteraction, draft_type: str, title_fr: str
) -> None:
    """Every non-delete draft type gets its own title and no deletion wording."""
    drafts = [
        {"draft_content": {"summary": "A", "title": "A", "name": "A"}},
        {"draft_content": {"summary": "B", "title": "B", "name": "B"}},
    ]
    msg = interaction._generate_batch_critique(
        draft_type=draft_type,
        batch_drafts=drafts,
        batch_total=2,
        user_language="fr",
    )
    assert title_fr in msg, msg
    assert "suppression" not in msg.lower(), msg
    assert "irréversible" not in msg.lower(), msg
    assert "Veux-tu continuer" in msg, msg


# =============================================================================
# Facet 1 — destructive batch KEEPS deletion wording (no regression)
# =============================================================================


def test_email_delete_batch_keeps_deletion_wording_fr(
    interaction: DraftCritiqueInteraction,
) -> None:
    drafts = [
        {"draft_content": {"subject": "Facture", "date": None}},
        {"draft_content": {"subject": "Spam", "date": None}},
    ]
    msg = interaction._generate_batch_critique(
        draft_type="email_delete",
        batch_drafts=drafts,
        batch_total=2,
        user_language="fr",
    )
    assert "Confirmation de suppression" in msg, msg
    assert "irréversible" in msg.lower(), msg
    assert "Confirmes-tu cette suppression" in msg, msg


def test_email_delete_batch_keeps_deletion_wording_en(
    interaction: DraftCritiqueInteraction,
) -> None:
    drafts = [{"draft_content": {"subject": "Invoice", "date": None}}]
    msg = interaction._generate_batch_critique(
        draft_type="email_delete",
        batch_drafts=drafts,
        batch_total=1,
        user_language="en",
    )
    assert "cannot be undone" in msg.lower(), msg
    assert "Do you confirm this deletion?" in msg, msg


# =============================================================================
# Facet 2 — recipients are shown and distinguishable in a batch
# =============================================================================


def test_email_batch_shows_distinct_recipients(
    interaction: DraftCritiqueInteraction,
) -> None:
    msg = interaction._generate_batch_critique(
        draft_type="email",
        batch_drafts=_batch("email"),
        batch_total=2,
        user_language="fr",
    )
    assert "leo@example.com" in read_as_markdown(msg), msg
    assert "hua@example.com" in read_as_markdown(msg), msg
    # The two item rows must not be identical.
    rows = [line for line in msg.splitlines() if line.startswith("- ")]
    assert len(rows) == 2 and rows[0] != rows[1], rows


def test_a_lot_of_actions_says_what_each_one_is(interaction: DraftCritiqueInteraction) -> None:
    """A loop's reminders are approved from this list alone: their words and hours stand in it."""
    words = ("Relire le compte rendu de mars", "Relire le compte rendu d'avril")
    sides = ("after", "intent")
    drafts = [
        {
            "draft_type": "application_action",
            "draft_content": reshaped(
                reminder_creation(),
                {f"{side}.reminder_to_create.configuration.content": said for side in sides},
            ),
        }
        for said in words
    ]

    msg = read_as_markdown(
        interaction._generate_batch_critique("application_action", drafts, len(drafts), "fr")
    )

    rows = [line for line in msg.splitlines() if line.startswith("- ")]
    assert len(rows) == len(words)
    for row, said in zip(rows, words, strict=True):
        assert "Créer un rappel" in row and said in row and "15 janvier 2099" in row


@pytest.mark.parametrize("language", ["fr", "en", "zh-CN"])
def test_a_lot_of_actions_says_once_what_each_card_warns_of(
    interaction: DraftCritiqueInteraction, language: str
) -> None:
    """A card alone says what goes with the thing removed: approved together, it is said too."""
    removals = [routine_removal("Veille"), reminder_removal(weekly=True), routine_removal("Bilan")]
    drafts = [{"draft_type": "application_action", "draft_content": each} for each in removals]
    labels = get_draft_preview_labels(language)
    warned = [labels["card.note.run_history_removed"], labels["card.note.series_removed"]]

    msg = interaction._generate_batch_critique("application_action", drafts, len(drafts), language)

    paragraphs = msg.split("\n\n")
    assert [each for each in paragraphs if each[3:] in warned] == [f"⚠️ {said}" for said in warned]
    assert paragraphs.index(f"⚠️ {warned[0]}") > next(
        at for at, each in enumerate(paragraphs) if "Bilan" in each
    )


def test_a_lot_of_actions_that_warn_of_nothing_warns_of_nothing(
    interaction: DraftCritiqueInteraction,
) -> None:
    drafts = [{"draft_type": "application_action", "draft_content": reminder_creation()}]

    msg = interaction._generate_batch_critique("application_action", drafts, 1, "fr")

    assert msg.count("⚠️") == 1 and msg.startswith("⚠️")


async def test_the_streamed_batch_keeps_its_no_break_spaces(
    interaction: DraftCritiqueInteraction,
) -> None:
    """The reader receives what the renderer wrote: ``str.split()`` broke the
    French no-break space and re-emitted an ordinary one — the string above was
    right and the chat was not."""
    no_break_space = chr(0xA0)
    prepared = interaction._generate_batch_critique(
        draft_type="email_delete",
        batch_drafts=_batch("email_delete"),
        batch_total=2,
        user_language="fr",
    )
    context = {
        "draft_type": "email_delete",
        "draft_id": "d1",
        "draft_content": {},
        "batch_total": 2,
        "batch_drafts": _batch("email_delete"),
    }

    streamed = "".join(
        [token async for token in interaction.generate_question_stream(context, "fr")]
    )

    assert prepared.count(no_break_space) > 0
    assert streamed.count(no_break_space) == prepared.count(no_break_space)
    assert streamed.count("\n") >= prepared.count("\n")
