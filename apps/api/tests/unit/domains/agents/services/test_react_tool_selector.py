"""Tests for ReactToolSelector — user MCP tool inclusion and HITL parity.

Regression guard for the ReAct/pipeline asymmetry: user MCP tools live only in
``user_mcp_tools_ctx`` (not the global registry), so the selector must resolve
them via the shared resolver and must read their HITL flag from the in-hand
manifest (the agent_registry does not know user MCP tools).
"""

from types import SimpleNamespace
from uuid import UUID

from langchain_core.tools import StructuredTool

from src.core.config import settings
from src.core.constants import MCP_ITERATIVE_TASK_SUFFIX, MCP_USER_TOOL_NAME_PREFIX
from src.core.context import (
    UserMCPToolsContext,
    request_tool_manifests_ctx,
    user_mcp_tools_ctx,
)
from src.domains.agents.registry.catalogue import ToolManifest
from src.domains.agents.services.react_tool_selector import ReactToolSelector
from src.domains.agents.tools.mcp_react_tools import mcp_user_server_task_tool
from src.infrastructure.mcp.confirmation import (
    StoredToolChoice,
    ToolChoice,
    declaration_fingerprint,
    resolve_tool_confirmation,
)
from src.infrastructure.mcp.registration import (
    build_mcp_react_task_manifest,
    build_mcp_tool_manifest,
)
from src.infrastructure.mcp.task_identity import bind_task_identity
from src.infrastructure.mcp.user_tool_adapter import UserMCPToolAdapter
from src.infrastructure.observability.metrics_react import (
    react_tool_selector_capped_total,
    react_tools_resolved,
)

_SERVER_ID = UUID("770baa3e-1111-2222-3333-444455556666")
_SERVER_PREFIX = str(_SERVER_ID)[:8]
_TASK_TOOL_NAME = f"{MCP_USER_TOOL_NAME_PREFIX}_{_SERVER_PREFIX}{MCP_ITERATIVE_TASK_SUFFIX}"


def _make_user_adapter(
    tool_name: str, *, app_resource_uri: str | None = None
) -> UserMCPToolAdapter:
    return UserMCPToolAdapter.from_discovered_tool(
        server_id=_SERVER_ID,
        user_id=UUID(int=1),
        server_name="atars",
        tool_name=tool_name,
        description=f"User MCP tool {tool_name}",
        input_schema={"type": "object", "properties": {}},
        app_resource_uri=app_resource_uri,
    )


def _manifest(name: str, *, hitl: bool, agent: str = "mcp_atars_agent") -> ToolManifest:
    return build_mcp_tool_manifest(
        name,
        agent,
        name,
        "User MCP fixture contract",
        {"type": "object", "properties": {}},
        [],
        hitl,
        mcp_origin="user",
        mcp_server_key=str(_SERVER_ID),
    )


def _task_manifest(*, hitl: bool) -> ToolManifest:
    return build_mcp_react_task_manifest(
        _TASK_TOOL_NAME,
        "mcp_atars_agent",
        "atars",
        "User MCP fixture delegation",
        [],
        [],
        hitl,
        mcp_origin="user",
        mcp_server_key=str(_SERVER_ID),
    )


def _task_instance(
    *,
    name: str = _TASK_TOOL_NAME,
    server_id: UUID = _SERVER_ID,
    server_name: str = "atars",
) -> StructuredTool:
    if not isinstance(mcp_user_server_task_tool, StructuredTool):
        raise TypeError("MCP fixture delegation requires a StructuredTool")
    task = mcp_user_server_task_tool.model_copy(
        update={
            "name": name,
            "metadata": {
                "mcp_origin": "user",
                "mcp_server_key": str(server_id),
                "mcp_server_name": server_name,
            },
        }
    )
    return bind_task_identity(
        task, {"server_name": server_name, "server_id_prefix": str(server_id)[:8]}
    )


