"""The cards of the Workboard's operations: a ticket created, changed, commented on, deleted.

Each case takes a real draft — recorded through the production preparation, or
built through its schemas when no test records one (``corpus_tickets``) — and
reads the card the chat draws, in the words and the order of the ticket's form.
"""

from __future__ import annotations

import pytest

from src.core.i18n import Language
from src.core.i18n_application_cards import APPLICATION_CARD_TITLES
from src.domains.agents.display.icons import Icons
from src.domains.workboard.answers import Answer
from tests.unit.domains.agents.application.cards.corpus_tickets import (
    TITLE,
    answered,
    back_to_work,
    created_in_a_lane,
    created_with_every_field,
    filed,
    filed_in_a_lane,
    followed,
    handed_back,
    handed_to_lia,
    handed_to_peer,
    left_unanswered,
    reworded,
    run_now,
    taken_out_of_a_lane,
    tickets_deleted,
)
from tests.unit.domains.agents.application.cards.drafts import SOMETHING, recorded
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

CLIPBOARD = "\N{CLIPBOARD}"
START_WORDS = "jeudi 15 janvier 2099 à 04:03"
DUE_WORDS = "mardi 20 janvier 2099 à 04:00"
PREVIEW_WORDS = (
    "• Destinataire : artisan@example.test\n• Objet : Devis peinture\n\n"
    "Message\n\nBonjour, pouvez-vous passer jeudi ?"
)
LIA_MAY_RUN = (
    "LIA pourra exécuter ce ticket en suivant ce qui y est écrit ; "
    "chaque exécution compte dans ton usage."
)
LIA_RESUMES = "LIA reprend le ticket ; chaque exécution compte dans ton usage."
ADMINISTRATORS_READ = "Les administrateurs de l’instance liront ce ticket."
_CREATE = "workboard_ticket.create"
OPERATIONS = (
    _CREATE,
    "workboard_ticket.update",
    "workboard_ticket.comment",
    "workboard_ticket.delete",
)


class TestCreation:
    def test_every_field_of_the_form_is_said_in_its_order(self) -> None:
        spec = card(created_with_every_field())
        assert head(spec) == ("Créer un ticket", CLIPBOARD, Icons.TASK)
        assert facts(spec) == [
            ("Titre", TITLE),
            ("Description", "Protéger le sol puis passer deux couches."),
            ("Terminé quand…", "Les murs sont repeints\nLe sol est propre"),
            ("Clore le ticket quand tous les points sont tenus", "Oui"),
            ("Priorité", "Élevée"),
            ("Catégorie", "Maison"),
            ("Colonne", "À faire"),
            ("Détenu par", "LIA"),
            ("Début", START_WORDS),
            ("Échéance", DUE_WORDS),
            ("Mode d’exécution", "Mode Pipeline"),
            ("Notifier l’avancement dans le chat", "Oui"),
        ]
        assert warned(spec) == [LIA_MAY_RUN]

    def test_a_ticket_the_person_keeps_says_no_mode_and_no_cost(self) -> None:
        spec = card(recorded(_CREATE))
        assert facts(spec) == [
            ("Titre", "Paint the hall"),
            ("Priorité", "Moyenne"),
            ("Catégorie", "<b>Home</b>"),
            ("Colonne", "À faire"),
            ("Détenu par", "Moi"),
        ]
        assert warned(spec) == []

    def test_a_ticket_filed_in_a_lane_says_its_lane_its_holder_and_who_reads_it(self) -> None:
        """A lane is no category of the account: it is said under its own word,
        and what no row shows is said — every administrator reads the ticket."""
        spec = card(created_in_a_lane())
        assert facts(spec) == [
            ("Titre", TITLE),
            ("Priorité", "Moyenne"),
            ("Couloir", "Bugs"),
            ("Colonne", "À faire"),
            ("Détenu par", "L'administration"),
            ("Notifier l’avancement dans le chat", "Oui"),
        ]
        assert warned(spec) == [ADMINISTRATORS_READ]

    def test_a_peer_is_named_and_a_step_names_its_parent_and_its_order(self) -> None:
        held = dict(facts(card(recorded(_CREATE, {"after.workboard_create.holder_name": "Alice"}))))
        step = dict(
            facts(card(recorded(_CREATE, {"after.workboard_create.parent_title": SOMETHING})))
        )
        ordered = dict(facts(card(recorded(_CREATE, {"after.workboard_create.owned_count": 2}))))
        assert held["Détenu par"] == "Alice"
        assert step["Ticket parent"] == "Parent"
        assert ordered["Vient après"] == "<b>Write</b> the report, Review the report"


