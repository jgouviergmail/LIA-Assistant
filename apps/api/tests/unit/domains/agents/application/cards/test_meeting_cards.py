"""The cards of the meeting operations: recordings, minutes, templates, preferences.

Each case takes a real draft — recorded through the production preparation, or
built through the operation's own schemas (``corpus_meetings``) — and reads the
card the chat draws.
"""

from __future__ import annotations

import pytest

from src.core.constants import MEETINGS_DEFAULT_BUILTIN_TEMPLATE_KEY
from src.core.i18n import Language
from src.core.i18n_application_cards import APPLICATION_CARD_TITLES
from src.core.i18n_meeting_templates import get_template_name
from src.domains.agents.application.recording_device_schemas import RecordingAction
from src.domains.agents.display.icons import Icons
from tests.unit.domains.agents.application.cards.corpus_meetings import (
    RECORDER_ACTIONS,
    recorder_action,
    template_with_a_description,
)
from tests.unit.domains.agents.application.cards.drafts import recorded, reshaped
from tests.unit.domains.agents.application.cards.reading import (
    CHANGED,
    LANGUAGES,
    REMOVED,
    card,
    facts,
    head,
    speaks_its_language,
    warned,
)

pytestmark = pytest.mark.unit

MICROPHONE = "\N{STUDIO MICROPHONE}\N{VARIATION SELECTOR-16}"
OPERATIONS = (
    "meeting.delete",
    "meeting.retry",
    "meeting_device.control",
    "meeting_preferences.update",
    "meeting_report.download",
    "meeting_report.email",
    "meeting_report.reformat",
    "meeting_report.regenerate",
    "meeting_report.restore",
    "meeting_report.update",
    "meeting_template.create",
    "meeting_template.delete",
    "meeting_template.update",
    "meeting_transcript.delete",
)
PERMANENT = "Cette suppression est définitive."
PROCESSING = "La transcription et le compte rendu comptent dans ton usage."
SYNTHESIS = "La rédaction et l’indexation comptent dans ton usage."
REPLACED = "Les modifications faites à la main sont remplacées."


class TestMeetings:
    def test_a_removal_says_what_goes_and_what_is_kept(self) -> None:
        spec = card(recorded("meeting.delete", {"before.meeting_delete.transcript_present": True}))
        assert head(spec) == ("Supprimer une réunion", f"{REMOVED}{MICROPHONE}", Icons.DELETE)
        assert facts(spec) == [
            ("Réunion", "<script>Literal</script>"),
            ("Fichiers audio", "2"),
            ("Avec sa transcription", "Oui"),
        ]
        assert warned(spec) == [
            PERMANENT,
            "Les comptes rendus qui en ont été tirés sont conservés.",
        ]

    def test_a_retry_names_the_meeting_its_state_and_where_the_minutes_go(self) -> None:
        mailed = recorded(
            "meeting.retry",
            {"before.meeting_retry.preferences_at_confirmation.auto_email": True},
        )
        spec = card(mailed)
        assert head(spec) == ("Relancer le traitement d’une réunion", MICROPHONE, Icons.MEETING)
        assert facts(spec) == [
            ("Réunion", "<script>Literal</script>"),
            ("État", "Échec"),
            ("Envoyé par e-mail à", "owner@example.test"),
        ]
        assert warned(spec) == [PROCESSING]

    def test_a_retry_with_no_mail_at_the_end_names_no_recipient(self) -> None:
        quiet = recorded(
            "meeting.retry",
            {"before.meeting_retry.preferences_at_confirmation.auto_email": False},
        )
        assert "Envoyé par e-mail à" not in dict(facts(card(quiet)))


