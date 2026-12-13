"""How a meeting card puts a domain's values into words: templates, audio, sections, people."""

from __future__ import annotations

import pytest

from src.core.i18n_drafts import get_draft_preview_labels
from src.core.i18n_meeting_templates import TEMPLATE_KEYS, get_template_name
from src.domains.agents.application.cards.model import CardContext
from src.domains.agents.application.cards.views_meetings import (
    NO_TEMPLATE,
    kept_audio,
    participants,
    report_sections,
    template_name,
    template_sections,
)
from src.domains.agents.drafts.dates import draft_datetime_formatter
from src.domains.meetings.template_catalogue import BUILTIN_BY_KEY

pytestmark = pytest.mark.unit

FR = CardContext(
    labels=get_draft_preview_labels("fr"),
    format_dt=draft_datetime_formatter("Europe/Paris", "fr"),
    language="fr",
    timezone="Europe/Paris",
)


class TestTemplateName:
    def test_every_built_in_of_the_catalogue_is_named_by_core(self) -> None:
        """The card reads core's names, never the domain (it imports agents: a cycle).

        A catalogue built-in core does not name would read « a built-in template ».
        """
        assert set(BUILTIN_BY_KEY) <= set(TEMPLATE_KEYS)

    def test_a_built_in_is_named_in_the_reader_s_language(self) -> None:
        key = next(iter(BUILTIN_BY_KEY))
        assert template_name(f"builtin:{key}", FR) == get_template_name(key, "fr")

    def test_a_built_in_the_catalogue_no_longer_holds_is_said_to_be_one(self) -> None:
        """A stored preference may outlive its built-in: the card still reads."""
        assert template_name("builtin:retired_one", FR) == "Un modèle intégré"

    def test_a_template_of_the_person_s_own_is_never_named_by_its_reference(self) -> None:
        words = template_name("user:3bd49a36-17db-4084-bd9f-4a3cfdbd2cf3", FR)
        assert words == "Un de tes modèles" and "3bd49a36" not in words

    def test_no_template_is_the_automatic_choice(self) -> None:
        """What an absent reference stands for (``Fact.nothing``) reads as the automatic choice."""
        assert template_name(NO_TEMPLATE, FR) == "Choix automatique"


class TestOtherWords:
    def test_audio_kept_for_some_hours_or_deleted_at_the_end(self) -> None:
        assert kept_audio(24, FR) == "24 h"
        assert kept_audio(0, FR) == "Supprimé dès la fin du traitement"
        with pytest.raises(ValueError):
            kept_audio(True, FR)

    def test_a_template_s_sections_one_per_line(self) -> None:
        sections = [
            {"label": "Résumé", "instruction": "L’essentiel en trois phrases."},
            {"label": "Décisions", "instruction": "Une décision par ligne."},
        ]
        assert template_sections(sections, FR) == (
            "Résumé — L’essentiel en trois phrases.\nDécisions — Une décision par ligne."
        )

    def test_a_report_s_sections_whole_each_under_its_heading(self) -> None:
        sections = [
            {"label": "Résumé", "kind": "paragraph", "paragraph": "Projet validé."},
            {
                "label": "Actions",
                "kind": "action_items",
                "action_items": [
                    {"description": "Envoyer le devis", "owner": "Alex", "due_date": "2099-01-15"},
                    {"description": "Relire", "owner": None, "due_date": None},
                ],
            },
        ]
        assert report_sections(sections, FR) == (
            "Résumé\nProjet validé.\n\nActions\n• Envoyer le devis (Alex, 2099-01-15)\n• Relire"
        )

    def test_people_by_name_with_their_role_or_by_their_speaker_label(self) -> None:
        people = [
            {"label": "S1", "name": "Alex", "role": "animateur"},
            {"label": "S2", "name": None, "role": None},
        ]
        assert participants(people, FR) == "Alex (animateur), S2"

    @pytest.mark.parametrize("value", [None, "text", [1, 2]])
    def test_a_list_that_is_not_records_is_refused(self, value: object) -> None:
        with pytest.raises(ValueError):
            template_sections(value, FR)
