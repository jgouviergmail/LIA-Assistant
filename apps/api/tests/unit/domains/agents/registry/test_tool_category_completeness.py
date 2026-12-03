"""Native categories are declared; a read policy cannot hide behind a system category.

ADR-256 amendment 2026-11-30 (c): only third-party tools retain name inference.
The loaded catalogue guard checks every feature flag and rejects a removed declaration.
"""

from __future__ import annotations

import ast
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.domains.agents.orchestration.plan_predicates import tool_is_mutation
from src.domains.agents.registry import agent_registry as registry_module
from src.domains.agents.registry.agent_registry import AgentRegistry
from src.domains.agents.registry.catalogue import (
    DATA_READ_CATEGORIES,
    SYSTEM_TOOL_NAMES,
    CostProfile,
    PermissionProfile,
    ToolCategory,
    ToolManifest,
    assert_mutation_policy_completeness,
    assert_tool_category_completeness,
    get_tool_category,
    get_tool_category_or_none,
    infer_tool_category,
    infer_tool_category_or_none,
    is_initiative_eligible,
    is_third_party_tool,
)
from src.domains.agents.registry.catalogue_loader import initialize_catalogue
from tests.unit.domains.agents.registry.catalogue_flags import (
    CATALOGUE_FEATURE_FLAGS,
    enable_every_catalogue_flag,
)

pytestmark = [pytest.mark.unit]


@pytest.fixture
def catalogue() -> Iterator[AgentRegistry]:
    """Install a catalogue-populated global registry, then restore the previous one.

    Same save/restore as ``test_tool_mutation_classification`` — the pattern
    exists because the registry is a process-wide singleton. Loading into it
    directly made this suite green alone and RED in the full run: a sibling had
    already registered the same manifests, and ``initialize_catalogue`` refuses
    a duplicate (measured 2026-09-02 under the xdist gate). A private registry
    that is not ALSO installed as the global is not enough either — the
    category lookups read the singleton.
    """
    previous = registry_module._global_registry
    registry = AgentRegistry()
    initialize_catalogue(registry)
    registry_module._global_registry = registry
    try:
        yield registry
    finally:
        registry_module._global_registry = previous


class TestTheThirdPartyConventionIsUnchanged:
    """The inference functions remain available for third-party tools alone."""

    @pytest.mark.parametrize(
        ("name", "expected"),
        [
            ("get_emails_tool", "search"),
            ("search_events_tool", "search"),
            ("list_contacts_tool", "search"),
            ("create_event_tool", "create"),
            ("update_contact_tool", "update"),
            ("delete_file_tool", "delete"),
            ("send_email_tool", "send"),
            ("reply_email_tool", "send"),
            ("get_weather_tool", "readonly"),
        ],
    )
    def test_a_conventional_name_resolves_without_a_declaration(
        self, name: str, expected: str
    ) -> None:
        assert infer_tool_category_or_none(name) == expected
        assert infer_tool_category(name) == expected

    def test_an_unconventional_name_resolves_to_nothing(self) -> None:
        """The distinction the guard is built on."""
        assert infer_tool_category_or_none("write_spreadsheet_tool") is None
        assert infer_tool_category_or_none("frobnicate_the_widget") is None

    def test_the_public_contract_still_falls_back_to_readonly(self) -> None:
        """Third-party MCP tools name themselves however they like; ADR-255 keeps
        the safe default there, since an annotation may only ever TIGHTEN."""
        assert infer_tool_category("mcp_era_billing__cancel_subscription") == "readonly"


