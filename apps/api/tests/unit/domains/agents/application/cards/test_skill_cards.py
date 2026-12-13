"""The cards of the skill and plugin operations: imports, the library, settings, removals.

Each case takes a real draft of the recorded corpus (built through the
production preparation) and reads the card the chat draws.
"""

from __future__ import annotations

import pytest

from src.core.i18n import Language
from src.core.i18n_application_cards import APPLICATION_CARD_TITLES
from src.core.i18n_drafts import get_draft_preview_labels
from src.domains.agents.application.cards.model import CardContext
from src.domains.agents.application.cards.views_skills import servers
from src.domains.agents.display.icons import Icons
from src.domains.agents.drafts.dates import draft_datetime_formatter
from tests.unit.domains.agents.application.cards.drafts import SOMETHING, recorded, with_values
from tests.unit.domains.agents.application.cards.reading import (
    CHANGED,
    LANGUAGES,
    REMOVED,
    card,
    facts,
    head,
    speaks_its_language,
    unavailable,
    warned,
)

pytestmark = pytest.mark.unit

PUZZLE = "\N{JIGSAW PUZZLE PIECE}"
OPERATIONS = (
    "plugin.delete",
    "plugin_file.upload",
    "plugin_url.import",
    "skill_file.upload",
    "skill_library.install",
    "skill_library.update",
    "skill_settings.delete",
    "skill_settings.download",
    "skill_settings.restore_previous",
    "skill_settings.update",
    "skill_url.import",
)
PERMANENT = "Cette suppression est définitive."
PICK_FILE = "Tu choisiras le fichier dans ton navigateur, puis tu confirmeras son envoi."
COMPONENTS = "Les composants absents de la nouvelle version seront retirés."
REPLACED_WHOLE = "Elle est remplacée entièrement, ressources comprises."
FR = CardContext(
    labels=get_draft_preview_labels("fr"),
    format_dt=draft_datetime_formatter("Europe/Paris", "fr"),
    language="fr",
    timezone="Europe/Paris",
)


def _with_servers(servers: list[dict[str, object]]) -> dict[str, object]:
    """A real link import whose package holds these MCP servers — as the command states them."""
    return with_values(
        recorded("plugin_url.import"),
        "plugin_url_import.package",
        {"servers": servers},
        sides=("intent", "after"),
    )


def _server(key: str | None, host: str | None, *issues: str) -> dict[str, object]:
    """One MCP server of a package, as its preview states it."""
    return {
        "key": key,
        "status": "unsupported_transport" if issues else "supported",
        "transport": "stdio" if issues else "http",
        "host": host,
        "has_headers": False,
        "issues": list(issues),
    }


class TestPlugins:
    def test_a_removal_names_what_goes_with_the_plugin(self) -> None:
        spec = card(
            recorded("plugin.delete", {"before.plugin_to_delete.plugin.name": "approved-plugin"})
        )
        assert head(spec) == ("Supprimer un plugin", f"{REMOVED}{PUZZLE}", Icons.DELETE)
        assert facts(spec) == [
            ("Plugin", "approved-plugin"),
            ("Compétences", "approved-skill"),
            ("Serveurs MCP", "approved-api"),
        ]
        assert warned(spec) == [
            PERMANENT,
            "Ses compétences et serveurs MCP sont supprimés avec lui.",
        ]

    def test_a_plugin_alone_says_nothing_of_components(self) -> None:
        alone = recorded(
            "plugin.delete", {"before.plugin_to_delete.plugin.name": "confirmed-plugin"}
        )
        assert warned(card(alone)) == [PERMANENT]

    def test_a_file_import_says_how_large_and_what_it_replaces(self) -> None:
        replacing = recorded(
            "plugin_file.upload", {"after.plugin_file_upload.previous.name": "native-plugin"}
        )
        spec = card(replacing)
        assert head(spec) == ("Importer un plugin depuis un fichier", PUZZLE, Icons.EXTENSION)
        assert facts(spec) == [("Remplace", "native-plugin"), ("Taille maximale", "512.0KB")]
        assert warned(spec) == [PICK_FILE, COMPONENTS]

    def test_a_new_plugin_from_a_file_replaces_nothing(self) -> None:
        new = recorded(
            "plugin_file.upload", {"after.plugin_file_upload.request.replace_plugin_id": None}
        )
        assert facts(card(new)) == [("Taille maximale", "512.0KB")]
        assert warned(card(new)) == [PICK_FILE]

    def test_a_link_import_names_the_package_its_source_and_its_components(self) -> None:
        spec = card(
            recorded(
                "plugin_url.import", {"after.plugin_url_import.package.skill_names": ["my-skill"]}
            )
        )
        said = dict(facts(spec))
        assert said["Plugin"] == "native-plugin" and said["Version"] == "2.0"
        assert said["Adresse"].startswith("https://source.example/")
        assert said["Compétences"] == "my-skill"

    def test_a_link_import_names_its_servers_by_key_and_host_and_what_it_replaces(self) -> None:
        with_server = recorded(
            "plugin_url.import",
            {"after.plugin_url_import.request.url": "https://source.example/plugin.zip"},
        )
        spec = card(with_server)
        said = dict(facts(spec))
        assert said["Serveurs MCP"] == "api (new.example)"
        assert said["Remplace"] == "native-plugin"
        assert warned(spec) == [COMPONENTS]

    def test_a_server_the_import_cannot_keep_says_why_in_the_screen_s_words(self) -> None:
        """A valid mcp.json leaves each server's issues on the server, not in the warnings."""
        servers = [
            _server("api", "new.example"),
            _server("local", None, "server_transport_unsupported"),
        ]
        refused = _with_servers(servers)
        assert dict(facts(card(refused)))["Serveurs MCP"] == (
            "api (new.example), local — Transport non pris en charge par LIA (stdio/sse)"
        )

    def test_a_server_the_command_does_not_hold_leaves_the_card_unavailable(self) -> None:
        """The package's preview is the command's: a server it does not state is refused."""
        assert unavailable(card(_with_servers([_server(None, None)])))

    @pytest.mark.parametrize(
        "listed", [[_server(None, "x.example")], [_server("api", None)] + ["api"], "api"]
    )
    def test_servers_of_no_known_shape_are_refused(self, listed: object) -> None:
        """Never « None (x.example) »: a server is named by its key, or the card is unavailable."""
        with pytest.raises(ValueError):
            servers(listed, FR)

    def test_a_link_import_names_the_package_s_warnings_in_the_screen_s_words(self) -> None:
        warned_package = recorded(
            "plugin_url.import",
            {"after.plugin_url_import.package.warnings": ["mcp_schema_unsupported"]},
        )
        assert dict(facts(card(warned_package)))["Avertissements"] == (
            "Version de spécification mcp.json non prise en charge"
        )


