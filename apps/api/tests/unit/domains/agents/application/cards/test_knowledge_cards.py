"""The cards of the knowledge space operations: spaces, linked sources, documents.

Each case takes a real draft — recorded through the production preparation, or
built through the operation's own schemas (``corpus_files``) — and reads the
card the chat draws.
"""

from __future__ import annotations

import pytest

from src.core.i18n import Language
from src.core.i18n_application_cards import APPLICATION_CARD_TITLES
from src.domains.agents.display.icons import Icons
from tests.unit.domains.agents.application.cards.corpus_files import (
    archive_with_a_missing_file,
    deletion_of_a_synced_document,
    move_with_a_missing_file,
)
from tests.unit.domains.agents.application.cards.drafts import recorded, with_values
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

BOOKS = "\N{BOOKS}"
OPERATIONS = (
    "knowledge_space.create",
    "knowledge_space.update",
    "knowledge_space.delete",
    "knowledge_source.link",
    "knowledge_source.sync",
    "knowledge_source.unlink",
    "knowledge_source.delete",
    "knowledge_document.download",
    "knowledge_document.upload",
    "knowledge_documents.archive",
    "knowledge_documents.delete",
    "knowledge_documents.move",
)
PERMANENT = "Cette suppression est définitive."
DOWNLOAD = "Le téléchargement démarre dans ton navigateur après confirmation."
PAUSED = (
    "L’espace de destination est en pause : son contenu ne sert aux réponses qu’une fois réactivé."
)
FOLLOWS = (
    "Rien n’est importé maintenant : elle sera suivie d’elle-même, "
    "et ses imports compteront dans ton usage."
)


class TestSpaces:
    def test_a_new_space_says_its_name_and_purpose(self) -> None:
        asked = {"name": "Recettes", "description": "Mes fiches de cuisine"}
        # The command holds the request; both sides show it as the configuration.
        content = with_values(
            with_values(
                recorded("knowledge_space.create"),
                "space_create.configuration",
                asked,
                sides=("before", "after"),
            ),
            "space_create.request",
            asked,
            sides=("intent",),
        )
        spec = card(content)
        assert not unavailable(spec)
        assert head(spec) == ("Créer un espace de connaissances", BOOKS, Icons.FOLDER)
        assert facts(spec) == [("Nom", "Recettes"), ("Description", "Mes fiches de cuisine")]
        assert warned(spec) == []

    def test_a_change_reads_old_then_new_and_a_pause_says_what_it_keeps(self) -> None:
        paused = {
            "before.space_update.space.is_active": True,
            "after.space_update.space.is_active": False,
        }
        spec = card(recorded("knowledge_space.update", paused))
        assert head(spec) == (
            "Modifier un espace de connaissances",
            f"{CHANGED}{BOOKS}",
            Icons.EDIT,
        )
        assert facts(spec) == [
            ("Nom", "Original → <script>Literal</script>"),
            ("État", "Actif → En pause"),
            ("Favori", "Non → Oui"),
        ]
        assert warned(spec) == [
            "En pause, ses documents restent mais ne servent plus aux réponses."
        ]

    def test_a_space_already_paused_is_not_warned_of_again(self) -> None:
        still = {
            "before.space_update.space.is_active": False,
            "after.space_update.space.is_active": False,
        }
        spec = card(recorded("knowledge_space.update", still))
        assert facts(spec) == [("Nom", "Original")]
        assert warned(spec) == []

    def test_a_cleared_purpose_reads_as_nothing(self) -> None:
        cleared = {"before.space_update.space.description": "Original purpose"}
        said = dict(facts(card(recorded("knowledge_space.update", cleared))))
        assert said["Description"] == "Original purpose → rien"

    def test_a_removal_counts_what_goes_and_says_the_originals_stay(self) -> None:
        with_sources = recorded("knowledge_space.delete", {"before.space_delete.documents": 1})
        spec = card(with_sources)
        assert head(spec) == (
            "Supprimer un espace de connaissances",
            f"{REMOVED}{BOOKS}",
            Icons.DELETE,
        )
        assert facts(spec) == [
            ("Espace", "Personal corpus"),
            ("Documents", "1"),
            ("Dossiers", "Folder"),
            ("Libellés Gmail", "Label"),
        ]
        # Said once, though both kinds of source hold something; a folder may be
        # on Drive or OneDrive, so no provider is named.
        assert warned(spec) == [
            PERMANENT,
            "Les originaux des sources suivies restent où ils sont.",
        ]

    def test_a_space_with_no_source_says_nothing_of_originals(self) -> None:
        empty = recorded("knowledge_space.delete", {"before.space_delete.documents": 0})
        assert facts(card(empty)) == [("Espace", "Confirmed personal removal"), ("Documents", "0")]
        assert warned(card(empty)) == [PERMANENT]


