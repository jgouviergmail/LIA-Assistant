"""The closure must survive the max_tools cap inside the real filtering pass.

Computing the right providers is useless if the cap silently drops them, and
the cap genuinely binds: four detected domains fill it on their own. A
catalogue that honours the cap but offers no runnable plan is worth nothing,
which is why a closure provider outranks a filler tool, and why it sits past
the cap, said in the log, when no seated tool may leave.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from unittest.mock import MagicMock, patch

import pytest
from structlog.testing import capture_logs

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

    def test_a_source_sits_past_the_cap_when_no_tool_may_leave(self) -> None:
        """Every seat held by a tool coverage protects: the source is still offered.

        Dropped, it left a real plan a transcription nothing could feed (2026-12-24,
        ``test_closure_over_a_full_cap``). The menu grows by the source alone, and no
        seated tool pays for it.
        """
        contacts = [
            _manifest(f"contact_{index}_tool", agent="contact_agent", tool_category="search")
            for index in (1, 2)
        ]
        scores = {
            "reply_email_tool": 0.9,
            "send_email_tool": 0.8,
            "contact_1_tool": 0.5,
            "contact_2_tool": 0.4,
            "get_emails_tool": 0.01,
        }
        service = _build_service([GET_EMAILS, REPLY_EMAIL, SEND_EMAIL, *contacts])
        strategy = NormalFilteringStrategy(service=service)
        with (
            pytest.MonkeyPatch.context() as mp,
            patch(
                "src.domains.agents.semantic.expansion_service.get_semantic_provider_tool_names",
                return_value=set(),
            ),
            capture_logs() as logs,
        ):
            mp.setattr(
                "src.domains.agents.services.catalogue.strategies.normal_filtering"
                ".ToolFilter.from_intelligence",
                lambda intel: MockToolFilter(domains=["email", "contact"], max_tools=4),
            )
            result = strategy.filter(
                _intelligence(domains=["email", "contact"]), {"all_scores": scores}
            )

        names = [tool["name"] for tool in result.tools]
        seated = {"reply_email_tool", "send_email_tool", "contact_1_tool", "contact_2_tool"}
        assert set(names) == seated | {"get_emails_tool"}
        assert len(names) == 5
        (applied,) = [log for log in logs if log["event"] == "catalogue_closure_applied"]
        # The excess is stated: a menu over its cap with no word of it would read as a leak.
        assert (applied["added"], applied["over_cap"]) == (["get_emails_tool"], 1)

    @pytest.mark.parametrize("max_tools", [4, 30], ids=["a filler left", "seats were free"])
    def test_a_source_that_found_room_is_not_told_as_an_excess(self, max_tools: int) -> None:
        with capture_logs() as logs:
            _run(
                [GET_EMAILS, REPLY_EMAIL, *FILLERS],
                {"reply_email_tool": 0.9, "get_emails_tool": 0.01}
                | {f"filler_{index}_tool": 0.5 for index in range(1, 6)},
                max_tools=max_tools,
            )

        (applied,) = [log for log in logs if log["event"] == "catalogue_closure_applied"]
        assert applied["over_cap"] == 0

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

    def test_the_sole_tool_of_a_domain_stays_when_a_source_is_added(self) -> None:
        # Nothing is protected by name here: being the only tool of its domain is.
        lone_contact = _manifest("get_contacts_tool", agent="contact_agent")
        scores = {"reply_email_tool": 0.9, "filler_1_tool": 0.5, "get_contacts_tool": 0.001}

        names = self._panic([REPLY_EMAIL, FILLERS[0], lone_contact, GET_EMAILS], scores, cap=3)

        assert set(names) == {"reply_email_tool", "get_contacts_tool", "get_emails_tool"}

    @staticmethod
    def _panic(manifests: list[ToolManifest], scores: dict[str, float], *, cap: int) -> list[str]:
        """The tools a panic catalogue offers for the e-mail and contact domains."""
        from src.core.context import panic_mode_used
        from src.domains.agents.services.catalogue.strategies import panic_filtering
        from src.domains.agents.services.catalogue.strategies.panic_filtering import (
            PanicFilteringStrategy,
        )

        strategy = PanicFilteringStrategy(
            service=_build_service(manifests), normal_strategy=MagicMock()
        )
        token = panic_mode_used.set(False)
        try:
            with pytest.MonkeyPatch.context() as mp:
                mp.setattr(panic_filtering, "_panic_max_tools", lambda: cap)
                result = strategy.filter(
                    _intelligence(domains=["email", "contact"]), {"all_scores": scores}
                )
        finally:
            panic_mode_used.reset(token)
        return [tool["name"] for tool in result.tools]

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
