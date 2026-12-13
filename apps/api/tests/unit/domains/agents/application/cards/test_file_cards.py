"""The cards of the file operations: the gallery, kept answers, the account export, e-mail.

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
    deletion_of_untitled_images,
    export_ready_to_download,
    image_shared_in_a_conversation,
)
from tests.unit.domains.agents.application.cards.drafts import (
    SOMETHING,
    recorded,
    reshaped,
    with_values,
)
from tests.unit.domains.agents.application.cards.reading import (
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

PICTURE = "\N{FRAME WITH PICTURE}\N{VARIATION SELECTOR-16}"
BOOKMARK = "\N{BOOKMARK}"
PACKAGE = "\N{PACKAGE}"
ENVELOPE = "\N{ENVELOPE}\N{VARIATION SELECTOR-16}"
OPERATIONS = (
    "generated_asset.download",
    "generated_assets.delete",
    "generated_assets.retention.update",
    "saved_answer.keep",
    "saved_answer.delete",
    "saved_answer.download",
    "account_export.request",
    "account_export.download",
    "email_share.send",
)
DOWNLOAD = "Le téléchargement démarre dans ton navigateur après confirmation."
PERSONAL = "L’archive contient tes données personnelles."
SURVIVES = "La copie, entière, reste même si la conversation est supprimée."
CUT = "Seul le début est montré ici."
WHOLE_FILE = "Le fichier contient la réponse entière."


class TestGallery:
    def test_a_download_names_the_file_by_its_title_and_kind(self) -> None:
        spec = card(
            recorded("generated_asset.download", {"after.asset_to_download.expires_at": None})
        )
        assert head(spec) == ("Télécharger un fichier généré", PICTURE, Icons.IMAGE)
        assert facts(spec) == [
            ("Titre", "<script>Literal</script>"),
            ("Type", "Image générée"),
            ("Taille", "3B"),
        ]
        assert warned(spec) == [DOWNLOAD]

    def test_a_file_that_expires_says_when(self) -> None:
        spec = card(
            recorded("generated_asset.download", {"after.asset_to_download.expires_at": SOMETHING})
        )
        assert [label for label, _words in facts(spec)] == ["Type", "Taille", "Expire le"]

    def test_an_image_a_connection_shared_names_who_and_hides_its_conversation(self) -> None:
        spec = card(image_shared_in_a_conversation("Sam"))
        assert not unavailable(spec)
        assert facts(spec)[-1] == ("Partagé par", "Sam")

    def test_a_deletion_names_each_file_by_its_title_or_its_kind(self) -> None:
        spec = card(recorded("generated_assets.delete"))
        assert head(spec) == ("Supprimer des fichiers générés", f"{REMOVED}{PICTURE}", Icons.DELETE)
        assert facts(spec) == [("Fichiers", "<script>Literal</script>")]
        assert warned(spec) == []

    def test_files_with_one_name_are_counted_not_repeated(self) -> None:
        spec = card(deletion_of_untitled_images(3))
        assert not unavailable(spec)
        assert facts(spec) == [("Fichiers", "Image générée (3)")]

    def test_files_are_enumerated_as_the_reader_s_language_does(self) -> None:
        spec = card(deletion_of_untitled_images(1, titled=("Coucher de soleil",)), "zh-CN")
        assert facts(spec)[0][1] == "Coucher de soleil、生成的图片"

    def test_releasing_says_when_the_files_will_expire(self) -> None:
        spec = card(
            recorded("generated_assets.retention.update", {"after.asset_retention.kept": False})
        )
        assert facts(spec) == [
            ("Fichiers", "<script>Literal</script>"),
            ("Conservation", "Ne plus conserver"),
            ("Échéance", "dans 48 h"),
        ]

    def test_keeping_names_an_untitled_file_by_its_kind(self) -> None:
        spec = card(
            recorded("generated_assets.retention.update", {"after.asset_retention.kept": True})
        )
        assert facts(spec) == [
            ("Fichiers", "Image générée"),
            ("Conservation", "Conserver"),
        ]


class TestKeptAnswers:
    def test_keeping_an_answer_says_what_is_copied_and_that_the_copy_stays(self) -> None:
        answer = "La salle est **réservée**."
        content = with_values(
            recorded(
                "saved_answer.keep",
                {"before.saved_answer_to_keep.request_preview": "Actual request"},
            ),
            "saved_answer_to_keep",
            {"answer_preview": answer, "answer_chars": len(answer)},
            sides=("before", "after", "intent"),
        )
        spec = card(content)
        assert head(spec) == ("Garder une réponse", BOOKMARK, Icons.STAR)
        said = facts(spec)
        # LIA's Markdown reads as its words, as the chat shows them.
        assert said[:2] == [("Demande", "Actual request"), ("Réponse", "La salle est réservée.")]
        assert said[2][0] == "Répondu le"
        # Shown whole: no cut to state.
        assert warned(spec) == [SURVIVES, "Son indexation compte dans ton usage."]

    def test_a_preview_shorter_than_its_answer_says_it_is_only_the_beginning(self) -> None:
        """A cut is stated (ADR-185): 300 characters of a long answer are not the answer."""
        long_answer = recorded(
            "saved_answer.keep", {"before.saved_answer_to_keep.request_preview": "Actual request"}
        )
        assert warned(card(long_answer)) == [
            CUT,
            SURVIVES,
            "Son indexation compte dans ton usage.",
        ]

    def test_an_answer_with_no_words_left_draws_no_empty_row(self) -> None:
        """Markup alone (a script the chat never shows) leaves nothing to read: no row."""
        spec = card(
            recorded(
                "saved_answer.keep",
                {"before.saved_answer_to_keep.answer_preview": "<script>literal</script>"},
            )
        )
        assert "Réponse" not in dict(facts(spec))

    def test_an_answer_already_kept_says_nothing_changes_and_costs_nothing(self) -> None:
        again = recorded(
            "saved_answer.keep", {"before.saved_answer_to_keep.existing_id": SOMETHING}
        )
        assert warned(card(again)) == [
            "Cette réponse est déjà gardée : rien ne change.",
            CUT,
            SURVIVES,
        ]

    def test_deleting_a_kept_answer_leaves_the_conversation_as_it_was(self) -> None:
        spec = card(
            recorded(
                "saved_answer.delete",
                {"before.saved_answer_to_delete.request_preview": "Réserve la salle"},
            )
        )
        assert head(spec)[2] == Icons.DELETE
        assert facts(spec)[:2] == [("Demande", "Réserve la salle"), ("Réponse", "Réservé")]
        assert warned(spec) == ["La réponse d’origine reste dans la conversation."]

    def test_deleting_a_long_answer_says_only_its_beginning_is_shown(self) -> None:
        long_answer = recorded(
            "saved_answer.delete", {"before.saved_answer_to_delete.answer_chars": 100000}
        )
        assert warned(card(long_answer))[0] == CUT

    def test_a_download_names_the_file_its_size_and_that_it_holds_everything(self) -> None:
        spec = card(recorded("saved_answer.download"))
        assert facts(spec)[-2:] == [("Fichier", "lia-answer.md"), ("Taille", "195.3KB")]
        assert warned(spec) == [WHOLE_FILE, DOWNLOAD]


class TestAccountExport:
    def test_a_request_says_what_follows_without_a_row(self) -> None:
        spec = card(recorded("account_export.request"))
        assert head(spec) == ("Demander l’export de tes données", PACKAGE, Icons.PACKAGE)
        assert facts(spec) == []
        assert warned(spec) == [
            "Tu devras confirmer ton identité.",
            "L’archive se prépare en arrière-plan ; tu la téléchargeras depuis les réglages.",
            PERSONAL,
        ]

    def test_a_request_the_executor_would_refuse_is_unavailable(self) -> None:
        content = reshaped(recorded("account_export.request"), {"before.account_export": True})
        assert unavailable(card(content))

    def test_a_download_says_when_how_large_and_until_when(self) -> None:
        spec = card(export_ready_to_download())
        assert [label for label, _words in facts(spec)] == [
            "Demandé le",
            "Taille",
            "Disponible jusqu’au",
        ]
        assert facts(spec)[1] == ("Taille", "4.0KB")
        assert warned(spec) == [PERSONAL, DOWNLOAD]

    def test_an_approval_that_would_outlive_its_archive_is_unavailable(self) -> None:
        content = {**export_ready_to_download(), "expires_at": "2100-01-01T00:00:00Z"}
        assert unavailable(card(content))

    def test_a_download_of_an_archive_already_there_is_unavailable(self) -> None:
        content = reshaped(recorded("account_export.download"), {"before.archive_to_download": {}})
        assert unavailable(card(content))


class TestEmailShare:
    def test_a_send_says_to_whom_how_what_and_with_which_file(self) -> None:
        spec = card(
            recorded(
                "email_share.send", {"before.email_to_send.request.message": "Literal message"}
            )
        )
        assert head(spec) == ("Envoyer un fichier par e-mail", ENVELOPE, Icons.EMAIL)
        assert facts(spec) == [
            ("À", "owner@example.test"),
            ("Envoi par", "Le relais de LIA"),
            ("Objet", "Actual subject"),
            ("Message", "Literal message"),
            ("Pièce jointe", "lia-answer.md"),
            ("Taille", "195.3KB"),
        ]
        # The answer it carries is sent whole, whatever its preview shows.
        assert warned(spec) == [WHOLE_FILE]

    def test_the_answer_sent_reads_as_its_words(self) -> None:
        content = recorded(
            "email_share.send", {"before.email_to_send.answer_preview": "**Réservé**"}
        )
        assert dict(facts(card(content)))["Réponse"] == "Réservé"

    def test_a_generated_file_is_named_as_it_will_be_sent(self) -> None:
        content = recorded("email_share.send", {"before.email_to_send.content_type": "image/png"})
        attachment = dict(facts(card(content)))["Pièce jointe"]
        assert attachment.startswith("generated_") and attachment.endswith(".png")
        # A file that carries no answer says nothing of one.
        assert warned(card(content)) == []

    def test_a_send_through_the_mailbox_says_so(self) -> None:
        content = with_values(
            recorded("email_share.send"),
            "email_to_send",
            {"route": "mailbox"},
            sides=("before", "after", "intent"),
        )
        assert dict(facts(card(content)))["Envoi par"] == "Ta boîte mail"


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("operation", OPERATIONS)
def test_every_language_draws_the_card_in_its_own_words(language: Language, operation: str) -> None:
    spec = card(recorded(operation), language)
    assert spec.title == APPLICATION_CARD_TITLES[language][operation]
    assert len(spec.lines) >= 2 and speaks_its_language(spec)
