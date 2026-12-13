"""The cards of the personal and shared MCP server operations.

Each case takes a real draft of the recorded corpus (built through the
production preparation) and reads the card the chat draws.
"""

from __future__ import annotations

import pytest

from src.core.config import settings
from src.core.i18n import Language
from src.core.i18n_application_cards import APPLICATION_CARD_TITLES
from src.domains.agents.display.icons import Icons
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

PLUG = "\N{ELECTRIC PLUG}"
OPERATIONS = (
    "personal_mcp.configuration",
    "personal_mcp.connection.test",
    "personal_mcp.delete",
    "personal_mcp.description.regenerate",
    "personal_mcp.oauth.disconnect",
    "personal_mcp.oauth_authorize",
    "personal_mcp.settings.update",
    "personal_mcp.state.update",
    "shared_mcp_preferences.update",
)
PRIVATE_FORM = (
    "Tu saisiras l’adresse et les identifiants dans un formulaire privé de ton navigateur, "
    "jamais dans le chat."
)


class TestServers:
    def test_configuring_a_server_names_it_and_says_where_its_secrets_go(self) -> None:
        spec = card(
            recorded(
                "personal_mcp.configuration",
                {"after.personal_mcp_configuration.creating": False},
            )
        )
        assert head(spec) == ("Configurer un serveur MCP personnel", PLUG, Icons.EXTENSION)
        assert facts(spec) == [("Serveur", "existing"), ("Adresse", "example.org")]
        assert warned(spec) == [PRIVATE_FORM]

    def test_configuring_a_new_server_says_only_where_its_secrets_go(self) -> None:
        spec = card(
            recorded(
                "personal_mcp.configuration", {"after.personal_mcp_configuration.creating": True}
            )
        )
        assert facts(spec) == []
        assert warned(spec) == [PRIVATE_FORM]

    def test_a_connection_test_says_the_server_is_reached_and_what_it_may_cost(self) -> None:
        spec = card(
            recorded(
                "personal_mcp.connection.test", {"before.personal_mcp_connection.tool_count": 1}
            )
        )
        assert facts(spec) == [
            ("Serveur", "repositories"),
            ("Adresse", "example.org"),
            ("Outils", "1"),
        ]
        assert warned(spec) == [
            "Le serveur est contacté pour redécouvrir ses outils.",
            "Découvrir ses outils peut compter dans ton usage.",
        ]

    def test_a_removal_keeps_the_remote_service(self) -> None:
        spec = card(recorded("personal_mcp.delete"))
        assert head(spec) == (
            "Supprimer un serveur MCP personnel",
            f"{REMOVED}{PLUG}",
            Icons.DELETE,
        )
        assert facts(spec) == [("Serveur", "selected-server"), ("Adresse", "example.com")]
        assert warned(spec) == ["Le service distant n’est pas supprimé."]

    def test_a_new_description_shows_the_one_it_replaces(self) -> None:
        spec = card(
            recorded(
                "personal_mcp.description.regenerate",
                {"before.personal_mcp_description.domain_description": "Previous description"},
            )
        )
        assert facts(spec) == [
            ("Serveur", "repositories"),
            ("Adresse", "example.com"),
            ("Outils", "1"),
            ("Description actuelle", "Previous description"),
        ]
        assert warned(spec) == [
            "La description actuelle est remplacée.",
            "La rédaction compte dans ton usage.",
        ]


class TestAuthorization:
    def test_a_disconnection_reads_the_state_old_then_new(self) -> None:
        spec = card(recorded("personal_mcp.oauth.disconnect"))
        assert head(spec)[1:] == (f"{CHANGED}{PLUG}", Icons.EDIT)
        assert facts(spec) == [
            ("Serveur", "calendar"),
            ("Adresse", "example.org"),
            ("État", "Connecté → Auth requise"),
        ]
        assert warned(spec) == ["L’autorisation chez le fournisseur n’est pas révoquée."]

    def test_an_authorization_says_it_finishes_in_the_browser(self) -> None:
        spec = card(recorded("personal_mcp.oauth_authorize"))
        assert facts(spec) == [("Serveur", "OAuth server"), ("Adresse", "example.org")]
        assert warned(spec) == [
            "La page du fournisseur s’ouvre : tu termines dans ce navigateur, sans code dans le chat."
        ]