class TestTheGuardRefusesAnUndeclaredCategory:
    def test_a_manifest_with_neither_declaration_nor_convention_is_refused(self) -> None:
        class _Manifest:
            name = "frobnicate_the_widget"
            tool_category = None

        with pytest.raises(AssertionError, match="frobnicate_the_widget"):
            assert_tool_category_completeness([_Manifest()])

    def test_a_declared_category_satisfies_the_guard(self) -> None:
        class _Manifest:
            name = "frobnicate_the_widget"
            tool_category = "update"

        assert_tool_category_completeness([_Manifest()])

    def test_a_conventional_native_name_without_a_declaration_is_refused(self) -> None:
        class _Manifest:
            name = "get_widgets_tool"
            tool_category = None

        with pytest.raises(AssertionError, match="get_widgets_tool"):
            assert_tool_category_completeness([_Manifest()])

    def test_an_undeclared_native_cannot_gain_a_policy_exemption_from_its_name(self) -> None:
        with pytest.raises(AssertionError, match="get_widgets_tool"):
            assert_mutation_policy_completeness(
                [SimpleNamespace(name="get_widgets_tool", tool_category=None)]
            )

    def test_a_third_party_tool_need_not_declare_a_category(self) -> None:
        """Its server names it; whatever the boot order, neither mark is refused."""
        assert_tool_category_completeness(
            [
                SimpleNamespace(name="mcp_era_frobnicate", tool_category=None),
                SimpleNamespace(name="frobnicate", tool_category=None, mcp_origin="admin"),
            ]
        )
        with pytest.raises(AssertionError, match="frobnicate"):
            assert_tool_category_completeness(
                [SimpleNamespace(name="frobnicate", tool_category=None, mcp_origin=None)]
            )

    def test_the_live_catalogue_passes(self, catalogue: AgentRegistry) -> None:
        """The real assertion: every native manifest is now decided, not guessed."""
        assert_tool_category_completeness(catalogue.list_tool_manifests())

    def test_no_native_manifest_reaches_the_readonly_default(
        self, catalogue: AgentRegistry
    ) -> None:
        undeclared = [
            m.name
            for m in catalogue.list_tool_manifests()
            if not is_third_party_tool(m) and m.tool_category is None
        ]

        assert undeclared == []


class TestAReadDeclaresAReadCategory:
    """The policy/category rule is independent of every verb in a tool's name."""

    @pytest.mark.parametrize("name", ["get_widgets_tool", "frobnicate", "send_widget_tool"])
    @pytest.mark.parametrize("category", ["system", "create", "update", "delete", "send"])
    def test_a_read_policy_refuses_a_non_read_category(
        self, name: str, category: ToolCategory
    ) -> None:
        manifest = SimpleNamespace(name=name, tool_category=category, mutation_policy="read")

        with pytest.raises(AssertionError, match=name):
            assert_tool_category_completeness([manifest])

    @pytest.mark.parametrize("name", ["get_widgets_tool", "frobnicate", "delete_widget_tool"])
    @pytest.mark.parametrize("category", ["search", "readonly"])
    def test_a_read_category_passes_whatever_the_name(
        self, name: str, category: ToolCategory
    ) -> None:
        assert_tool_category_completeness(
            [SimpleNamespace(name=name, tool_category=category, mutation_policy="read")]
        )

    @pytest.mark.parametrize("name", sorted(SYSTEM_TOOL_NAMES))
    def test_only_declared_context_tools_may_read_as_system(self, name: str) -> None:
        manifest = SimpleNamespace(name=name, tool_category="system", mutation_policy="read")
        assert_tool_category_completeness([manifest])

        with pytest.raises(AssertionError, match="unlisted_context_tool"):
            assert_tool_category_completeness(
                [
                    SimpleNamespace(
                        name="unlisted_context_tool", tool_category="system", mutation_policy="read"
                    )
                ]
            )

    def test_a_sender_filed_as_creation_is_no_longer_a_name_based_refusal(self) -> None:
        """Distinguishing two acts needs their semantics, not a generic spelling rule."""
        assert_tool_category_completeness(
            [
                SimpleNamespace(
                    name="send_widget_tool", tool_category="create", mutation_policy="draft"
                )
            ]
        )

    def test_third_parties_are_not_subject_to_the_native_read_policy_rule(self) -> None:
        """Admin, personal, prefix-only and prefix-free aliases all keep their own rules."""
        third_parties = [
            SimpleNamespace(
                name="mcp_bank_get_balance",
                tool_category="update",
                mutation_policy="read",
                mcp_origin=origin,
            )
            for origin in ("user", "admin", None)
        ]
        third_parties.extend(
            SimpleNamespace(
                name="get_bank_balance",
                tool_category="update",
                mutation_policy="read",
                mcp_origin=origin,
            )
            for origin in ("admin", "user")
        )
        assert_tool_category_completeness(third_parties)

        with pytest.raises(AssertionError, match="get_bank_balance"):
            assert_tool_category_completeness(
                [
                    SimpleNamespace(
                        name="get_bank_balance",
                        tool_category="update",
                        mutation_policy="read",
                        mcp_origin=None,
                    )
                ]
            )

    def test_every_problem_is_named_in_one_refusal(self) -> None:
        with pytest.raises(AssertionError) as refusal:
            assert_tool_category_completeness(
                [
                    SimpleNamespace(name="get_undeclared_tool", tool_category=None),
                    SimpleNamespace(
                        name="frobnicate", tool_category="system", mutation_policy="read"
                    ),
                    SimpleNamespace(
                        name="get_widgets_tool", tool_category="system", mutation_policy="read"
                    ),
                ]
            )

        assert "get_undeclared_tool" in str(refusal.value)
        assert "frobnicate" in str(refusal.value)
        assert "get_widgets_tool" in str(refusal.value)

    @pytest.mark.parametrize("name", ["get_widgets_tool", "create_widget_tool", "get_context_list"])
    def test_a_native_reader_does_not_infer_a_missing_declaration(self, name: str) -> None:
        manifest = ToolManifest(
            name=name,
            agent="test_agent",
            description="Undeclared native fixture",
            parameters=[],
            outputs=[],
            cost=CostProfile(),
            permissions=PermissionProfile(),
        )

        assert get_tool_category_or_none(manifest) is None
        assert get_tool_category_or_none(replace(manifest, mcp_origin="admin")) is not None

    @pytest.mark.parametrize(
        "name",
        [
            "get_lia_email_share_options_tool",
            "get_lia_generated_gallery_tool",
            "get_lia_knowledge_source_options_tool",
            "get_lia_knowledge_spaces_tool",
            "get_lia_meeting_preferences_tool",
            "get_lia_meeting_recorder_tool",
            "get_lia_meeting_templates_tool",
            "get_lia_meetings_tool",
            "get_lia_peer_settings_tool",
            "get_lia_personal_mcp_servers_tool",
            "get_lia_plugins_tool",
            "get_lia_relation_context_tool",
            "get_lia_relation_debrief_tool",
            "get_lia_relation_settings_tool",
            "get_lia_relations_tool",
            "get_lia_saved_answers_tool",
            "get_lia_skill_library_tool",
            "get_lia_skills_tool",
            "get_lia_workboard_tool",
            "search_lia_peer_directory_tool",
        ],
    )
    def test_a_read_filed_system_is_a_read_and_stays_out_of_the_initiative(
        self, catalogue: AgentRegistry, name: str
    ) -> None:
        """Re-filed as reads, they kept what ``system`` gave them: no initiative run."""
        manifest = catalogue.get_tool_manifest(name)

        assert get_tool_category(manifest) in DATA_READ_CATEGORIES
        assert tool_is_mutation(name) is False
        assert is_initiative_eligible(manifest) is False

    @pytest.mark.parametrize("name", ["send_email_to_me_tool", "send_peer_message_tool"])
    def test_a_sender_is_filed_as_a_send(self, monkeypatch: pytest.MonkeyPatch, name: str) -> None:
        enable_every_catalogue_flag(monkeypatch)
        registry = AgentRegistry()
        initialize_catalogue(registry)
        monkeypatch.setattr(registry_module, "_global_registry", registry)
        manifest = registry.get_tool_manifest(name)

        assert get_tool_category(manifest) == "send"
        assert tool_is_mutation(name) is True


