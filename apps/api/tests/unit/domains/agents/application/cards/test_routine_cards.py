"""The cards of the routine operations, read as a person reads them.

Each case builds a real draft through the production schemas and factory
(``drafts.routine_*``) — a routine kept in Paris, read from New York — and
reads the card the chat draws.
"""

from __future__ import annotations

from uuid import uuid4

import pytest

from src.core.i18n import Language
from src.core.i18n_application_cards import APPLICATION_CARD_TITLES
from src.domains.agents.display.icons import Icons
from tests.unit.domains.agents.application.cards.drafts import (
    REMINDER_ZONE,
    ROUTINE_SHAPES,
    recorded,
    reshaped,
    routine_creation,
    routine_of,
    routine_removal,
    routine_run,
    routine_switch,
    routine_update,
)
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

CLOCK = "\N{ALARM CLOCK}"
NAME = ("Nom", "Veille")
#: Where it runs (ADR-378 amendment 2026-12-18): said on every creation, Main included.
IN_MAIN = ("Discussion", "Principale")
INSTRUCTION = ("Instruction pour l’assistant", "Fais-moi un point.")
#: A routine runs in ReAct unless its form says otherwise (`ScheduledActionCreate`).
DEFAULT_MODE = ("Exécution", "Mode ReAct")
ASKS_FIRST = "Demander mon accord avant d’exécuter"
SERVERS = "Serveurs MCP que cette routine confirme d’elle-même"
RUNS_COST = "Chaque exécution appelle un modèle et compte dans ton usage."
SECRET = (
    "Son secret n’est jamais montré ici : tu en tires un dans les réglages des routines, "
    "avec son adresse."
)


def _when(spec_facts: list[tuple[str, str]]) -> str:
    return dict(spec_facts)["Quand"]


class TestCreation:
    def test_a_scheduled_routine_says_when_in_the_zone_it_is_kept_in(self) -> None:
        spec = card(routine_creation(**routine_of("time")))
        assert head(spec) == ("Créer une routine", CLOCK, Icons.SCHEDULE)
        said = facts(spec)
        assert said[:2] == [NAME, INSTRUCTION] and said[-1] == DEFAULT_MODE
        assert _when(said).endswith(f"à 09:00 ({REMINDER_ZONE})")
        assert warned(spec) == [RUNS_COST]

    def test_a_routine_started_by_calls_says_so_and_where_its_secret_is(self) -> None:
        spec = card(routine_creation(**routine_of("webhook")))
        assert facts(spec) == [
            NAME,
            INSTRUCTION,
            ("Quand", "Démarrée par un appel signé à son adresse"),
            IN_MAIN,
            DEFAULT_MODE,
        ]
        assert warned(spec) == [SECRET, RUNS_COST]

    @pytest.mark.parametrize(
        ("shape", "watched"),
        [
            ("mail", [("Condition", "Un mail correspond"), ("Filtre", "facture")]),
            (
                "weather",
                [("Condition", "Changement de météo"), ("Prévision", "de la pluie, de la neige")],
            ),
            (
                "page",
                [
                    ("Condition", "Une page web change"),
                    ("Adresse de la page", "https://example.com/prix"),
                    ("Lignes contenant", "€"),
                ],
            ),
            (
                "health",
                [
                    ("Condition", "Une mesure de santé atteint un seuil"),
                    ("Seuil", "Pas du jour ≥ 8000 pas"),
                ],
            ),
            (
                "calendar",
                [
                    ("Condition", "Un événement approche"),
                    ("Filtre", "dentiste"),
                    ("Heures d’avance", "6"),
                ],
            ),
            (
                "birthday",
                [("Condition", "L'anniversaire d'un contact approche"), ("Jours d’avance", "2")],
            ),
        ],
    )
    def test_a_condition_says_what_is_watched_in_the_interfaces_words(
        self, shape: str, watched: list[tuple[str, str]]
    ) -> None:
        said = facts(card(routine_creation(**routine_of(shape))))
        assert said[:2] == [NAME, INSTRUCTION] and said[-2:] == [IN_MAIN, DEFAULT_MODE]
        assert said[3:-2] == watched
        assert _when(said).startswith("Vérifiée environ toutes les")

    def test_a_watch_with_a_last_day_says_it(self) -> None:
        assert "01/03/2099" in _when(facts(card(routine_creation(**routine_of("page")))))

    def test_an_option_is_said_only_when_it_is_on(self) -> None:
        asking = facts(card(routine_creation(**routine_of("time", requires_approval=True))))
        assert (ASKS_FIRST, "Oui") in asking
        quiet = facts(
            card(
                routine_creation(
                    **routine_of("time", notify_only_when_new=True, execution_mode="pipeline")
                )
            )
        )
        assert quiet[-2:] == [
            ("Exécution", "Mode Pipeline"),
            ("Ne me prévenir que s’il y a du nouveau", "Oui"),
        ]
        assert ASKS_FIRST not in dict(quiet)

    def test_a_creation_that_is_not_the_commands_own_is_unavailable(self) -> None:
        content = {**routine_creation(**routine_of("time")), "command_id": str(uuid4())}
        assert unavailable(card(content))

    def test_a_side_discussion_is_named_and_one_to_make_says_when_it_is_made(self) -> None:
        # ADR-378 amendment 2026-12-18: the person reads where it will run before consenting.
        held = facts(
            card(
                routine_creation(
                    **routine_of(
                        "time",
                        target_conversation_id=str(uuid4()),
                        target_conversation_title="Veille IA",
                    )
                )
            )
        )
        assert held[-2:] == [("Discussion", "Veille IA"), DEFAULT_MODE]
        to_make = facts(
            card(routine_creation(**routine_of("time", target_conversation_title="Lectures")))
        )
        assert ("Discussion", "Lectures (créée à sa première exécution)") in to_make


