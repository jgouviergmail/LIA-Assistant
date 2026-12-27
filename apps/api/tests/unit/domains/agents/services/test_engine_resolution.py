"""Which engine plans a turn, and why (ADR-070, automatic mode).

The rule was qualified on the 2026-11-15 held-out corpus
(``scripts/agents/execution_mode_corpus.py``): the pipeline plans a turn only when
the analysis shows no shape it cannot finish in one plan AND the decision provider
judged the three loop properties absent. Every doubt goes to the loop, because a
complete answer comes before a fast one.
"""

from __future__ import annotations

import json
import re
from dataclasses import replace
from pathlib import Path

import pytest

from src.domains.agents.analysis.query_intelligence import QueryIntelligence, UserGoal
from src.domains.agents.services.engine_resolution import (
    EngineReason,
    EngineResolution,
    resolve_engine,
)

pytestmark = pytest.mark.unit


def _planned(**fields: object) -> QueryIntelligence:
    base = QueryIntelligence(
        original_query="q",
        english_query="q",
        immediate_intent="search",
        immediate_confidence=0.9,
        user_goal=UserGoal.FIND_INFORMATION,
        goal_reasoning="",
        domains=["event"],
        route_to="planner",
    )
    return replace(base, **fields)


def _resolve(
    requested: str, intelligence: QueryIntelligence, verdict: EngineReason, *, loop: bool = True
) -> EngineResolution:
    return resolve_engine(requested, intelligence, verdict, loop_enabled=loop)


class TestAnExplicitChoiceIsObeyed:
    @pytest.mark.parametrize("requested", ["pipeline", "react"])
    def test_the_engine_asked_for_runs(self, requested: str) -> None:
        resolution = _resolve(
            requested, _planned(is_mutation_intent=True), EngineReason.NO_DECISION
        )

        assert (resolution.engine, resolution.reason) == (requested, EngineReason.REQUESTED)

    def test_an_unreadable_choice_plans_in_the_pipeline_like_the_edge(self) -> None:
        resolution = _resolve("garbage", _planned(), EngineReason.DIRECT)

        assert (resolution.engine, resolution.reason) == ("pipeline", EngineReason.REQUESTED)

    @pytest.mark.parametrize("requested", ["react", "auto"])
    def test_the_loop_switched_off_plans_in_the_pipeline(self, requested: str) -> None:
        resolution = _resolve(requested, _planned(), EngineReason.COMPUTED, loop=False)

        assert (resolution.engine, resolution.reason) == ("pipeline", EngineReason.LOOP_DISABLED)

    def test_the_pipeline_asked_with_the_loop_off_is_still_a_choice(self) -> None:
        resolution = _resolve("pipeline", _planned(), EngineReason.DIRECT, loop=False)

        assert resolution.reason is EngineReason.REQUESTED


class TestTheAnalysisSendsShapesToTheLoop:
    """Shapes the analysis reads: they win over any verdict, a direct one included."""

    @pytest.mark.parametrize(
        ("fields", "reason"),
        [
            ({"is_mutation_intent": True}, EngineReason.ACT),
            ({"for_each_detected": True}, EngineReason.ITEM_WISE),
            ({"detected_skill_name": "daily_brief"}, EngineReason.SKILL),
            ({"turn_type": "REFERENCE_ACTION"}, EngineReason.REFERENCE),
            ({"domains": ["calculation", "event"]}, EngineReason.CALCULATION),
        ],
    )
    def test_a_shape_the_plan_cannot_finish(
        self, fields: dict[str, object], reason: EngineReason
    ) -> None:
        resolution = _resolve("auto", _planned(**fields), EngineReason.DIRECT)

        assert (resolution.engine, resolution.reason) == ("react", reason)

    def test_a_calculation_alone_is_no_such_shape(self) -> None:
        """« 15 % of 2,480 »: every number is in the request, one tool computes it."""
        resolution = _resolve("auto", _planned(domains=["calculation"]), EngineReason.DIRECT)

        assert resolution.engine == "pipeline"

    def test_the_calculation_domain_is_the_registry_s(self) -> None:
        """A renamed domain would silently stop the rule from reading it."""
        from src.domains.agents.constants import AGENT_CALCULATION, DOMAIN_CALCULATION
        from src.domains.agents.registry.domain_taxonomy import DOMAIN_REGISTRY

        assert AGENT_CALCULATION in DOMAIN_REGISTRY[DOMAIN_CALCULATION].agent_names


