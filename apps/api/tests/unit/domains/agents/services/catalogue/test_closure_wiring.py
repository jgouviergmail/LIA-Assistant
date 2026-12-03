"""The closure must survive the max_tools cap inside the real filtering pass.

Computing the right providers is useless if the cap silently drops them.
``max_tools`` defaults to 5 (10 for multi-domain), and the production
catalogues measured 3-4 tools — so the cap genuinely binds. A catalogue that
honours the cap but offers no runnable plan is worth nothing, which is why a
closure provider outranks a filler tool, and why a closure that cannot be
applied is logged rather than silently skipped.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from unittest.mock import MagicMock, patch

import pytest

from src.domains.agents.analysis.query_intelligence import QueryIntelligence, UserGoal
from src.domains.agents.registry.catalogue import (
    CostProfile,
    OutputFieldSchema,
    ParameterSchema,
    PermissionProfile,
    ToolCategory,
    ToolManifest,
)
from src.domains.agents.services.catalogue.strategies.normal_filtering import (
    NormalFilteringStrategy,
)
from src.domains.agents.services.smart_catalogue_service import CatalogueMetrics, FilteredCatalogue
from tests.unit.domains.agents.services.catalogue.conftest import wire_placement_domain


class _Param(ParameterSchema):
    def __init__(self, name: str, semantic_type: str | None = None, required: bool = False) -> None:
        super().__init__(name, "string", required, "Required input", semantic_type=semantic_type)


class _Output(OutputFieldSchema):
    def __init__(self, path: str, semantic_type: str | None = None) -> None:
        super().__init__(path, "string", "Produced value", semantic_type=semantic_type)


def _manifest(
    name: str,
    *,
    agent: str = "email_agent",
    tool_category: ToolCategory = "search",
    parameters: list[ParameterSchema] | None = None,
    outputs: list[OutputFieldSchema] | None = None,
) -> ToolManifest:
    return ToolManifest(
        name=name,
        agent=agent,
        description="Closure wiring oracle",
        tool_category=tool_category,
        parameters=parameters or [],
        outputs=outputs or [],
        cost=CostProfile(),
        permissions=PermissionProfile(),
        mutation_policy="read" if tool_category == "search" else "confirm",
    )


def _intelligence(domains: list[str] | None = None) -> QueryIntelligence:
    return QueryIntelligence(
        original_query="Synthetic lookup",
        english_query="Synthetic lookup",
        immediate_intent="send",
        immediate_confidence=1.0,
        user_goal=UserGoal.TAKE_ACTION,
        goal_reasoning="Closure oracle",
        domains=domains or ["email"],
    )


@dataclass
class MockToolFilter:
    domains: list[str] = field(default_factory=lambda: ["email"])
    categories: list[str] = field(default_factory=list)
    max_tools: int = 10
    include_context_tools: bool = False


GET_EMAILS = _manifest(
    "get_emails_tool",
    tool_category="search",
    outputs=[_Output("emails[].id", "message_id")],
)
REPLY_EMAIL = _manifest(
    "reply_email_tool",
    tool_category="send",
    parameters=[_Param("message_id", "message_id", required=True)],
    outputs=[_Output("message_id", "message_id")],
)
SEND_EMAIL = _manifest("send_email_tool", tool_category="send")
FILLERS = [_manifest(f"filler_{index}_tool", tool_category="search") for index in range(1, 6)]


def _build_service(manifests: list[ToolManifest]) -> MagicMock:
    from src.core.context import request_tool_manifests_ctx

    request_tool_manifests_ctx.set(manifests)

    service = MagicMock()
    service.registry.list_tool_manifests.return_value = manifests
    service._metrics = CatalogueMetrics()
    service.TOKEN_ESTIMATES = {"search": 200, "send": 250}
    service._extract_domain = lambda m: m.agent.replace("_agent", "") if m.agent else "unknown"
    wire_placement_domain(service)
    service._manifest_to_dict = lambda m: {"name": m.name, "description": m.description}
    service._estimate_full_tokens = lambda domains: 3500 * len(domains)
    return service


def _run(
    manifests: list[ToolManifest],
    tool_scores: dict[str, float],
    max_tools: int = 10,
) -> FilteredCatalogue:
    service = _build_service(manifests)
    strategy = NormalFilteringStrategy(service=service)

    with (
        pytest.MonkeyPatch.context() as mp,
        patch(
            "src.domains.agents.semantic.expansion_service.get_semantic_provider_tool_names",
            return_value=set(),
        ),
    ):
        mp.setattr(
            "src.domains.agents.services.catalogue.strategies.normal_filtering"
            ".ToolFilter.from_intelligence",
            lambda intel: MockToolFilter(domains=intel.domains, max_tools=max_tools),
        )
        return strategy.filter(_intelligence(), {"all_scores": tool_scores})


@pytest.mark.unit
class TestClosureInsideTheFilteringPass:
    def test_the_excluded_read_tool_comes_back(self) -> None:
        """The production scores, verbatim: get_emails_tool sat at 0.010."""
        result = _run(
            [GET_EMAILS, REPLY_EMAIL, SEND_EMAIL],
            {"get_emails_tool": 0.010, "reply_email_tool": 0.574, "send_email_tool": 0.373},
        )

        assert "get_emails_tool" in {tool["name"] for tool in result.tools}

    def test_a_closed_catalogue_gains_nothing(self) -> None:
        """No handle required — the catalogue must not grow by a single tool."""
        result = _run(
            [GET_EMAILS, SEND_EMAIL],
            {"get_emails_tool": 0.9, "send_email_tool": 0.8},
        )

        assert {tool["name"] for tool in result.tools} == {"get_emails_tool", "send_email_tool"}


@pytest.mark.unit
class TestMaxToolsArbitration:
    def test_a_filler_is_evicted_to_make_room_for_the_provider(self) -> None:
        """A well-formed catalogue of N beats an ill-formed one of N."""
        manifests = [GET_EMAILS, REPLY_EMAIL, *FILLERS]
        scores = {"reply_email_tool": 0.9, "get_emails_tool": 0.01}
        scores.update({f"filler_{index}_tool": 0.5 - index / 100 for index in range(1, 6)})

        result = _run(manifests, scores, max_tools=4)
        names = {tool["name"] for tool in result.tools}

        assert "get_emails_tool" in names
        assert "reply_email_tool" in names
        assert len(result.tools) <= 4

    def test_the_cap_is_respected_while_closing(self) -> None:
        manifests = [GET_EMAILS, REPLY_EMAIL, *FILLERS]
        scores = {"reply_email_tool": 0.9, "get_emails_tool": 0.01}
        scores.update({f"filler_{index}_tool": 0.5 for index in range(1, 6)})

        result = _run(manifests, scores, max_tools=3)

        assert len(result.tools) <= 3

    def test_the_sole_tool_of_a_domain_is_never_evicted(self) -> None:
        """Cross-domain coverage must not be traded for closure.

        The second pass seeds one tool per domain in MANIFEST order, not by
        score, so that tool is not necessarily among the top-N protected ones.
        Here the contact tool scores lowest of all and is the only contact tool:
        it must survive even though it is the obvious sacrifice.
        """
        lone_contact = _manifest("get_contacts_tool", agent="contact_agent", tool_category="search")
        manifests = [GET_EMAILS, REPLY_EMAIL, lone_contact, *FILLERS]
        scores = {"reply_email_tool": 0.9, "get_emails_tool": 0.01, "get_contacts_tool": 0.001}
        scores.update({f"filler_{index}_tool": 0.5 for index in range(1, 6)})

        service = _build_service(manifests)
        strategy = NormalFilteringStrategy(service=service)
        with (
            pytest.MonkeyPatch.context() as mp,
            patch(
                "src.domains.agents.semantic.expansion_service.get_semantic_provider_tool_names",
                return_value=set(),
            ),
        ):
            mp.setattr(
                "src.domains.agents.services.catalogue.strategies.normal_filtering"
                ".ToolFilter.from_intelligence",
                lambda intel: MockToolFilter(domains=["email", "contact"], max_tools=4),
            )
            result = strategy.filter(
                _intelligence(domains=["email", "contact"]), {"all_scores": scores}
            )

        assert "get_contacts_tool" in {tool["name"] for tool in result.tools}

    def test_the_lowest_scoring_filler_is_the_one_dropped(self) -> None:
        manifests = [GET_EMAILS, REPLY_EMAIL, *FILLERS]
        scores = {"reply_email_tool": 0.9, "get_emails_tool": 0.01}
        # filler_5 is the weakest — it must be the sacrifice.
        scores.update({f"filler_{index}_tool": 0.5 - index / 100 for index in range(1, 6)})

        result = _run(manifests, scores, max_tools=6)
        names = {tool["name"] for tool in result.tools}

        assert "get_emails_tool" in names
        assert "filler_5_tool" not in names


@pytest.mark.unit
class TestTheForEachRuleReadsTheDeclaredCategory:
    """« Archive each of these newsletters »: the rule keeping a mutation below the score
    threshold reads the declared category (ADR-256 amendment 2026-11-30).
    ``organize_emails_tool`` (declared ``update``) was a « utility » to the name guess,
    cut below the threshold in the very turn that needed it."""

    def test_an_act_its_name_does_not_spell_is_kept(self) -> None:
        from src.core.config import get_settings

        readers = [_manifest(f"get_mail_{index}_tool") for index in range(3)]
        organize = _manifest("organize_emails_tool", tool_category="update")
        floor = get_settings().v3_tool_calibrated_primary_min
        scores = {manifest.name: 0.9 for manifest in readers} | {organize.name: floor / 10}
        intelligence = QueryIntelligence(
            original_query="Archive each of these newsletters",
            english_query="Archive each of these newsletters",
            immediate_intent="update",
            immediate_confidence=1.0,
            user_goal=UserGoal.TAKE_ACTION,
            goal_reasoning="Closure oracle",
            domains=["email"],
            is_mutation_intent=True,
            for_each_detected=True,
        )
        strategy = NormalFilteringStrategy(service=_build_service([*readers, organize]))
        with (
            pytest.MonkeyPatch.context() as mp,
            patch(
                "src.domains.agents.semantic.expansion_service.get_semantic_provider_tool_names",
                return_value=set(),
            ),
        ):
            mp.setattr(
                "src.domains.agents.services.catalogue.strategies.normal_filtering"
                ".ToolFilter.from_intelligence",
                lambda intel: MockToolFilter(domains=intel.domains, max_tools=10),
            )
            result = strategy.filter(intelligence, {"all_scores": scores})

        assert "organize_emails_tool" in {tool["name"] for tool in result.tools}


@pytest.mark.unit
class TestAnUnscoredMenuClosesUnderItsOwnCap:
    """Lot 6: a turn nobody scored is seated under the panic cap (``catalogue/seats.py``).

    The closure must arbitrate against that same cap. Arbitrating against the normal one
    would read a menu already above it as full and swap a seated tool for every provider.
    """

    def test_the_provider_is_added_without_evicting_a_seated_tool(self) -> None:
        from src.core.config import get_settings

        panic_cap = get_settings().planner_catalogue_panic_max_tools
        normal_cap = 4
        senders = [
            _manifest(f"send_filler_{index}_tool", tool_category="send")
            for index in range(panic_cap - 3)
        ]
        service = _build_service([REPLY_EMAIL, *senders, GET_EMAILS])
        strategy = NormalFilteringStrategy(service=service)
        with (
            pytest.MonkeyPatch.context() as mp,
            patch(
                "src.domains.agents.semantic.expansion_service.get_semantic_provider_tool_names",
                return_value=set(),
            ),
        ):
            mp.setattr(
                "src.domains.agents.services.catalogue.strategies.normal_filtering"
                ".ToolFilter.from_intelligence",
                lambda intel: MockToolFilter(
                    domains=intel.domains, categories=["send"], max_tools=normal_cap
                ),
            )
            result = strategy.filter(_intelligence(), {"all_scores": {}})

        names = [tool["name"] for tool in result.tools]
        assert "get_emails_tool" in names
        assert {manifest.name for manifest in senders} <= set(names)
        assert len(names) == len(senders) + 2 <= panic_cap


@pytest.mark.unit
class TestThePanicCatalogueIsClosedToo:
    """Native semantics lot 6: the panic catalogue applied no closure at all.

    Measured on the lot 6 corpus, four unscored panic menus of 35 offered
    ``reply_email_tool``, ``forward_email_tool`` or ``delete_email_tool`` without
    ``get_emails_tool``, the only source of the message id each requires: the
    retry meant to widen the menu offered no runnable plan, the class of the
    2026-07-30 production incident the normal closure exists for.
    """

    @pytest.mark.parametrize(
        "scores",
        [
            {},
            # The production scores of 2026-07-30: the reader sat at 0.010.
            {
                "get_emails_tool": 0.010,
                "reply_email_tool": 0.574,
                "send_email_tool": 0.373,
                **{f"filler_{index}_tool": 0.5 for index in range(1, 6)},
            },
        ],
        ids=["unscored", "scored"],
    )
    def test_the_source_of_a_required_handle_survives_the_panic_cap(
        self, scores: dict[str, float]
    ) -> None:
        from src.core.context import panic_mode_used
        from src.domains.agents.services.catalogue.strategies import panic_filtering
        from src.domains.agents.services.catalogue.strategies.panic_filtering import (
            PanicFilteringStrategy,
        )

        service = _build_service([REPLY_EMAIL, SEND_EMAIL, *FILLERS, GET_EMAILS])
        strategy = PanicFilteringStrategy(service=service, normal_strategy=MagicMock())
        token = panic_mode_used.set(False)
        try:
            with (
                pytest.MonkeyPatch.context() as mp,
                patch(
                    "src.domains.agents.semantic.expansion_service"
                    ".get_semantic_provider_tool_names",
                    return_value=set(),
                ),
            ):
                mp.setattr(panic_filtering, "_panic_max_tools", lambda: 3)
                result = strategy.filter(_intelligence(), {"all_scores": scores})
        finally:
            panic_mode_used.reset(token)

        names = [tool["name"] for tool in result.tools]
        assert "reply_email_tool" in names
        assert "get_emails_tool" in names
        assert len(names) <= 3