class TestUpdate:
    def test_words_dates_and_mode_read_old_then_new(self) -> None:
        spec = card(reworded())
        assert head(spec) == ("Modifier un ticket", f"{CHANGED}{CLIPBOARD}", Icons.EDIT)
        assert facts(spec) == [
            ("Titre", f"{TITLE} → Repeindre le couloir"),
            ("Description", "rien → Deux couches."),
            ("Terminé quand…", "rien → Les murs sont repeints"),
            ("Clore le ticket quand tous les points sont tenus", "Non → Oui"),
            ("Priorité", "Moyenne → Élevée"),
            ("Début", f"rien → {START_WORDS}"),
            ("Échéance", f"rien → {DUE_WORDS}"),
            ("Mode d’exécution", "Mode ReAct → Mode Pipeline"),
        ]
        assert warned(spec) == []

    def test_handing_it_to_lia_says_what_lia_may_now_spend(self) -> None:
        spec = card(handed_to_lia())
        assert facts(spec) == [("Titre", TITLE), ("Détenu par", "Moi → LIA")]
        assert warned(spec) == [LIA_MAY_RUN]

    def test_handing_it_to_a_peer_names_them_and_says_they_are_told(self) -> None:
        spec = card(handed_to_peer())
        assert facts(spec) == [("Titre", TITLE), ("Détenu par", "Moi → Alice")]
        assert warned(spec) == ["La personne à qui tu le confies en est prévenue."]

    def test_a_holder_the_reader_cannot_name_is_somebody_else(self) -> None:
        # The former holder's subscription ends with the handover: the reader's own stands.
        spec = card(handed_to_peer(from_somebody=True))
        assert facts(spec) == [("Titre", TITLE), ("Détenu par", "Quelqu'un d'autre → Alice")]

    def test_a_holder_handing_it_back_reads_it_from_their_side(self) -> None:
        spec = card(handed_back())
        assert facts(spec) == [
            ("Titre", TITLE),
            ("Détenu par", "Moi → La personne qui l’a créé"),
            ("Notifier l’avancement dans le chat", "Oui → Non"),
        ]
        assert warned(spec) == []

    def test_a_column_change_says_the_column_not_the_bookkeeping(self) -> None:
        spec = card(back_to_work())
        assert facts(spec) == [("Titre", TITLE), ("Colonne", "En validation → À faire")]

    def test_running_it_now_says_the_run_and_the_start_it_clears(self) -> None:
        spec = card(run_now())
        assert facts(spec) == [
            ("Titre", TITLE),
            ("Colonne", "En attente → À faire"),
            ("Début", f"{START_WORDS} → rien"),
        ]
        assert warned(spec) == [
            "LIA lance ce ticket sans attendre ; l’exécution compte dans ton usage."
        ]

    @pytest.mark.parametrize(
        ("taken_out", "said"), [(False, "Maison"), (True, "À catégoriser")], ids=["filed", "out"]
    )
    def test_its_lane_is_named_as_the_request_files_it(self, taken_out: bool, said: str) -> None:
        spec = card(filed(taken_out=taken_out))
        assert facts(spec) == [("Titre", TITLE), ("Catégorie", said)]

    def test_filing_it_in_a_lane_hands_it_to_the_administration(self) -> None:
        spec = card(filed_in_a_lane())
        assert facts(spec) == [
            ("Titre", TITLE),
            ("Couloir", "Idées"),
            ("Détenu par", "Moi → L'administration"),
            ("Notifier l’avancement dans le chat", "Non → Oui"),
        ]
        assert warned(spec) == [ADMINISTRATORS_READ]

    def test_taking_it_out_of_a_lane_gives_it_back_to_its_owner(self) -> None:
        """Nothing is promised of readers any more: the ticket is the owner's alone."""
        spec = card(taken_out_of_a_lane())
        assert facts(spec) == [
            ("Titre", TITLE),
            ("Catégorie", "À catégoriser"),
            ("Détenu par", "L'administration → Moi"),
        ]
        assert warned(spec) == []

    def test_following_it_is_the_reader_s_own_switch(self) -> None:
        spec = card(followed())
        assert facts(spec) == [
            ("Titre", TITLE),
            ("Notifier l’avancement dans le chat", "Non → Oui"),
        ]

    def test_the_order_reads_the_titles_it_comes_after(self) -> None:
        spec = card(recorded("workboard_ticket.update"))
        assert facts(spec) == [
            ("Titre", "Send the report"),
            ("Vient après", "<i>Write</i> the report → Review the report"),
        ]

    @pytest.mark.parametrize(
        ("answer", "words"),
        [
            (Answer.APPROVE, "Approuver l’action en attente"),
            (Answer.AMEND, "Modifier l’action en attente"),
        ],
        ids=["approve", "amend"],
    )
    def test_handing_a_waiting_ticket_back_to_lia_answers_its_action(
        self, answer: Answer, words: str
    ) -> None:
        spec = card(answered(answer))
        assert facts(spec) == [
            ("Titre", TITLE),
            ("Colonne", "À confirmer → À faire"),
            ("Détenu par", "Moi → LIA"),
            ("Réponse", words),
            ("Ta note, prise comme réponse", "Oui mais jeudi"),
            ("Action en attente", PREVIEW_WORDS),
        ]
        assert warned(spec) == [LIA_MAY_RUN]

    def test_leaving_a_waiting_ticket_unanswered_drops_its_action(self) -> None:
        spec = card(left_unanswered())
        assert facts(spec) == [
            ("Titre", TITLE),
            ("Colonne", "À confirmer → En cours"),
            ("Action en attente", PREVIEW_WORDS),
        ]
        assert warned(spec) == ["L’action en attente est abandonnée."]

    def test_an_action_the_change_leaves_alone_is_not_shown(self) -> None:
        spec = card(
            recorded(
                "workboard_ticket.update",
                {"before.workboard_update.pending_action_present": True},
            )
        )
        assert facts(spec) == [("Titre", "Old title → <script>New literal title</script>")]