class TestTheVerdictDecidesTheRest:
    @pytest.mark.parametrize(
        "verdict",
        [
            EngineReason.COMPUTED,
            EngineReason.CROSS_CHECK,
            EngineReason.OPEN_ENDED,
            EngineReason.NAMED_IN_TEXT,
            EngineReason.NO_DECISION,
        ],
    )
    def test_any_doubt_goes_to_the_loop(self, verdict: EngineReason) -> None:
        resolution = _resolve("auto", _planned(), verdict)

        assert (resolution.engine, resolution.reason) == ("react", verdict)

    def test_a_direct_shape_plans_in_the_pipeline(self) -> None:
        resolution = _resolve("auto", _planned(), EngineReason.DIRECT)

        assert (resolution.engine, resolution.reason) == ("pipeline", EngineReason.DIRECT)

    @pytest.mark.parametrize(
        "reason",
        [EngineReason.REQUESTED, EngineReason.LOOP_DISABLED, EngineReason.ACT],
    )
    def test_a_verdict_is_only_ever_a_judgement_of_the_shape(self, reason: EngineReason) -> None:
        """A caller handing the resolver what is not a verdict is a programming error."""
        with pytest.raises(ValueError):
            _resolve("auto", _planned(), reason)


class TestAnAnswerNoDeclarationDescribes:
    """ADR-390 amendment 2026-12-12: a plan passes a FIELD, and an answer no declaration
    describes names none — measured on dev: a pipeline put a channel's NAME where its id
    went and answered « no video ». Whatever manages the server, the rule is the same."""

    def test_a_needed_source_whose_answers_no_declaration_describes_goes_to_the_loop(
        self,
    ) -> None:
        resolution = resolve_engine(
            "auto",
            _planned(domains=["mcp_videos"]),
            EngineReason.DIRECT,
            loop_enabled=True,
            undescribed_domains=frozenset({"mcp_videos"}),
        )

        assert (resolution.engine, resolution.reason) == (
            "react",
            EngineReason.UNDESCRIBED_ANSWER,
        )

    def test_such_a_source_the_turn_does_not_need_changes_nothing(self) -> None:
        resolution = resolve_engine(
            "auto",
            _planned(domains=["mcp_videos"]),
            EngineReason.DIRECT,
            loop_enabled=True,
            undescribed_domains=frozenset({"mcp_elsewhere"}),
        )

        assert (resolution.engine, resolution.reason) == ("pipeline", EngineReason.DIRECT)

    @pytest.mark.parametrize("requested", ["pipeline", "react"])
    def test_an_explicit_choice_is_still_obeyed(self, requested: str) -> None:
        resolution = resolve_engine(
            requested,
            _planned(domains=["mcp_videos"]),
            EngineReason.DIRECT,
            loop_enabled=True,
            undescribed_domains=frozenset({"mcp_videos"}),
        )

        assert (resolution.engine, resolution.reason) == (requested, EngineReason.REQUESTED)

    def test_the_loop_switched_off_still_plans_in_the_pipeline(self) -> None:
        resolution = resolve_engine(
            "auto",
            _planned(domains=["mcp_videos"]),
            EngineReason.DIRECT,
            loop_enabled=False,
            undescribed_domains=frozenset({"mcp_videos"}),
        )

        assert (resolution.engine, resolution.reason) == ("pipeline", EngineReason.LOOP_DISABLED)


