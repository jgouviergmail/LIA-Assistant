"""The cards of what connects to the account: devices, channels, connectors, Live, personalisation.

Each case takes a real draft — recorded through the production preparation, or a
recorded one holding the values the case needs (``corpus_connections``) — and
reads the card the chat draws, in the words of the settings screen it changes.
"""

from __future__ import annotations

import pytest

from src.core.i18n import Language
from src.core.i18n_application_cards import APPLICATION_CARD_TITLES
from src.domains.agents.display.icons import Icons
from tests.unit.domains.agents.application.cards.corpus_connections import (
    connector_preference,
    live_reflexes,
    live_settings,
    other_devices,
    personalised,
    signed_in_device,
)
from tests.unit.domains.agents.application.cards.drafts import recorded
from tests.unit.domains.agents.application.cards.reading import (
    CHANGED,
    LANGUAGES,
    REMOVED,
    card,
    facts,
    head,
    said,
    speaks_its_language,
    warned,
)

pytestmark = pytest.mark.unit

COMPUTER = "\N{PERSONAL COMPUTER}"
SPEECH = "\N{LEFT SPEECH BUBBLE}\N{VARIATION SELECTOR-16}"
LINK = "\N{LINK SYMBOL}"
VOICE = "\N{SPEAKING HEAD IN SILHOUETTE}\N{VARIATION SELECTOR-16}"
BACKGROUND = "Les tâches déjà lancées en arrière-plan se poursuivent."
NEXT_SESSIONS = "S’applique aux prochaines sessions Live."
OPERATIONS = (
    "device_session.revoke",
    "device_sessions.revoke_others",
    "channel_binding.unlink",
    "channel_binding.update",
    "connector_connection.unlink",
    "connector_preferences.update",
    "live_connector_preferences.update",
    "live_preferences.update",
    "preferences.update",
)


class TestDevices:
    def test_the_device_in_use_warns_that_the_answer_may_be_cut(self) -> None:
        spec = card(signed_in_device(current=True))
        assert head(spec) == ("Déconnecter un appareil", f"{REMOVED}{COMPUTER}", Icons.DELETE)
        assert facts(spec) == [
            ("Appareil", "My laptop"),
            ("Connecté le", "samedi 10 janvier 2099 à 03:00"),
            ("Dernière activité", "jeudi 15 janvier 2099 à 04:03"),
            ("Adresse IP", "192.168.1.x"),
        ]
        assert warned(spec) == [
            "C’est l’appareil que tu utilises : la réponse en cours peut être interrompue.",
            BACKGROUND,
        ]

    def test_another_device_only_says_what_carries_on(self) -> None:
        assert warned(card(signed_in_device(current=False))) == [BACKGROUND]

    def test_a_device_nothing_names_is_an_unknown_device(self) -> None:
        spec = card(recorded("device_session.revoke"))
        assert facts(spec)[0] == ("Appareil", "Appareil inconnu")

    def test_the_other_devices_are_counted_never_listed(self) -> None:
        spec = card(
            other_devices(
                {"device_name": "Tablette"}, {"ua_family": "firefox", "os_family": "linux"}
            )
        )
        assert head(spec) == (
            "Déconnecter tous les autres appareils",
            f"{REMOVED}{COMPUTER}",
            Icons.DELETE,
        )
        assert facts(spec) == [("Appareils à déconnecter", "2")]
        assert "Tablette" not in said(spec.lines) and "firefox" not in said(spec.lines)
        assert warned(spec) == ["Cet appareil reste connecté.", BACKGROUND]

    def test_with_no_other_device_the_card_says_so(self) -> None:
        spec = card(recorded("device_sessions.revoke_others"))
        assert facts(spec) == []
        assert warned(spec) == [
            "Cet appareil reste connecté.",
            "Aucun autre appareil n’est connecté.",
        ]


class TestChannels:
    def test_unlinking_names_the_channel_and_what_is_lost(self) -> None:
        spec = card(recorded("channel_binding.unlink"))
        assert head(spec) == ("Délier un canal de messagerie", f"{REMOVED}{SPEECH}", Icons.DELETE)
        assert facts(spec) == [("Canal", "Telegram"), ("Lié en tant que", "@reader")]
        assert warned(spec) == [
            "Tu ne pourras plus échanger avec LIA sur ce canal sans le lier à nouveau."
        ]

    def test_switching_it_off_says_its_state_as_the_settings_do(self) -> None:
        spec = card(recorded("channel_binding.update"))
        assert head(spec) == (
            "Activer ou désactiver un canal de messagerie",
            f"{CHANGED}{SPEECH}",
            Icons.EDIT,
        )
        assert facts(spec) == [
            ("Canal", "Telegram"),
            ("Lié en tant que", "@reader"),
            ("État", "Actif → Inactif"),
        ]