class TestReactToolSelectorUserMCP:
    """User MCP tools must be selectable in ReAct mode (pipeline parity)."""

    def test_user_mcp_tool_is_selected_not_skipped(self) -> None:
        """A user MCP tool present only in the ContextVar must be wrapped, not dropped."""
        adapter = _make_user_adapter("get_indicator")
        manifest = _manifest(adapter.name, hitl=False)

        ctx = UserMCPToolsContext()
        ctx.tool_instances[adapter.name] = adapter
        ctx.tool_manifests = [manifest]

        man_token = request_tool_manifests_ctx.set([manifest])
        ctx_token = user_mcp_tools_ctx.set(ctx)
        try:
            wrapped, hitl_map = ReactToolSelector().select(intelligence=None)
        finally:
            user_mcp_tools_ctx.reset(ctx_token)
            request_tool_manifests_ctx.reset(man_token)

        assert adapter.name in {t.name for t in wrapped}
        assert adapter.name in hitl_map

    def test_user_mcp_hitl_read_from_manifest(self) -> None:
        """HITL flag must come from the manifest (agent_registry has no user MCP)."""
        adapter = _make_user_adapter("delete_data")
        manifest = _manifest(adapter.name, hitl=True)

        ctx = UserMCPToolsContext()
        ctx.tool_instances[adapter.name] = adapter
        ctx.tool_manifests = [manifest]

        man_token = request_tool_manifests_ctx.set([manifest])
        ctx_token = user_mcp_tools_ctx.set(ctx)
        try:
            wrapped, hitl_map = ReactToolSelector().select(intelligence=None)
        finally:
            user_mcp_tools_ctx.reset(ctx_token)
            request_tool_manifests_ctx.reset(man_token)

        assert hitl_map.get(adapter.name) is True
        wrapper = next(t for t in wrapped if t.name == adapter.name)
        assert wrapper.hitl_required is True


class TestReactIterativeExpansion:
    """In ReAct, iterative user MCP servers expose individual tools AND the
    task tool.

    The expansion used to REPLACE the task tool ("option B"), which removed
    the only delegation affordance. Measured 2026-09-02 on GitHub
    (`.../mcp/x/repos/readonly`, public-repo tools only): asked for "my
    repos", the ReAct model — seeing only per-repo tools that all demand an
    owner — rationally asked the user for their username, while the pipeline,
    which keeps the task tool, delegated to the sub-agent and answered fine.
    Individual tools give the model descriptions to match on; the task tool
    gives it a sub-agent to delegate identity- or multi-step asks to. Both.

    Exception: MCP App servers (tools with app_resource_uri) keep ONLY the
    opaque task tool, because they need the dedicated MCP-app prompt + model.
    """

    def test_iterative_data_server_binds_individual_tools_and_task_tool(self) -> None:
        """A non-App iterative server: individual tools AND the task tool."""
        ind1 = _make_user_adapter("get_indicator")
        ind2 = _make_user_adapter("get_signal_summary")
        task_manifest = _task_manifest(hitl=False)

        ctx = UserMCPToolsContext()
        ctx.tool_instances[_TASK_TOOL_NAME] = _task_instance()
        ctx.tool_instances[ind1.name] = ind1
        ctx.tool_instances[ind2.name] = ind2
        ctx.tool_manifests = [task_manifest]

        man_token = request_tool_manifests_ctx.set([task_manifest])
        ctx_token = user_mcp_tools_ctx.set(ctx)
        try:
            wrapped, hitl_map = ReactToolSelector().select(intelligence=None)
        finally:
            user_mcp_tools_ctx.reset(ctx_token)
            request_tool_manifests_ctx.reset(man_token)

        names = {t.name for t in wrapped}
        assert ind1.name in names
        assert ind2.name in names
        assert _TASK_TOOL_NAME in names  # the delegation affordance survives

    def test_iterative_app_server_keeps_task_tool(self) -> None:
        """An MCP App iterative server keeps the task tool, individual tools hidden."""
        app_tool = _make_user_adapter("create_view", app_resource_uri="ui://widget")
        task_instance = _task_instance()
        task_manifest = _task_manifest(hitl=False)

        ctx = UserMCPToolsContext()
        ctx.tool_instances[_TASK_TOOL_NAME] = task_instance
        ctx.tool_instances[app_tool.name] = app_tool
        ctx.tool_manifests = [task_manifest]

        man_token = request_tool_manifests_ctx.set([task_manifest])
        ctx_token = user_mcp_tools_ctx.set(ctx)
        try:
            wrapped, hitl_map = ReactToolSelector().select(intelligence=None)
        finally:
            user_mcp_tools_ctx.reset(ctx_token)
            request_tool_manifests_ctx.reset(man_token)

        names = {t.name for t in wrapped}
        assert _TASK_TOOL_NAME in names  # app server keeps the task tool
        assert app_tool.name not in names  # individual app tools stay hidden

    def test_the_manifest_s_shape_decides_not_the_flag_at_call_time(self, monkeypatch) -> None:
        """Spec 2026-10-30 D4: the shape is resolved once, by the manifest's builder.

        A server that chose its dedicated agent keeps it even while the instance
        default says otherwise — the selector never reads the flag.
        """
        ind1 = _make_user_adapter("get_indicator")
        task_manifest = build_mcp_react_task_manifest(
            _TASK_TOOL_NAME,
            "mcp_atars_agent",
            "atars",
            "User MCP fixture delegation",
            [],
            [],
            False,
            mcp_origin="user",
            mcp_server_key=str(_SERVER_ID),
            react_expand=False,
        )
        monkeypatch.setattr(settings, "react_mcp_expand_iterative_enabled", True)
        ctx = UserMCPToolsContext()
        ctx.tool_instances[_TASK_TOOL_NAME] = _task_instance()
        ctx.tool_instances[ind1.name] = ind1
        ctx.tool_manifests = [task_manifest]

        man_token = request_tool_manifests_ctx.set([task_manifest])
        ctx_token = user_mcp_tools_ctx.set(ctx)
        try:
            wrapped, _hitl_map = ReactToolSelector().select(intelligence=None)
        finally:
            user_mcp_tools_ctx.reset(ctx_token)
            request_tool_manifests_ctx.reset(man_token)

        names = {t.name for t in wrapped}
        assert _TASK_TOOL_NAME in names
        assert ind1.name not in names

    def test_expansion_disabled_keeps_task_tool(self, monkeypatch) -> None:
        """With the feature flag off, the iterative task tool is kept (no expansion)."""
        monkeypatch.setattr(settings, "react_mcp_expand_iterative_enabled", False)

        ind1 = _make_user_adapter("get_indicator")
        task_instance = _task_instance()
        task_manifest = _task_manifest(hitl=False)

        ctx = UserMCPToolsContext()
        ctx.tool_instances[_TASK_TOOL_NAME] = task_instance
        ctx.tool_instances[ind1.name] = ind1
        ctx.tool_manifests = [task_manifest]

        man_token = request_tool_manifests_ctx.set([task_manifest])
        ctx_token = user_mcp_tools_ctx.set(ctx)
        try:
            wrapped, _hitl_map = ReactToolSelector().select(intelligence=None)
        finally:
            user_mcp_tools_ctx.reset(ctx_token)
            request_tool_manifests_ctx.reset(man_token)

        names = {t.name for t in wrapped}
        assert _TASK_TOOL_NAME in names  # flag off → task tool kept
        assert ind1.name not in names  # individual tools NOT exposed