class TestSomethingBuiltOnThePersonsDocuments:
    """ADR-390 amendment 2026-12-24: which documents belong is judged once they are listed.

    A plan passes a listing whole to its next step, so nobody chooses between the two:
    measured on dev, « a page with every movement of the current account » went to the
    pipeline, which transcribed the fifty documents of a ranking where the loop kept three.
    """

    BUILDERS = frozenset({"interactive_page", "document_generation"})

    @pytest.mark.parametrize("artefact", ["interactive_page", "document_generation"])
    def test_an_artefact_made_from_documents_goes_to_the_loop(self, artefact: str) -> None:
        resolution = resolve_engine(
            "auto",
            _planned(domains=[artefact, "document"]),
            EngineReason.DIRECT,
            loop_enabled=True,
            document_builders=self.BUILDERS,
        )

        assert (resolution.engine, resolution.reason) == (
            "react",
            EngineReason.BUILT_ON_DOCUMENTS,
        )

    @pytest.mark.parametrize(
        "domains",
        [["document"], ["interactive_page"], ["interactive_page", "event"], ["document", "email"]],
        ids=["a question", "a page of its own", "a page of something else", "two sources"],
    )
    def test_documents_alone_or_an_artefact_alone_change_nothing(self, domains: list[str]) -> None:
        resolution = resolve_engine(
            "auto",
            _planned(domains=domains),
            EngineReason.DIRECT,
            loop_enabled=True,
            document_builders=self.BUILDERS,
        )

        assert (resolution.engine, resolution.reason) == ("pipeline", EngineReason.DIRECT)

    @pytest.mark.parametrize("requested", ["pipeline", "react"])
    def test_an_explicit_choice_is_still_obeyed(self, requested: str) -> None:
        resolution = resolve_engine(
            requested,
            _planned(domains=["interactive_page", "document"]),
            EngineReason.DIRECT,
            loop_enabled=True,
            document_builders=self.BUILDERS,
        )

        assert (resolution.engine, resolution.reason) == (requested, EngineReason.REQUESTED)

    def test_the_loop_switched_off_still_plans_in_the_pipeline(self) -> None:
        resolution = resolve_engine(
            "auto",
            _planned(domains=["interactive_page", "document"]),
            EngineReason.DIRECT,
            loop_enabled=False,
            document_builders=self.BUILDERS,
        )

        assert (resolution.engine, resolution.reason) == ("pipeline", EngineReason.LOOP_DISABLED)


class TestEveryReasonIsNamedWhereItIsRead:
    """A reason is a metric label: whoever reads the figure has its meaning beside it.

    Two reasons had been added (2026-12-12, 2026-12-24) that the metric's page did not name.
    """

    ROOT = Path(__file__).resolve().parents[7]
    METRIC = "execution_mode_resolutions_total"

    def test_the_metrics_reference_lists_them_all(self) -> None:
        page = (self.ROOT / "docs/technical/METRICS_REFERENCE.md").read_text(encoding="utf-8")
        section = page.split(f"### {self.METRIC}\n", 1)[1].split("\n### ", 1)[0]

        assert [reason.value for reason in EngineReason if f"`{reason.value}`" not in section] == []

    def test_the_panel_by_reason_explains_each_one_an_automatic_turn_can_have(self) -> None:
        path = "infrastructure/observability/grafana/dashboards/07-agents-pipeline.json"
        pending = list(json.loads((self.ROOT / path).read_text(encoding="utf-8"))["panels"])
        said = []
        while pending:
            panel = pending.pop()
            pending.extend(panel.get("panels", []))
            expressions = [target.get("expr", "") for target in panel.get("targets", [])]
            if any(self.METRIC in expr and "(engine, reason)" in expr for expr in expressions):
                said.append(panel["description"])

        assert len(said) == 1, "one panel shows the automatic turns by engine and reason"
        assert [
            reason.value
            for reason in EngineReason
            if reason is not EngineReason.REQUESTED
            and not re.search(rf"\b{reason.value}\b", said[0])
        ] == []