class TestRecorder:
    @pytest.mark.parametrize(
        ("action", "said", "warning"),
        [
            ("start", "Démarrer l’enregistrement", "Le micro s’ouvre avec ta permission."),
            ("resume", "Reprendre l’enregistrement", "Le micro s’ouvre avec ta permission."),
            ("stop", "Arrêter et traiter", PROCESSING),
            (
                "finalize_with_gaps",
                "Finaliser malgré les passages manquants",
                "Le compte rendu sera fait avec ce qui a été enregistré : "
                "il lui manquera des passages.",
            ),
            (
                "discard",
                "Abandonner l’enregistrement",
                "L’enregistrement et son audio sont supprimés définitivement.",
            ),
        ],
    )
    def test_each_action_says_what_it_brings(
        self, action: RecordingAction, said: str, warning: str
    ) -> None:
        spec = card(recorder_action(action))
        assert facts(spec) == [("Action", said)]
        assert warned(spec) == [warning]

    def test_every_action_is_held(self) -> None:
        assert set(RECORDER_ACTIONS) == {"start", "stop", "resume", "finalize_with_gaps", "discard"}


class TestPreferences:
    def test_a_change_reads_old_then_new_in_the_interface_s_words(self) -> None:
        spec = card(
            recorded("meeting_preferences.update", {"after.meeting_preferences.auto_email": True})
        )
        assert head(spec) == (
            "Modifier les préférences des réunions",
            f"{CHANGED}{MICROPHONE}",
            Icons.EDIT,
        )
        assert facts(spec) == [("Compte rendu par e-mail", "Non → Oui")]
        assert warned(spec) == ["S’applique aux prochaines réunions."]

    def test_what_the_command_names_is_said_even_when_it_does_not_move(self) -> None:
        asked = recorded(
            "meeting_preferences.update",
            {
                "before.meeting_preferences.keep_audio_hours": 0,
                "after.meeting_preferences.auto_email": False,
            },
        )
        said = dict(facts(card(asked)))
        assert said["Compte rendu par e-mail"] == "Non"

    def test_choosing_a_default_template_reads_from_the_automatic_choice(self) -> None:
        chosen = f"builtin:{MEETINGS_DEFAULT_BUILTIN_TEMPLATE_KEY}"
        content = reshaped(
            recorded("meeting_preferences.update", {"after.meeting_preferences.auto_email": True}),
            {
                "intent.meeting_preferences.request.default_template_ref": chosen,
                "after.meeting_preferences.default_template_ref": chosen,
            },
        )
        said = dict(facts(card(content)))
        assert said["Modèle par défaut"] == (
            f"Choix automatique → {get_template_name(MEETINGS_DEFAULT_BUILTIN_TEMPLATE_KEY, 'fr')}"
        )

    def test_audio_kept_reads_in_hours(self) -> None:
        longer = recorded(
            "meeting_preferences.update", {"after.meeting_preferences.keep_audio_hours": 24}
        )
        assert dict(facts(card(longer)))["Audio après traitement"] == "3 h → 24 h"