class TestReactToolSelectorCapPriority:
    """The max_tools cap must sacrifice generic tools, never the detected domains' tools.

    Regression guard for the blind positional truncation that silently dropped
    e.g. calendar tools on a calendar query when user-MCP expansion pushed the
    resolved count over ``react_agent_max_tools`` (observed 2026-07-08: 102
    resolved → 100 kept, dropped names unlogged, model hallucinated events).
    """

    @staticmethod
    def _setup_three_tools() -> tuple[list[ToolManifest], UserMCPToolsContext]:
        """Three resolvable tools; the DOMAIN tool (event_agent) is LAST."""
        generic_1 = _make_user_adapter("generic_alpha")
        generic_2 = _make_user_adapter("generic_beta")
        event_tool = _make_user_adapter("calendar_get_events")

        manifests = [
            _manifest(generic_1.name, agent="web_search_agent", hitl=False),
            _manifest(generic_2.name, agent="wikipedia_agent", hitl=True),
            _manifest(event_tool.name, agent="event_agent", hitl=False),
        ]
        ctx = UserMCPToolsContext()
        for adapter in (generic_1, generic_2, event_tool):
            ctx.tool_instances[adapter.name] = adapter
        ctx.tool_manifests = manifests
        return manifests, ctx

    def test_cap_preserves_detected_domain_tools(self, monkeypatch) -> None:
        """Over the cap, the detected domain's tool survives even when listed last."""
        monkeypatch.setattr(settings, "react_agent_max_tools", 2)
        manifests, ctx = self._setup_three_tools()
        intelligence = SimpleNamespace(domains=["event"])

        man_token = request_tool_manifests_ctx.set(manifests)
        ctx_token = user_mcp_tools_ctx.set(ctx)
        try:
            wrapped, hitl_map = ReactToolSelector().select(intelligence=intelligence)
        finally:
            user_mcp_tools_ctx.reset(ctx_token)
            request_tool_manifests_ctx.reset(man_token)

        names = [t.name for t in wrapped]
        assert len(names) == 2
        assert manifests[2].name in names  # event_agent tool survived the cap
        assert manifests[1].name not in names  # last generic tool sacrificed
        assert set(hitl_map) == set(names)  # hitl_map stays consistent post-cap

    def test_under_cap_keeps_all_tools_in_original_order(self, monkeypatch) -> None:
        """Under the cap, nothing is dropped and the original order is untouched."""
        monkeypatch.setattr(settings, "react_agent_max_tools", 10)
        manifests, ctx = self._setup_three_tools()
        intelligence = SimpleNamespace(domains=["event"])

        man_token = request_tool_manifests_ctx.set(manifests)
        ctx_token = user_mcp_tools_ctx.set(ctx)
        try:
            wrapped, _hitl_map = ReactToolSelector().select(intelligence=intelligence)
        finally:
            user_mcp_tools_ctx.reset(ctx_token)
            request_tool_manifests_ctx.reset(man_token)

        assert [t.name for t in wrapped] == [m.name for m in manifests]

    def test_cap_without_intelligence_still_truncates(self, monkeypatch) -> None:
        """No intelligence → no priority set; the cap still applies (legacy behavior)."""
        monkeypatch.setattr(settings, "react_agent_max_tools", 2)
        manifests, ctx = self._setup_three_tools()

        man_token = request_tool_manifests_ctx.set(manifests)
        ctx_token = user_mcp_tools_ctx.set(ctx)
        try:
            wrapped, _hitl_map = ReactToolSelector().select(intelligence=None)
        finally:
            user_mcp_tools_ctx.reset(ctx_token)
            request_tool_manifests_ctx.reset(man_token)

        assert [t.name for t in wrapped] == [manifests[0].name, manifests[1].name]