#: Where manifests are registered behind feature flags.
REGISTRY_PACKAGE = Path(__file__).resolve().parents[5] / "src" / "domains" / "agents" / "registry"


def _flags_read(source: str) -> set[str]:
    """The ``*_enabled`` settings a module reads: ``getattr(…, "x_enabled", …)`` or
    ``settings.x_enabled`` / ``_app_settings.x_enabled`` / ``_get_settings().x_enabled``."""
    flags: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "getattr"
            and len(node.args) >= 2
            and isinstance(node.args[1], ast.Constant)
            and isinstance(node.args[1].value, str)
            and node.args[1].value.endswith("_enabled")
        ):
            flags.add(node.args[1].value)
        elif isinstance(node, ast.Attribute) and node.attr.endswith("_enabled"):
            base = node.value
            if (isinstance(base, ast.Name) and base.id in {"settings", "_app_settings"}) or (
                isinstance(base, ast.Call)
                and isinstance(base.func, ast.Name)
                and base.func.id == "_get_settings"
            ):
                flags.add(node.attr)
    return flags


class TestTheGuardCannotRefuseAProductionBoot:
    """The guard runs at boot over the catalogue AS LOADED, and the catalogue is
    built behind feature flags. A manifest gated OFF in the test
    environment would escape the guard in CI and refuse the boot in production
    — the very defect this guard exists to prevent, pointing the other way.
    """

    def test_every_flag_the_registry_reads_is_switched_on(self) -> None:
        """A flag missing here hides its manifests from every full-catalogue guard."""
        read = set().union(
            *(
                _flags_read(path.read_text(encoding="utf-8"))
                for path in REGISTRY_PACKAGE.rglob("*.py")
            )
        )

        assert read, "the reader found no flag at all: it reads nothing"
        assert sorted(read - set(CATALOGUE_FEATURE_FLAGS)) == []

    def test_the_flag_reader_sees_both_spellings(self) -> None:
        source = "\n".join(
            [
                'if getattr(_get_settings(), "frobnicate_enabled", False): pass',
                "if _app_settings.widget_enabled: pass",
                "if settings.other_thing: pass",
            ]
        )
        assert _flags_read(source) == {"frobnicate_enabled", "widget_enabled"}

    def test_every_feature_flag_on_still_boots(self, monkeypatch: pytest.MonkeyPatch) -> None:
        enable_every_catalogue_flag(monkeypatch)

        registry = AgentRegistry(checkpointer=None, store=None)
        initialize_catalogue(registry)
        manifests = registry.list_tool_manifests()

        # Guard against a vacuous pass: the flags must actually have loaded more
        # than the default catalogue, or this test proves nothing.
        assert len(manifests) > 96, f"only {len(manifests)} manifests — flags did not take"
        assert_tool_category_completeness(manifests)

    def test_removing_any_native_declaration_refuses_boot(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        enable_every_catalogue_flag(monkeypatch)
        registry = AgentRegistry(checkpointer=None, store=None)
        initialize_catalogue(registry)
        manifests = [m for m in registry.list_tool_manifests() if not is_third_party_tool(m)]
        assert manifests
        assert all(m.tool_category is not None for m in manifests)
        assert_tool_category_completeness(manifests)

        for manifest in manifests:
            with pytest.raises(AssertionError, match=manifest.name):
                assert_tool_category_completeness([replace(manifest, tool_category=None)])


class TestTheFourWritersAreNowClassified:
    """The behaviour change, stated tool by tool."""

    @pytest.mark.parametrize(
        "name",
        [
            "write_spreadsheet_tool",
            "append_document_text_tool",
            "set_vacation_responder_tool",
        ],
    )
    def test_a_writing_tool_is_a_mutation(self, catalogue: AgentRegistry, name: str) -> None:
        assert tool_is_mutation(name) is True, "it escaped the unconverged-mutation-plan safety net"

    @pytest.mark.parametrize(
        "name",
        [
            "write_spreadsheet_tool",
            "append_document_text_tool",
            "set_vacation_responder_tool",
            "activate_skill_tool",
        ],
    )
    def test_a_side_effecting_tool_is_not_initiative_eligible(
        self, catalogue: AgentRegistry, name: str
    ) -> None:
        manifest = next(m for m in catalogue.list_tool_manifests() if m.name == name)

        assert (
            is_initiative_eligible(manifest) is False
        ), "the initiative phase performs proactive enrichment and is read-only"


class TestTheReadOnlyOnesAreUnchanged:
    """Twelve of the seventeen declare the value they already had."""

    READERS = [
        "brave_news_tool",
        "brave_search_tool",
        "fetch_web_page_tool",
        "read_document_tool",
        "read_spreadsheet_tool",
        "read_skill_resource",
        "unified_web_search_tool",
        "find_availability_tool",
        "delegate_to_sub_agent_tool",
        "compare_steps_to_baseline_tool",
        "compare_heart_rate_to_baseline_tool",
        "detect_health_changes_tool",
    ]

    @pytest.mark.parametrize("name", READERS)
    def test_a_reader_stays_read_only_and_out_of_the_mutation_net(
        self, catalogue: AgentRegistry, name: str
    ) -> None:
        manifest = next(m for m in catalogue.list_tool_manifests() if m.name == name)

        assert get_tool_category(manifest) in ("readonly", "search")
        assert tool_is_mutation(name) is False

    @pytest.mark.parametrize(
        "name",
        ["read_document_tool", "read_spreadsheet_tool", "find_availability_tool"],
    )
    def test_a_reader_without_an_override_stays_initiative_eligible(
        self, catalogue: AgentRegistry, name: str
    ) -> None:
        """Category-derived eligibility, unchanged by the declaration."""
        manifest = next(m for m in catalogue.list_tool_manifests() if m.name == name)

        assert manifest.initiative_eligible is None, "this test covers the derived path"
        assert is_initiative_eligible(manifest) is True

    @pytest.mark.parametrize(
        "name",
        ["brave_search_tool", "fetch_web_page_tool", "unified_web_search_tool"],
    )
    def test_an_explicit_override_still_wins_over_the_category(
        self, catalogue: AgentRegistry, name: str
    ) -> None:
        """These three already opted OUT of the initiative by hand. Declaring
        their category must not quietly opt them back in."""
        manifest = next(m for m in catalogue.list_tool_manifests() if m.name == name)

        assert manifest.initiative_eligible is False
        assert is_initiative_eligible(manifest) is False