class TestConnectors:
    def test_disconnecting_a_shared_grant_says_the_others_keep_it(self) -> None:
        spec = card(
            recorded(
                "connector_connection.unlink",
                {"before.connector_to_disconnect.connector_type": "google_gmail"},
            )
        )
        assert head(spec) == ("Déconnecter un connecteur", f"{REMOVED}{LINK}", Icons.DELETE)
        assert facts(spec) == [
            ("Connecteur", "Gmail"),
            ("Compte", "reader@example.test"),
            ("Connecté le", "mardi 08 décembre 2026 à 09:23"),
        ]
        assert warned(spec) == [
            "L’autorisation donnée au fournisseur reste valable pour tes autres services connectés."
        ]

    def test_a_connector_of_its_own_grant_warns_of_nothing(self) -> None:
        assert warned(card(recorded("connector_connection.unlink"))) == []

    def test_a_preference_reads_old_then_new(self) -> None:
        spec = card(recorded("connector_preferences.update"))
        assert head(spec) == (
            "Modifier les préférences d’un connecteur",
            f"{CHANGED}{LINK}",
            Icons.EDIT,
        )
        assert facts(spec) == [
            ("Connecteur", "Google Calendar"),
            ("Calendrier par défaut", "Before → After"),
        ]

    def test_a_preference_set_for_the_first_time_leaves_the_provider_s_default(self) -> None:
        spec = card(connector_preference("google_tasks", "default_task_list_name", None, "Courses"))
        assert facts(spec) == [
            ("Connecteur", "Google Tasks"),
            ("Compte", "reader@example.test"),
            ("Liste de tâches par défaut", "Par défaut du fournisseur → Courses"),
        ]

    def test_a_signature_cleared_reads_as_none(self) -> None:
        spec = card(connector_preference("google_gmail", "signature", "— Ada", None))
        assert facts(spec)[-1] == ("Signature", "— Ada → rien")


class TestLive:
    def test_a_provider_s_settings_read_as_its_screen_says_them(self) -> None:
        spec = card(recorded("live_connector_preferences.update"))
        assert head(spec) == (
            "Modifier les réglages d’un fournisseur Live",
            f"{CHANGED}{VOICE}",
            Icons.EDIT,
        )
        assert facts(spec) == [("Connecteur", "Live (Gemini)"), ("Voix", "Kore → Puck")]
        assert warned(spec) == [NEXT_SESSIONS]

    def test_durations_and_ceiling_read_in_their_units(self) -> None:
        spec = card(
            live_settings(
                {"model": "model", "thinking_level": None, "idle_timeout_seconds": 60},
                {
                    "model": "model-2",
                    "thinking_level": "low",
                    "idle_timeout_seconds": 90,
                    "session_max_minutes": 0,
                    "session_budget_eur": 3.5,
                },
            )
        )
        assert facts(spec) == [
            ("Connecteur", "Live (Gemini)"),
            ("Modèle", "model → model-2"),
            ("Niveau de réflexion", "rien → low"),
            ("Silence avant la fin de la session", "60 s → 90 s"),
            ("Durée maximale d’une session", "10 min → Sans limite"),
            ("Plafond de dépense par session", "Aucun plafond → 3.5 €"),
        ]

    @pytest.mark.parametrize(
        ("was", "now", "row"),
        [
            (
                {"end_of_speech": "normal"},
                {"end_of_speech": "calm"},
                ("Fin de phrase", "Normale → Calme"),
            ),
            (
                {"interruptions": False},
                {"interruptions": True},
                ("LIA s’arrête quand je parle", "Non → Oui"),
            ),
            (
                {"result_delivery": "interrupt"},
                {"result_delivery": "when_idle"},
                ("Quand LIA a une réponse", "Le dire tout de suite → Attendre la prochaine pause"),
            ),
        ],
        ids=["end of speech", "interruptions", "delivery"],
    )
    def test_a_reflex_reads_the_live_settings_choices(
        self, was: dict[str, object], now: dict[str, object], row: tuple[str, str]
    ) -> None:
        spec = card(live_reflexes(was, now))
        assert head(spec)[0] == "Modifier les préférences du Live"
        assert facts(spec) == [row]
        assert warned(spec) == [NEXT_SESSIONS]


class TestPersonalisation:
    def test_an_mcp_strategy_nobody_set_is_the_instance_s(self) -> None:
        spec = card(recorded("preferences.update", {"after.mcp_hitl_required": True}))
        assert head(spec) == (
            "Modifier ta personnalisation",
            "\N{GEAR}\N{VARIATION SELECTOR-16}",
            Icons.SETTINGS,
        )
        assert facts(spec) == [
            (
                "Toujours demander avant un outil MCP",
                "Valeur par défaut de l’instance → Toujours demander",
            )
        ]

    def test_times_strategy_format_and_personality_read_their_own_way(self) -> None:
        assert facts(card(personalised())) == [
            ("Début du mode clair", "07:00 → 07:30"),
            ("Début du noir absolu", "22:00 → 23:00"),
            ("Toujours demander avant un outil MCP", "Toujours demander → Suivre les déclarations"),
            ("Format d’image", "PNG → WebP"),
            ("Personnalité", "Par défaut → Une autre personnalité"),
            ("Qualité d’image", "Moyenne → Haute"),
        ]


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("operation", OPERATIONS)
def test_every_language_draws_the_card_in_its_own_words(language: Language, operation: str) -> None:
    spec = card(recorded(operation), language)
    assert spec.title == APPLICATION_CARD_TITLES[language][operation]
    assert len(spec.lines) >= 2 and speaks_its_language(spec)