class TestMinutes:
    def test_a_pdf_names_the_meeting_its_language_and_its_file(self) -> None:
        spec = card(
            recorded("meeting_report.download", {"after.meeting_pdf_download.language": "de"})
        )
        assert facts(spec) == [
            ("Réunion", "<script>Literal</script>"),
            ("Langue", "Allemand"),
            ("Fichier", "minutes.pdf"),
        ]
        assert warned(spec) == [
            "Le PDF contient tout le compte rendu actuel.",
            "Le téléchargement démarre dans ton navigateur après confirmation.",
        ]

    def test_an_email_names_who_sends_to_whom_and_what(self) -> None:
        spec = card(recorded("meeting_report.email", {"before.meeting_email_send.language": "fr"}))
        assert facts(spec) == [
            ("Réunion", "Controlled minutes"),
            ("À", "test@example.com"),
            ("De", "platform@example.test"),
            ("Objet", "Compte rendu de réunion · Controlled minutes"),
            ("Langue", "Français"),
        ]
        assert warned(spec) == ["L’e-mail contient tout le compte rendu actuel."]

    @pytest.mark.parametrize(
        ("mode", "outcome", "warning"),
        [
            ("replace", "Remplacer le compte rendu actuel", REPLACED),
            ("new", "Nouveau compte rendu", "Le compte rendu d’origine est conservé."),
        ],
    )
    def test_a_reformat_says_what_becomes_of_the_minutes(
        self, mode: str, outcome: str, warning: str
    ) -> None:
        spec = card(recorded("meeting_report.reformat", {"after.meeting_reformat.mode": mode}))
        said = dict(facts(spec))
        assert said["Résultat"] == outcome and said["Sections"] == "Summary"
        assert warned(spec) == [warning, SYNTHESIS]

    def test_a_regeneration_names_its_template_and_its_sections(self) -> None:
        spec = card(
            recorded(
                "meeting_report.regenerate",
                {"before.meeting_regeneration.current_title": "Controlled"},
            )
        )
        said = dict(facts(spec))
        assert said["Réunion"] == "Controlled"
        assert said["Modèle"] == "Compte rendu de réunion"
        assert said["Sections"].startswith("Résumé, Sujets abordés, Décisions")
        assert warned(spec) == [REPLACED, SYNTHESIS]

    @pytest.mark.parametrize(
        ("identical", "warning"),
        [(True, "Déjà identique : rien ne change."), (False, REPLACED)],
    )
    def test_a_restoration_says_whether_anything_changes(
        self, identical: bool, warning: str
    ) -> None:
        spec = card(
            recorded(
                "meeting_report.restore",
                {"before.meeting_report_restore.matches_generated": identical},
            )
        )
        assert facts(spec) == [("Version générée", "Controlled minutes"), ("Sections", "Summary")]
        assert warned(spec)[0] == warning

    def test_an_edit_shows_the_new_sections_whole_and_who_is_cleared(self) -> None:
        spec = card(
            recorded(
                "meeting_report.update",
                {"after.meeting_report_update.values.location_label": "New place"},
            )
        )
        assert head(spec)[1:] == (f"{CHANGED}{MICROPHONE}", Icons.EDIT)
        said = dict(facts(spec))
        assert said["Lieu"] == "Preserved place → New place"
        assert said["Participants"] == "Preserved participant → rien"
        assert said["Sections"] == "Summary\nExplicit new body"

    def test_an_edit_that_chooses_a_template_names_it(self) -> None:
        spec = card(
            recorded(
                "meeting_report.update",
                {"after.meeting_report_update.values.template_name": "Daily"},
            )
        )
        assert facts(spec) == [("Modèle", "rien → Daily")]


class TestTemplates:
    def test_a_new_template_shows_its_sections_whole(self) -> None:
        spec = card(template_with_a_description("Pour les points d’équipe du lundi."))
        assert facts(spec) == [
            ("Nom", "Original (2)"),
            ("Catégorie", "Commercial et conseil"),
            ("Description", "Pour les points d’équipe du lundi."),
            ("Sections", "Summary — Preserve literal instruction"),
        ]

    def test_removing_the_default_template_says_the_choice_turns_automatic(self) -> None:
        spec = card(recorded("meeting_template.delete"))
        assert head(spec)[2] == Icons.DELETE
        assert warned(spec) == [
            PERMANENT,
            "C’était ton modèle par défaut : le choix redevient automatique.",
        ]

    def test_a_change_names_the_template_old_then_new(self) -> None:
        assert facts(card(recorded("meeting_template.update"))) == [("Nom", "Original → Updated")]


class TestTranscript:
    @pytest.mark.parametrize(
        ("present", "warning"),
        [
            (True, "Le compte rendu est conservé, mais ne pourra plus être régénéré ni reformaté."),
            (False, "Il n’y a plus de transcription : rien ne change."),
        ],
    )
    def test_deleting_a_transcript_says_what_it_costs(self, present: bool, warning: str) -> None:
        spec = card(
            recorded(
                "meeting_transcript.delete",
                {"before.meeting_transcript_delete.has_transcript": present},
            )
        )
        assert facts(spec) == [("Réunion", "Controlled minutes")]
        assert warned(spec) == [warning]


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("operation", OPERATIONS)
def test_every_language_draws_the_card_in_its_own_words(language: Language, operation: str) -> None:
    spec = card(recorded(operation), language)
    assert spec.title == APPLICATION_CARD_TITLES[language][operation]
    assert len(spec.lines) >= 2 and speaks_its_language(spec)
