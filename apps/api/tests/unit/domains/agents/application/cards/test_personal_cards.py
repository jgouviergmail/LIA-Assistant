"""The cards of the personal data operations: SMS, the phone, health, home, notification devices.

Each case takes a real draft of the recorded corpus (built through the
production preparation) and reads the card the chat draws.
"""

from __future__ import annotations

import pytest

from src.core.i18n import Language
from src.core.i18n_application_cards import APPLICATION_CARD_TITLES
from src.domains.agents.display.icons import Icons
from tests.unit.domains.agents.application.cards.corpus_personal import (
    new_phone_number,
    sms_of_a_week,
    sms_token_revoked_twice,
    unreadable_number,
)
from tests.unit.domains.agents.application.cards.drafts import recorded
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

BALLOON = "\N{SPEECH BALLOON}"
RECEIVER = "\N{TELEPHONE RECEIVER}"
HEART = "\N{HEAVY BLACK HEART}\N{VARIATION SELECTOR-16}"
HOUSE = "\N{HOUSE BUILDING}"
MOBILE = "\N{MOBILE PHONE}"
OPERATIONS = (
    "health_samples.delete",
    "health_token.create",
    "health_token.revoke",
    "home_location.update",
    "notification_device.remove",
    "phone_number.update",
    "phone_preferences.update",
    "sms_messages.delete",
    "sms_preferences.update",
    "sms_sender_block.update",
    "sms_token.create",
    "sms_token.revoke",
)
PERMANENT = "Cette suppression est définitive."
SHOWN_ONCE = "Sa valeur secrète ne s’affiche qu’une fois, dans ce navigateur — jamais dans le chat."
SENDS_REFUSED = "Ses prochains envois sont refusés ; ce qu’il a déjà envoyé reste."
ALREADY_REVOKED = "Ce jeton est déjà révoqué : rien ne change."
EXPORTS_INVALIDATED = "Les exports hébergés sont invalidés ; les copies déjà téléchargées restent."


class TestSms:
    def test_opening_the_sms_to_the_assistant_says_what_it_reads(self) -> None:
        spec = card(recorded("sms_preferences.update"))
        assert head(spec) == ("Modifier les préférences SMS", f"{CHANGED}{BALLOON}", Icons.EDIT)
        assert facts(spec) == [("Accès de l’assistant", "Non → Oui")]
        assert warned(spec) == [
            "LIA pourra lire tes SMS pour répondre, préparer tes synthèses et tes notifications."
        ]

    def test_blocking_a_sender_says_their_next_sms_are_not_kept(self) -> None:
        spec = card(recorded("sms_sender_block.update"))
        assert facts(spec) == [("Expéditeur", "BANK"), ("Bloqué", "Non → Oui")]
        assert warned(spec) == [
            "Ses prochains SMS ne sont plus enregistrés ; ceux déjà reçus restent."
        ]

    def test_deleting_every_sms_says_it_is_final_and_what_stays(self) -> None:
        spec = card(recorded("sms_messages.delete"))
        assert head(spec) == ("Supprimer des SMS", f"{REMOVED}{BALLOON}", Icons.DELETE)
        assert facts(spec) == [("Messages", "1")]
        assert warned(spec) == ["Tous tes SMS sont supprimés.", PERMANENT, EXPORTS_INVALIDATED]

    def test_deleting_a_week_of_sms_names_the_period(self) -> None:
        spec = card(sms_of_a_week(3))
        said = dict(facts(spec))
        assert said["Messages"] == "3" and "Depuis" in said and "Jusqu’au" in said
        assert warned(spec) == [PERMANENT, EXPORTS_INVALIDATED]

    def test_a_token_already_revoked_changes_nothing(self) -> None:
        assert warned(card(sms_token_revoked_twice())) == [ALREADY_REVOKED]

    def test_a_token_names_its_source_and_how_its_secret_is_shown(self) -> None:
        spec = card(recorded("sms_token.create"))
        assert facts(spec) == [("Nom de la source", "iPhone")]
        assert warned(spec) == [SHOWN_ONCE]

    def test_revoking_a_token_says_its_next_sends_are_refused(self) -> None:
        spec = card(recorded("sms_token.revoke"))
        said = dict(facts(spec))
        assert said["Nom de la source"] == "iPhone" and "Créé le" in said
        assert warned(spec) == [SENDS_REFUSED]