class TestSkills:
    def test_a_file_import_says_how_large_and_what_it_replaces(self) -> None:
        replacing = recorded(
            "skill_file.upload", {"after.skill_file_upload.previous.name": "owned"}
        )
        spec = card(replacing)
        assert facts(spec) == [("Remplace", "owned"), ("Taille maximale", "100.0KB")]
        # A skill is replaced whole: no « components » of a plugin's.
        assert warned(spec) == [PICK_FILE, REPLACED_WHOLE]

    def test_a_library_install_names_the_skill_its_source_and_its_files(self) -> None:
        spec = card(
            recorded(
                "skill_library.install",
                {"after.skill_library_import.preview.preview.has_scripts": True},
            )
        )
        assert head(spec) == (
            "Installer une compétence depuis la bibliothèque",
            PUZZLE,
            Icons.EXTENSION,
        )
        said = dict(facts(spec))
        assert said["Compétence"] == "pdf"
        assert said["Source"] == "acme/skills"
        assert said["Ajoutés"] == "SKILL.md, scripts/run.py"
        assert warned(spec) == ["Ses scripts s’exécutent dans le bac à sable."]

    def test_a_library_update_names_what_changes(self) -> None:
        spec = card(
            recorded(
                "skill_library.update",
                {"after.skill_library_import.preview.changes.modified": ["SKILL.md"]},
            )
        )
        said = dict(facts(spec))
        assert said["Compétence"] == "pdf" and said["Modifiés"] == "SKILL.md"
        assert "Ajoutés" not in said and "Retirés" not in said

    def test_a_removal_names_the_skill(self) -> None:
        spec = card(
            recorded("skill_settings.delete", {"before.skill_to_delete.skill.name": "delete-card"})
        )
        assert head(spec)[2] == Icons.DELETE
        assert facts(spec) == [
            ("Compétence", "delete-card"),
            ("Description", "delete-card for tests"),
        ]
        assert warned(spec) == [PERMANENT]

    def test_a_download_names_the_file_and_its_size(self) -> None:
        spec = card(recorded("skill_settings.download"))
        assert facts(spec) == [
            ("Compétence", "download-card"),
            ("Fichier", "download-card.zip"),
            ("Taille", "187B"),
        ]

    def test_restoring_says_the_current_version_is_kept_aside(self) -> None:
        spec = card(recorded("skill_settings.restore_previous"))
        said = dict(facts(spec))
        assert said["Compétence"] == "notes" and "Version précédente du" in said
        assert warned(spec) == [
            "La version actuelle est mise de côté : tu pourras y revenir de la même façon."
        ]

    def test_switching_a_skill_off_for_oneself(self) -> None:
        spec = card(
            recorded(
                "skill_settings.update",
                {"after.skill_personal_state.enabled_for_user": False},
            )
        )
        assert head(spec)[1:] == (f"{CHANGED}{PUZZLE}", Icons.EDIT)
        assert facts(spec) == [
            ("Compétence", "native-card"),
            ("Pour ton compte", "Activé → Désactivé"),
        ]

    def test_a_link_import_names_the_skill_and_where_it_comes_from(self) -> None:
        spec = card(recorded("skill_url.import", {"after.skill_url_import.previous": SOMETHING}))
        said = dict(facts(spec))
        assert said["Compétence"] == "url-card" and said["Remplace"] == "url-card"
        assert said["Adresse"].startswith("https://public.example/")
        assert warned(spec) == [REPLACED_WHOLE]


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("operation", OPERATIONS)
def test_every_language_draws_the_card_in_its_own_words(language: Language, operation: str) -> None:
    spec = card(recorded(operation), language)
    assert spec.title == APPLICATION_CARD_TITLES[language][operation]
    assert len(spec.lines) >= 2 and speaks_its_language(spec)
