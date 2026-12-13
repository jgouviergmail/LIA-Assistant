"""The cards of the connection operations: invitations, answers, shares, removals, blocks, images.

Each case takes a real draft of the recorded corpus (built through the
production preparation) and reads the card the chat draws.
"""

from __future__ import annotations

import pytest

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

HANDSHAKE = "\N{HANDSHAKE}"
OPERATIONS = (
    "peer_block.update",
    "peer_connection.remove",
    "peer_connection.request",
    "peer_connection.respond",
    "peer_image.share",
    "peer_share.update",
)
CALENDAR_AVAILABILITY = "Disponibilités uniquement (libre/occupé)"
NOT_SHARED = "Non partagé"
STOP_BOTH_WAYS = "Tous les partages cessent, dans les deux sens."
TICKETS_RETURN = "Les tickets partagés reviennent à leurs propriétaires."
BOTH_TOLD = "Vos deux assistants vous en informeront."


class TestInvitations:
    def test_an_invitation_names_the_person_and_its_note(self) -> None:
        spec = card(recorded("peer_connection.request", {"after.peer_request.note": "Bonjour"}))
        assert head(spec) == ("Envoyer une demande de connexion", HANDSHAKE, Icons.HANDSHAKE)
        assert facts(spec) == [("Personne", "Alice"), ("E-mail", "f…@e….com"), ("Note", "Bonjour")]
        assert warned(spec) == []

    def test_a_crossed_invitation_says_the_connection_is_accepted_at_once(self) -> None:
        crossed = recorded("peer_connection.request", {"after.peer_request.status": "accepted"})
        assert warned(card(crossed)) == [
            "Cette personne t’avait déjà envoyé une demande : la connexion est acceptée directement."
        ]

    def test_an_invitation_already_waiting_changes_nothing(self) -> None:
        waiting = recorded("peer_connection.request", {"after.peer_request.no_op": True})
        assert warned(card(waiting)) == ["Ta demande est déjà en attente : rien ne change."]

    def test_accepting_says_nothing_is_shared_yet(self) -> None:
        spec = card(recorded("peer_connection.respond", {"after.peer_response.status": "accepted"}))
        assert head(spec)[2] == Icons.HANDSHAKE
        assert dict(facts(spec))["Réponse"] == "Accepter"
        assert warned(spec) == ["Accepter ne partage ni ton calendrier ni tes tâches."]

    def test_refusing_quotes_their_message(self) -> None:
        spec = card(recorded("peer_connection.respond", {"after.peer_response.status": "declined"}))
        said = dict(facts(spec))
        assert said["Réponse"] == "Refuser" and said["Son message"] == "Incoming note"
        assert warned(spec) == []


class TestShares:
    def test_sharing_the_calendar_says_the_level_in_the_screen_s_words(self) -> None:
        spec = card(recorded("peer_share.update", {"after.peer_share.level": "availability"}))
        assert head(spec)[1:] == (f"{CHANGED}{HANDSHAKE}", Icons.EDIT)
        said = dict(facts(spec))
        assert said["Domaine partagé"] == "Calendrier"
        assert said["Niveau de partage"] == f"{NOT_SHARED} → {CALENDAR_AVAILABILITY}"
        assert warned(spec) == [
            "Son assistant pourra lire ce partage ; chaque lecture est enregistrée."
        ]

    def test_stopping_a_share_warns_of_nothing(self) -> None:
        stopped = recorded("peer_share.update", {"before.peer_share.level": "availability"})
        spec = card(stopped)
        assert dict(facts(spec))["Niveau de partage"] == f"{CALENDAR_AVAILABILITY} → {NOT_SHARED}"
        assert warned(spec) == []

    def test_sharing_tasks_reads_the_task_words(self) -> None:
        said = dict(
            facts(card(recorded("peer_share.update", {"after.peer_share.level": "titles"})))
        )
        assert said["Domaine partagé"] == "Tâches (titres uniquement, toutes les listes)"
        assert said["Niveau de partage"] == f"{NOT_SHARED} → Partagé"


class TestRemovalAndBlocks:
    def test_a_removal_lists_what_stops_both_ways(self) -> None:
        spec = card(
            recorded("peer_connection.remove", {"before.peer_removal.display_name": "Alice"})
        )
        assert head(spec) == ("Retirer une connexion", f"{REMOVED}{HANDSHAKE}", Icons.DELETE)
        assert facts(spec) == [
            ("Personne", "Alice"),
            ("E-mail", "r…@e….com"),
            ("Ce que je partage", "Calendrier — disponibilités"),
            ("Ce qu’elle/il partage avec moi", "Calendrier — disponibilités"),
        ]
        assert warned(spec) == [STOP_BOTH_WAYS, TICKETS_RETURN, BOTH_TOLD]

    def test_a_removal_with_nothing_shared_says_no_share_stops(self) -> None:
        spec = card(recorded("peer_connection.remove", {"before.peer_removal.display_name": "Bob"}))
        assert facts(spec) == [("Personne", "Bob"), ("E-mail", "r…@e….com")]
        assert warned(spec) == [TICKETS_RETURN, BOTH_TOLD]

    def test_blocking_an_accepted_connection_says_what_stops(self) -> None:
        spec = card(recorded("peer_block.update", {"before.peer_block.my_shares": [_CALENDAR]}))
        assert dict(facts(spec))["Bloqué"] == "Non → Oui"
        assert warned(spec) == [
            "Cette personne ne pourra plus te trouver ni te contacter, et n’en est pas prévenue.",
            "La connexion et ses partages cessent.",
            TICKETS_RETURN,
        ]

    def test_unblocking_restores_nothing(self) -> None:
        spec = card(recorded("peer_block.update", {"before.peer_block.blocked": True}))
        assert facts(spec) == [("Personne", "Alice"), ("Bloqué", "Oui → Non")]
        assert warned(spec) == [
            "Débloquer ne restaure rien — une nouvelle demande sera nécessaire."
        ]


class TestImages:
    def test_an_image_names_whom_what_and_the_comment(self) -> None:
        spec = card(recorded("peer_image.share"))
        assert facts(spec) == [
            ("Personne", "Alice"),
            ("E-mail", "i…@e….com"),
            ("Image", "a lighthouse at dusk"),
            ("Commentaire", "Bonjour"),
        ]
        assert warned(spec) == [
            "Une copie va dans sa galerie, avec sa propre durée de conservation."
        ]


_CALENDAR = {"domain": "calendar", "level": "availability"}


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("operation", OPERATIONS)
def test_every_language_draws_the_card_in_its_own_words(language: Language, operation: str) -> None:
    spec = card(recorded(operation), language)
    assert spec.title == APPLICATION_CARD_TITLES[language][operation]
    assert len(spec.lines) >= 2 and speaks_its_language(spec)