class TestPhone:
    def test_removing_the_number_says_lia_can_no_longer_call(self) -> None:
        spec = card(recorded("phone_number.update", {"after.phone_number.number": None}))
        assert head(spec)[1:] == (f"{CHANGED}{RECEIVER}", Icons.EDIT)
        assert facts(spec) == [("Mon numéro de téléphone", "+33612345678 → rien")]
        assert warned(spec) == ["LIA ne pourra plus t’appeler."]

    def test_the_same_number_changes_nothing(self) -> None:
        spec = card(recorded("phone_number.update", {"after.phone_number.number": "+33612345678"}))
        assert facts(spec) == [("Mon numéro de téléphone", "+33612345678")]
        assert warned(spec) == []

    @pytest.mark.parametrize(
        ("number", "row", "said"),
        [
            (None, [], "Numéro enregistré illisible : il est effacé."),
            (
                "+33698765432",
                [("Mon numéro de téléphone", "rien → +33698765432")],
                "Numéro enregistré illisible : il est remplacé.",
            ),
        ],
        ids=["cleared", "replaced"],
    )
    def test_an_unreadable_number_is_said_so(
        self, number: str | None, row: list[tuple[str, str]], said: str
    ) -> None:
        """« rien » is no unreadable number: the card says what stood there."""
        spec = card(unreadable_number(number))
        assert facts(spec) == row
        assert said in warned(spec)

    def test_a_new_number_is_to_verify_never_said_verified(self) -> None:
        spec = card(new_phone_number("+33698765432"))
        assert facts(spec) == [("Mon numéro de téléphone", "+33612345678 → +33698765432")]
        assert warned(spec) == ["Le nouveau numéro devra être vérifié par un appel."]

    def test_the_call_mode_reads_in_the_screen_s_words(self) -> None:
        spec = card(
            recorded(
                "phone_preferences.update", {"after.phone_preferences.values.call_mode": "direct"}
            )
        )
        assert facts(spec) == [("Comment LIA mène tes appels", "Live → Live direct")]
        assert warned(spec) == ["S’applique aux prochains appels."]


class TestHealth:
    def test_deleting_every_kind_counts_the_measurements(self) -> None:
        spec = card(
            recorded("health_samples.delete", {"before.health_samples_to_delete.samples": 2})
        )
        assert head(spec) == ("Supprimer des mesures de santé", f"{REMOVED}{HEART}", Icons.DELETE)
        assert facts(spec) == [("Type de mesure", "Tous"), ("Mesures", "2")]
        assert warned(spec) == [
            PERMANENT,
            "Les jetons d’ingestion restent actifs : de nouvelles mesures peuvent arriver.",
        ]

    def test_one_kind_is_named_as_the_screen_names_it(self) -> None:
        spec = card(
            recorded("health_samples.delete", {"before.health_samples_to_delete.kind": "steps"})
        )
        assert facts(spec) == [("Type de mesure", "Nombre de pas"), ("Mesures", "1")]

    def test_nothing_to_delete_is_said_so(self) -> None:
        spec = card(
            recorded("health_samples.delete", {"before.health_samples_to_delete.samples": 0})
        )
        assert warned(spec) == ["Aucune mesure ne correspond : rien n’est supprimé."]

    def test_a_token_names_itself_and_how_its_secret_is_shown(self) -> None:
        spec = card(recorded("health_token.create"))
        assert facts(spec) == [("Nom", "Owned watch")]
        assert warned(spec) == [SHOWN_ONCE]

    def test_revoking_says_the_next_sends_are_refused(self) -> None:
        spec = card(
            recorded("health_token.revoke", {"before.health_token_to_revoke.label": "Watch 0"})
        )
        assert dict(facts(spec))["Nom"] == "Watch 0"
        assert warned(spec) == [SENDS_REFUSED]

    def test_a_token_already_revoked_changes_nothing(self) -> None:
        spec = card(
            recorded("health_token.revoke", {"before.health_token_to_revoke.label": "Watch"})
        )
        assert warned(spec) == [ALREADY_REVOKED]


class TestHomeAndDevices:
    def test_a_first_home_reads_from_none(self) -> None:
        spec = card(recorded("home_location.update", {"after.home_location.address": "Revised"}))
        assert head(spec)[1:] == (f"{CHANGED}{HOUSE}", Icons.EDIT)
        assert facts(spec) == [("Adresse du domicile", "Aucune → Revised")]
        assert warned(spec) == []

    def test_forgetting_the_home_forgets_the_last_position(self) -> None:
        spec = card(
            recorded(
                "home_location.update",
                {"before.home_location.address": "Old", "after.last_known_location": None},
            )
        )
        assert facts(spec) == [("Adresse du domicile", "Old → Aucune")]
        assert warned(spec) == ["La dernière position enregistrée est effacée."]

    def test_a_removed_device_says_the_browser_keeps_its_permission(self) -> None:
        spec = card(recorded("notification_device.remove"))
        assert head(spec) == (
            "Retirer un appareil de tes notifications",
            f"{REMOVED}{MOBILE}",
            Icons.DELETE,
        )
        said = dict(facts(spec))
        assert said["Appareil"] == "Browser 0" and said["Type d’appareil"] == "Navigateur"
        assert "Inscrit le" in said
        assert warned(spec) == [
            "La permission du navigateur ne change pas : réactive les notifications sur cet "
            "appareil pour le réinscrire."
        ]


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("operation", OPERATIONS)
def test_every_language_draws_the_card_in_its_own_words(language: Language, operation: str) -> None:
    spec = card(recorded(operation), language)
    assert spec.title == APPLICATION_CARD_TITLES[language][operation]
    assert len(spec.lines) >= 2 and speaks_its_language(spec)