class TestRun:
    def test_a_manual_run_names_the_routine_what_it_does_and_whom_it_trusts(self) -> None:
        spec = card(routine_run(routine_of("time", requires_approval=True), ("Notion",)))
        assert head(spec) == ("Lancer une routine maintenant", CLOCK, Icons.SCHEDULE)
        assert facts(spec) == [
            NAME,
            INSTRUCTION,
            DEFAULT_MODE,
            (ASKS_FIRST, "Oui"),
            (SERVERS, "Notion"),
        ]
        assert warned(spec) == [
            "Elle démarre une fois ce tour terminé.",
            "Cette action appelle un modèle et compte dans ton usage.",
        ]

    def test_a_run_of_something_already_there_is_unavailable(self) -> None:
        content = routine_run(routine_of("time"))
        assert unavailable(card({**content, "before": content["after"]}))

    def test_a_manual_run_does_not_name_the_discussion_of_its_scheduled_runs(self) -> None:
        # Asked in the chat, it runs where it is asked (the person's decision, 2026-12-18).
        spec = card(
            routine_run(
                routine_of(
                    "time", target_conversation_id=str(uuid4()), target_conversation_title="Veille"
                )
            )
        )
        assert not unavailable(spec)
        assert "Discussion" not in dict(facts(spec))