class TestSources:
    def test_linking_says_what_is_followed_where_and_that_nothing_is_imported_now(self) -> None:
        spec = card(recorded("knowledge_source.link", {"before.source_to_link.kind": "mail"}))
        assert head(spec) == ("Lier une source à un espace de connaissances", BOOKS, Icons.FOLDER)
        assert facts(spec) == [
            ("Source", "Source"),
            ("Type", "Libellé Gmail"),
            ("Espace", "Destination"),
        ]
        assert warned(spec) == [FOLLOWS]

    def test_linking_to_a_paused_space_says_its_content_waits(self) -> None:
        paused = {"before.source_to_link.space.is_active": False}
        spec = card(recorded("knowledge_source.link", paused))
        assert facts(spec)[1:] == [("Type", "Dossier"), ("Espace", "Owned inactive space")]
        assert warned(spec) == [FOLLOWS, PAUSED]

    def test_a_sync_says_what_it_costs_and_what_it_removes(self) -> None:
        spec = card(
            recorded("knowledge_source.sync", {"before.source_to_sync.source_name": "Root"})
        )
        assert head(spec) == (
            "Synchroniser une source d’un espace de connaissances",
            BOOKS,
            Icons.FOLDER,
        )
        assert facts(spec)[1:] == [("Type", "Dossier"), ("Espace", "Destination")]
        assert warned(spec) == [
            "L’import compte dans ton usage.",
            "Ce qui a disparu de la source est retiré de l’espace.",
        ]

    def test_a_sync_into_a_paused_space_says_its_content_waits(self) -> None:
        paused = {"before.source_to_sync.space.is_active": False}
        assert warned(card(recorded("knowledge_source.sync", paused)))[-1] == PAUSED

    def test_unlinking_keeps_the_documents_it_brought(self) -> None:
        spec = card(recorded("knowledge_source.unlink", {"before.source_to_unlink.documents": 1}))
        assert head(spec)[2] == Icons.DELETE
        assert facts(spec) == [
            ("Source", "Literal folder"),
            ("Type", "Dossier"),
            ("Espace", "Destination"),
        ]
        assert warned(spec) == ["Ses documents restent dans l’espace."]

    def test_unlinking_a_source_that_brought_nothing_warns_of_nothing(self) -> None:
        empty = recorded("knowledge_source.unlink", {"before.source_to_unlink.documents": 0})
        assert warned(card(empty)) == []

    def test_deleting_a_source_with_documents_says_they_go_and_the_originals_stay(self) -> None:
        spec = card(recorded("knowledge_source.delete", {"before.source_to_delete.documents": 1}))
        assert facts(spec)[-1] == ("Documents", "1")
        assert warned(spec) == [
            "Ses documents sont supprimés de l’espace ; les originaux sont conservés."
        ]
        nothing = recorded("knowledge_source.delete", {"before.source_to_delete.documents": 0})
        assert warned(card(nothing)) == []


class TestDocuments:
    def test_a_download_names_the_file_its_space_and_its_size(self) -> None:
        spec = card(recorded("knowledge_document.download"))
        assert facts(spec) == [
            ("Fichier", "My document.txt"),
            ("Espace", "Owned source space"),
            ("Taille", "4B"),
        ]
        assert warned(spec) == [DOWNLOAD]

    def test_an_upload_says_where_how_large_and_what_follows(self) -> None:
        spec = card(
            recorded(
                "knowledge_document.upload",
                {"after.document_to_upload.space.name": "Original destination"},
            )
        )
        assert head(spec) == (
            "Ajouter un document à un espace de connaissances",
            BOOKS,
            Icons.FOLDER,
        )
        assert facts(spec) == [("Espace", "Original destination"), ("Taille maximale", "20.0MB")]
        assert warned(spec) == [
            "Tu choisiras le fichier dans ton navigateur, puis tu confirmeras son envoi.",
            "Son indexation compte dans ton usage.",
        ]

    def test_an_upload_into_a_paused_space_says_its_content_waits(self) -> None:
        paused = {"after.document_to_upload.space.is_active": False}
        assert warned(card(recorded("knowledge_document.upload", paused)))[-1] == PAUSED

    def test_an_archive_lists_its_documents(self) -> None:
        spec = card(recorded("knowledge_documents.archive"))
        assert facts(spec) == [
            ("Espace", "Owned source space"),
            ("Documents", "My document.txt"),
        ]
        assert warned(spec) == [DOWNLOAD]

    def test_an_archive_warns_of_a_file_gone_from_storage(self) -> None:
        spec = card(archive_with_a_missing_file())
        assert not unavailable(spec)
        assert warned(spec) == [
            "Certains fichiers manquent : ils figureront dans un bilan.",
            DOWNLOAD,
        ]

    def test_a_deletion_names_the_documents_that_go(self) -> None:
        spec = card(
            recorded("knowledge_documents.delete", {"before.documents_to_delete.chunks": 0})
        )
        assert head(spec)[2] == Icons.DELETE
        assert facts(spec) == [("Espace", "Selected source"), ("Documents", "Selected document")]
        assert warned(spec) == []

    @pytest.mark.parametrize("source_type", ["drive", "mail", "meeting"])
    def test_a_document_a_source_re_creates_is_said_to_come_back(self, source_type: str) -> None:
        spec = card(deletion_of_a_synced_document(source_type))
        assert not unavailable(spec)
        assert warned(spec) == [
            "Un document venu d’une source suivie ou d’une réunion peut être recréé par elle."
        ]

    def test_a_move_says_from_where_to_where(self) -> None:
        active = recorded(
            "knowledge_documents.move",
            {
                "before.documents_to_move.target.name": "Target",
                "before.documents_to_move.target.is_active": True,
            },
        )
        assert facts(card(active)) == [
            ("Documents", "Moved.txt"),
            ("Depuis", "Source"),
            ("Vers", "Target"),
        ]
        assert warned(card(active)) == []

    def test_a_move_into_a_paused_space_says_its_content_waits(self) -> None:
        paused = recorded(
            "knowledge_documents.move", {"before.documents_to_move.target.is_active": False}
        )
        assert warned(card(paused)) == [PAUSED]

    def test_a_move_warns_of_a_file_already_gone(self) -> None:
        spec = card(move_with_a_missing_file())
        assert not unavailable(spec)
        assert warned(spec)[-1] == "Certains fichiers manquent déjà : ils resteront manquants."


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("operation", OPERATIONS)
def test_every_language_draws_the_card_in_its_own_words(language: Language, operation: str) -> None:
    spec = card(recorded(operation), language)
    assert spec.title == APPLICATION_CARD_TITLES[language][operation]
    assert len(spec.lines) >= 2 and speaks_its_language(spec)