class TestDestructiveHintForcesConfirmation:
    """Iterative expansion preserves each tool's resolved permission.

    A follow-declarations strategy permits explicitly non-destructive tools.
    Unknown effects still ask unless a valid per-tool choice grants authority.
    """

    @staticmethod
    def _adapter(tool_name: str, annotations: dict[str, object] | None) -> UserMCPToolAdapter:
        return UserMCPToolAdapter.from_discovered_tool(
            server_id=_SERVER_ID,
            user_id=UUID(int=1),
            server_name="era",
            tool_name=tool_name,
            description=f"User MCP tool {tool_name}",
            input_schema={"type": "object", "properties": {}},
            annotations=annotations,
        )

    def _select(
        self,
        adapters: list[UserMCPToolAdapter],
        *,
        server_hitl: bool,
        choices: dict[str, StoredToolChoice] | None = None,
    ) -> dict[str, bool]:
        task_manifest = _task_manifest(hitl=server_hitl)
        ctx = UserMCPToolsContext()
        ctx.tool_instances[_TASK_TOOL_NAME] = _task_instance(server_name="era")
        for adapter in adapters:
            ctx.tool_instances[adapter.name] = adapter
            # Carry the same resolved permission as user_context's registration.
            permission = resolve_tool_confirmation(
                server_hitl,
                (choices or {}).get(adapter.name),
                {
                    "annotations": adapter.annotations,
                    "input_schema": {"type": "object", "properties": {}},
                },
                follow_declarations=not server_hitl,
            )
            ctx.reactive_tool_manifests[adapter.name] = build_mcp_tool_manifest(
                adapter.name,
                "mcp_era_agent",
                adapter.name,
                adapter.description,
                {"type": "object", "properties": {}},
                [],
                permission.hitl_required,
                annotations=adapter.annotations,
                mcp_origin="user",
                mcp_server_key=str(_SERVER_ID),
                standing_approval=permission.standing_approval,
            )
        ctx.tool_manifests = [task_manifest]

        man_token = request_tool_manifests_ctx.set([task_manifest])
        ctx_token = user_mcp_tools_ctx.set(ctx)
        try:
            _wrapped, hitl_map = ReactToolSelector().select(intelligence=None)
        finally:
            user_mcp_tools_ctx.reset(ctx_token)
            request_tool_manifests_ctx.reset(man_token)
        return hitl_map

    def test_a_declared_destructive_tool_is_confirmed_even_when_the_server_is_not(self) -> None:
        forget = self._adapter("knowledge__forget", {"destructive_hint": True})
        listing = self._adapter("accounts__list_financial_accounts", {"read_only_hint": True})

        hitl_map = self._select([forget, listing], server_hitl=False)

        assert hitl_map[forget.name] is True, "a destructive tool must be confirmed"
        assert hitl_map[listing.name] is False, "the selected strategy permits declared reads"

    def test_the_selected_strategy_permits_explicitly_additive_updates(self) -> None:
        """The owner's permission survives iterative expansion."""
        remember = self._adapter(
            "knowledge__remember", {"read_only_hint": False, "destructive_hint": False}
        )
        assert self._select([remember], server_hitl=False)[remember.name] is False

    def test_a_read_only_claim_never_removes_a_confirmation(self) -> None:
        """The untrusted direction: a server cannot talk its way out of HITL."""
        tool = self._adapter("accounts__manage_account", {"read_only_hint": True})
        assert self._select([tool], server_hitl=True)[tool.name] is True

    def test_a_server_with_confirmation_on_is_unchanged(self) -> None:
        tool = self._adapter("knowledge__forget", {"destructive_hint": True})
        assert self._select([tool], server_hitl=True)[tool.name] is True

    def test_a_tool_without_hints_still_asks(self) -> None:
        tool = self._adapter("accounts__list_financial_accounts", None)
        assert self._select([tool], server_hitl=False)[tool.name] is True

    def test_a_valid_never_choice_permits_a_tool_without_hints(self) -> None:
        tool = self._adapter("accounts__list_financial_accounts", None)
        choice = StoredToolChoice(
            ToolChoice.NEVER,
            declaration_fingerprint(
                {
                    "annotations": None,
                    "input_schema": {"type": "object", "properties": {}},
                }
            ),
        )
        assert (
            self._select([tool], server_hitl=True, choices={tool.name: choice})[tool.name] is False
        )