class TestComment:
    def test_a_plain_comment_names_its_ticket_and_its_words(self) -> None:
        spec = card(recorded("workboard_ticket.comment"))
        assert head(spec) == ("Commenter un ticket", f"{CHANGED}{CLIPBOARD}", Icons.EDIT)
        assert facts(spec) == [("Ticket", "Stable target"), ("Commentaire", "Exact body")]
        assert warned(spec) == []

    @pytest.mark.parametrize(
        ("body", "answer", "column", "notes"),
        [
            ("Oui", "Approuver l’action en attente", "À confirmer → À faire", [LIA_RESUMES]),
            ("Non", "Refuser l’action en attente", "À confirmer → Terminé", []),
            (
                "Oui mais change le sujet",
                "Modifier l’action en attente",
                "À confirmer → À faire",
                [LIA_RESUMES],
            ),
        ],
        ids=["approve", "refuse", "amend"],
    )
    def test_an_answer_says_what_it_does_to_the_waiting_action(
        self, body: str, answer: str, column: str, notes: list[str]
    ) -> None:
        spec = card(recorded("workboard_ticket.comment", {"after.workboard_comment.body": body}))
        rows = facts(spec)
        assert rows[1:3] == [("Commentaire", body), ("Réponse", answer)]
        label, waiting = rows[3]
        assert label == "Action en attente"
        assert "recipient@example.test" in waiting and "**" not in waiting
        assert rows[4:] == [("Colonne", column)]
        assert warned(spec) == notes


class TestDeletion:
    def test_every_ticket_that_goes_is_named_and_a_run_is_not_promised_stopped(self) -> None:
        spec = card(
            tickets_deleted(
                "Repeindre l’entrée", "Acheter la peinture", "Protéger le sol", running=1
            )
        )
        assert head(spec) == ("Supprimer un ticket", f"{REMOVED}{CLIPBOARD}", Icons.DELETE)
        assert facts(spec) == [
            ("Tickets", "Repeindre l’entrée, Acheter la peinture, Protéger le sol"),
            ("Commentaires", "4"),
            ("Exécutions en cours", "1"),
        ]
        assert warned(spec) == [
            "Cette suppression est définitive.",
            "Une exécution déjà lancée n’est pas forcément arrêtée.",
        ]

    def test_a_waiting_action_and_its_comments_go_with_it(self) -> None:
        spec = card(recorded("workboard_ticket.delete", {"before.workboard_delete.active_runs": 1}))
        assert facts(spec) == [
            ("Tickets", "<script>Literal target</script>"),
            ("Commentaires", "2"),
            ("Actions en attente", "1"),
            ("Exécutions en cours", "1"),
        ]


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("operation", OPERATIONS)
def test_every_language_draws_the_card_in_its_own_words(language: Language, operation: str) -> None:
    spec = card(recorded(operation), language)
    assert spec.title == APPLICATION_CARD_TITLES[language][operation]
    assert len(spec.lines) >= 2 and speaks_its_language(spec)