class TestSettings:
    def test_a_rename_reads_old_then_new(self) -> None:
        spec = card(
            recorded(
                "personal_mcp.settings.update", {"after.personal_mcp_settings.name": "Notes 2"}
            )
        )
        assert facts(spec) == [("Serveur", "Notes → Notes 2")]

    def test_asking_before_every_tool_reads_from_the_strategy_it_followed(self) -> None:
        spec = card(
            recorded(
                "personal_mcp.settings.update", {"after.personal_mcp_settings.hitl_required": True}
            )
        )
        # The tools to always ask about stand on the « after » side alone, as the change.
        assert dict(facts(spec))["Toujours demander pour"] == "read_note"
        assert dict(facts(spec))["Confirmation avant ses outils"] == (
            "Comme ma stratégie → Toujours demander"
        )

    def test_handing_a_server_to_an_agent_says_who_drives_it(self) -> None:
        spec = card(
            recorded(
                "personal_mcp.settings.update",
                {
                    "before.personal_mcp_settings.iterative_mode": False,
                    "after.personal_mcp_settings.iterative_mode": True,
                },
            )
        )
        agent = (
            "Agent en Pipeline, outils directs en ReAct"
            if settings.react_mcp_expand_iterative_enabled
            else "Un agent dédié dans les deux modes"
        )
        assert dict(facts(spec))["Qui pilote ce serveur"] == (
            f"LIA utilise ses outils directement → {agent}"
        )

    def test_a_longer_wait_reads_in_seconds(self) -> None:
        spec = card(
            recorded(
                "personal_mcp.settings.update", {"after.personal_mcp_settings.timeout_seconds": 60}
            )
        )
        assert dict(facts(spec))["Délai d’attente"] == "30 s → 60 s"

    @pytest.mark.parametrize(
        ("enabled", "warning"), [(False, ["Sa session est déconnectée."]), (True, [])]
    )
    def test_switching_a_server_says_what_follows(self, enabled: bool, warning: list[str]) -> None:
        spec = card(
            recorded("personal_mcp.state.update", {"after.personal_mcp_state.is_enabled": enabled})
        )
        before, after = ("Activé", "Désactivé") if not enabled else ("Désactivé", "Activé")
        assert facts(spec) == [
            ("Serveur", "my-server"),
            ("Adresse", "example.com"),
            ("État", f"{before} → {after}"),
        ]
        assert warned(spec) == warning

    def test_a_shared_server_switched_for_one_account(self) -> None:
        spec = card(
            recorded(
                "shared_mcp_preferences.update",
                {"after.shared_mcp_server.enabled_for_user": False},
            )
        )
        assert facts(spec) == [
            ("Serveur", "Shared"),
            ("Outils", "1"),
            ("Pour ton compte", "Activé → Désactivé"),
        ]

    def test_a_shared_server_asked_as_it_stands_says_its_state(self) -> None:
        """Asked « enabled » while it already is: silence would read as agreement."""
        spec = card(
            recorded(
                "shared_mcp_preferences.update",
                {
                    "before.shared_mcp_server.enabled_for_user": True,
                    "intent.shared_mcp_server.enabled_for_user": True,
                },
            )
        )
        assert dict(facts(spec))["Pour ton compte"] == "Activé"

    def test_a_server_switched_on_reads_old_then_new(self) -> None:
        spec = card(
            recorded("personal_mcp.state.update", {"after.personal_mcp_state.is_enabled": True})
        )
        assert dict(facts(spec))["État"] == "Désactivé → Activé"


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("operation", OPERATIONS)
def test_every_language_draws_the_card_in_its_own_words(language: Language, operation: str) -> None:
    spec = card(recorded(operation), language)
    assert spec.title == APPLICATION_CARD_TITLES[language][operation]
    assert len(spec.lines) >= 2 and speaks_its_language(spec)