class TestUpdate:
    def test_a_change_names_the_routine_and_reads_old_then_new(self) -> None:
        content = routine_update(
            routine_of("time"),
            {"action_prompt": "Fais-moi un point détaillé.", "execution_mode": "pipeline"},
            preapproval=("Notion",),
        )
        spec = card(content)
        assert head(spec) == ("Modifier une routine", f"{CHANGED}{CLOCK}", Icons.EDIT)
        assert facts(spec) == [
            NAME,
            ("Instruction pour l’assistant", "Fais-moi un point. → Fais-moi un point détaillé."),
            ("Exécution", "Mode ReAct → Mode Pipeline"),
            (SERVERS, "Notion"),
        ]
        assert warned(spec) == []

    def test_a_new_watch_reads_the_condition_it_replaces(self) -> None:
        content = routine_update(
            routine_of("mail"), {"condition_config": ROUTINE_SHAPES["page"]["condition_config"]}
        )
        said = dict(facts(card(content)))
        assert said["Condition"] == "Un mail correspond → Une page web change"
        assert said["Filtre"] == "facture → rien"
        assert said["Adresse de la page"] == "rien → https://example.com/prix"

    def test_a_routine_woken_by_its_change_says_so(self) -> None:
        content = routine_update(
            routine_of("time"),
            {"requires_approval": True, "title": "Veille du matin"},
            enabled=(False, True),
        )
        assert facts(card(content)) == [
            ("Nom", "Veille → Veille du matin"),
            (ASKS_FIRST, "Non → Oui"),
            ("État", "En pause → Active"),
        ]

    def test_a_setting_asked_as_it_stands_is_still_said(self) -> None:
        content = routine_update(routine_of("time"), {"execution_mode": "react"})
        assert facts(card(content)) == [NAME, DEFAULT_MODE]

    @pytest.mark.parametrize(
        ("stored", "changes", "said"),
        [
            (
                {},
                {"target_conversation_title": "Lectures"},
                "Principale → Lectures (créée à sa première exécution)",
            ),
            (
                {"target_conversation_id": str(uuid4()), "target_conversation_title": "Veille"},
                {"target_conversation_id": None, "target_conversation_title": None},
                "Veille → Principale",
            ),
        ],
    )
    def test_a_move_to_another_discussion_reads_old_then_new(
        self, stored: dict[str, object], changes: dict[str, object], said: str
    ) -> None:
        content = routine_update(routine_of("time", **stored), changes)
        assert dict(facts(card(content)))["Discussion"] == said

    def test_a_routine_that_keeps_its_discussion_does_not_name_it(self) -> None:
        stored = {"target_conversation_id": str(uuid4()), "target_conversation_title": "Veille"}
        content = routine_update(routine_of("time", **stored), {"title": "Veille du matin"})
        assert "Discussion" not in dict(facts(card(content)))

    def test_a_schedule_the_card_cannot_read_makes_the_card_unavailable(self) -> None:
        """Never a traceback, never a dump: the one sentence of a card that cannot be read."""
        content = routine_creation(**routine_of("time"))
        broken = reshaped(
            content,
            {
                "after.routine_to_create.configuration.recurrence": {"freq": "hourly"},
                "intent.routine_to_create.configuration.recurrence": {"freq": "hourly"},
            },
        )
        assert unavailable(card(broken))

    def test_an_update_whose_snapshot_disagrees_with_its_state_is_unavailable(self) -> None:
        content = routine_update(routine_of("time"), {"action_prompt": "Autre chose."})
        forged = reshaped(content, {"before.routine_configuration.enabled": False})
        assert unavailable(card(forged))


class TestSwitch:
    def test_a_pause_says_a_run_under_way_may_finish(self) -> None:
        spec = card(routine_switch("Veille", enabled=False, preapproval=("Notion",)))
        assert head(spec) == ("Activer ou suspendre une routine", f"{CHANGED}{CLOCK}", Icons.EDIT)
        assert facts(spec) == [NAME, ("État", "Active → En pause"), (SERVERS, "Notion")]
        assert warned(spec) == ["Une exécution en cours peut se terminer."]

    def test_switching_on_says_every_run_is_paid_for(self) -> None:
        spec = card(routine_switch("Veille", enabled=True))
        assert facts(spec) == [NAME, ("État", "En pause → Active")]
        assert warned(spec) == [RUNS_COST]


class TestRemoval:
    def test_a_removal_names_the_routine_and_says_its_history_goes(self) -> None:
        spec = card(routine_removal("Veille"))
        assert head(spec) == ("Supprimer une routine", f"{REMOVED}{CLOCK}", Icons.DELETE)
        assert facts(spec) == [NAME]
        assert warned(spec) == ["Son historique d’exécution est supprimé aussi."]


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize(
    "operation",
    [
        "routine.create",
        "routine.execute",
        "routine.update",
        "routine_state.update",
        "routine.delete",
    ],
)
def test_every_language_draws_the_card_in_its_own_words(language: Language, operation: str) -> None:
    spec = card(recorded(operation), language)
    assert spec.title == APPLICATION_CARD_TITLES[language][operation]
    assert len(spec.lines) >= 2 and speaks_its_language(spec)