class TestReactToolSelectorCapObservability:
    """ADR-256 B: what the cap drops must be a series, not only a log line.

    Up to 896 tools can resolve against a cap of 100 (96 native + 20 MCP servers
    x 40 tools). A ``logger.warning`` says it happened once; it never says how
    often, nor how close to the cap a healthy turn runs.
    """

    @staticmethod
    def _capped_value() -> float:
        return react_tool_selector_capped_total._value.get()

    @staticmethod
    def _resolved_count() -> float:
        return react_tools_resolved._sum.get()

    def _select_n(self, n: int, *, cap: int) -> int:
        adapters = [_make_user_adapter(f"tool_{i}") for i in range(n)]
        ctx = UserMCPToolsContext()
        manifests = []
        for adapter in adapters:
            ctx.tool_instances[adapter.name] = adapter
            manifests.append(_manifest(adapter.name, hitl=False))
        ctx.tool_manifests = manifests

        original_cap = settings.react_agent_max_tools
        settings.react_agent_max_tools = cap
        man_token = request_tool_manifests_ctx.set(manifests)
        ctx_token = user_mcp_tools_ctx.set(ctx)
        try:
            wrapped, _ = ReactToolSelector().select(intelligence=None)
        finally:
            user_mcp_tools_ctx.reset(ctx_token)
            request_tool_manifests_ctx.reset(man_token)
            settings.react_agent_max_tools = original_cap
        return len(wrapped)

    def test_the_cap_biting_increments_a_counter(self) -> None:
        before = self._capped_value()
        kept = self._select_n(3, cap=2)
        assert kept == 2, "the cap must still truncate"
        assert self._capped_value() == before + 1

    def test_a_turn_under_the_cap_does_not_increment_it(self) -> None:
        before = self._capped_value()
        kept = self._select_n(2, cap=5)
        assert kept == 2
        assert self._capped_value() == before

    def test_the_resolved_count_is_observed_even_when_the_cap_does_not_bite(self) -> None:
        """The distribution BEFORE the cap bites is what says the cap is too low.

        A counter of cap events only fires once the damage is done; the histogram
        shows a deployment creeping towards its ceiling.
        """
        before = self._resolved_count()
        self._select_n(2, cap=5)
        assert self._resolved_count() == before + 2
