"""A skill's keys on the egress path (ADR-298, ADR-327 amendment 2026-12-04).

A person types a key in the screen of ONE skill; a command of that skill carries
it as every credential travels — a per-run token the proxy swaps on one host.
What must hold:

- the key's host is permitted for that run WITHOUT the turn's data, a grant on
  the same host alone widening it, and a stronger status keeps its own rule;
- a key travels only when the command DECLARED its host, under its own variable
  name, and the sandbox is handed the token, never the key;
- its proxy rule swaps the token in the declared header AND in the query — one
  rule, measured on the proxy — and its identity in the run is never a
  connector's.
"""

from __future__ import annotations

from uuid import uuid4

import pytest
import yaml

from src.domains.agents.python_sandbox.egress.hosts import (
    ConnectorHost,
    HostStatus,
    RunKey,
    classify_hosts,
)
from src.domains.agents.python_sandbox.egress.registry import (
    AuthMethod,
    LiveRun,
    RunCredential,
)
from src.domains.agents.python_sandbox.egress.ruleset import RulesetConfig, render_ruleset
from src.domains.agents.python_sandbox.egress.run import (
    NetworkRunPlan,
    decide_hosts,
    plan_network_run,
    skill_key_label,
)
from src.domains.connectors.models import ConnectorType

pytestmark = pytest.mark.unit

BRAVE = ConnectorHost(
    host="api.search.brave.com",
    connector="brave_search",
    auth_method="header",
    auth_name="X-Subscription-Token",
    auth_prefix="",
)
NOTION = RunKey(
    name="NOTION_API_KEY", host="api.notion.com", header_name="Authorization", value="REAL-NOTION"
)
WEATHER = RunKey(
    name="OPENWEATHER_KEY", host="api.openweathermap.org", header_name="X-Api-Key", value="REAL-OW"
)


class _NoConnector:
    """A connector service of an account with no API-key connector."""

    async def is_connector_active(self, user_id: object, connector_type: object) -> bool:
        return False

    async def get_api_key_credentials(self, user_id: object, connector_type: object) -> None:
        return None


class TestTheKeysHostIsPermittedForThatRun:
    def test_it_is_permitted_without_the_turns_data(self) -> None:
        decision = classify_hosts(
            ("api.notion.com", "mystery.example"),
            connectors={},
            operator_hosts=set(),
            grants={},
            key_hosts={"api.notion.com"},
        )
        assert decision.statuses == {
            "api.notion.com": HostStatus.SKILL_KEY,
            "mystery.example": HostStatus.UNKNOWN,
        }
        # A host nobody permitted is still asked about; the key's is not.
        assert decision.unknown == ("mystery.example",)
        # The person typed a key, they did not hand the conversation's files over.
        assert decision.share_turn_data is False

    @pytest.mark.parametrize("with_data", [True, False])
    def test_a_grant_on_the_same_host_decides_the_data(self, with_data: bool) -> None:
        decision = classify_hosts(
            ("api.notion.com",),
            connectors={},
            operator_hosts=set(),
            grants={"api.notion.com": with_data},
            key_hosts={"api.notion.com"},
        )
        assert decision.statuses["api.notion.com"] is HostStatus.GRANT
        assert decision.share_turn_data is with_data

    def test_a_stronger_status_keeps_its_own_rule(self) -> None:
        decision = classify_hosts(
            ("api.search.brave.com", "api.example.org"),
            connectors={"api.search.brave.com": BRAVE},
            operator_hosts={"api.example.org"},
            grants={},
            key_hosts={"api.search.brave.com", "api.example.org"},
        )
        assert list(decision.statuses.values()) == [HostStatus.CONNECTOR, HostStatus.OPERATOR]
        assert decision.share_turn_data is True

    async def test_another_skills_run_asks_about_that_host(self) -> None:
        """The permission is the RUN's: without the skill's keys the host is unknown."""
        gate, user = _NoConnector(), uuid4()
        with_key = await decide_hosts(
            ("api.notion.com",), user_id=user, gate=gate, grants={}, skill_keys=(NOTION,)
        )
        without = await decide_hosts(("api.notion.com",), user_id=user, gate=gate, grants={})
        assert with_key.unknown == ()
        assert without.unknown == ("api.notion.com",)


class TestAKeyTravelsAsAToken:
    async def _plan(self, hosts: tuple[str, ...], keys: tuple[RunKey, ...]) -> NetworkRunPlan:
        gate, user = _NoConnector(), uuid4()
        decision = await decide_hosts(hosts, user_id=user, gate=gate, grants={}, skill_keys=keys)
        return await plan_network_run(
            decision, run_id="run-1", user_id=user, gate=gate, skill_keys=keys
        )

    async def test_under_its_own_name_on_its_own_host(self) -> None:
        plan = await self._plan(("api.notion.com",), (NOTION, WEATHER))

        # The variable the command reads holds an opaque token…
        assert set(plan.spec.tokens) == {"NOTION_API_KEY"}
        token = plan.spec.tokens["NOTION_API_KEY"]
        assert token.startswith("sbx_") and "REAL-NOTION" not in token
        # …the proxy is told where the real key is, never what it is…
        [credential] = plan.run.credentials
        assert (credential.host, credential.token, credential.auth_name) == (
            "api.notion.com",
            token,
            "Authorization",
        )
        assert credential.auth_method == "header_or_query"
        assert credential.secret_path.endswith("/run-1/skillkey__notion_api_key.key")
        assert "REAL-NOTION" not in repr(plan.run) + repr(plan.spec)
        # …and the real key is written for the proxy, and scrubbed from the output.
        assert plan.secrets == {"skillkey__notion_api_key": "REAL-NOTION"}

    async def test_a_key_whose_host_the_command_did_not_declare_stays_home(self) -> None:
        """WEATHER's host is not declared: no token, no rule, no secret file."""
        plan = await self._plan(("api.notion.com",), (WEATHER,))
        assert plan.spec.tokens == {}
        assert plan.run.credentials == ()
        assert plan.secrets == {}

    async def test_two_keys_of_one_host_each_travel(self) -> None:
        other = RunKey(
            name="NOTION_SECOND", host="api.notion.com", header_name="X-Other", value="REAL-2"
        )
        plan = await self._plan(("api.notion.com",), (NOTION, other))
        assert set(plan.spec.tokens) == {"NOTION_API_KEY", "NOTION_SECOND"}
        assert len({c.token for c in plan.run.credentials}) == 2

    def test_a_keys_identity_is_never_a_connectors(self) -> None:
        """Both share the run's secrets directory: a connector named like a key
        would have its real key overwritten."""
        types = {member.value for member in ConnectorType}
        assert skill_key_label("BRAVE_SEARCH") not in types
        assert not any(value.startswith("skillkey__") for value in types)

    def test_the_value_never_shows_in_a_repr(self) -> None:
        assert "REAL-NOTION" not in repr(NOTION)


class TestTheProxyRule:
    def _rule(self, method: AuthMethod) -> dict[str, object]:
        run = LiveRun(
            run_id="r",
            user_id="u",
            hosts=("api.notion.com",),
            credentials=(
                RunCredential(
                    connector="skillkey__notion_api_key",
                    host="api.notion.com",
                    token="sbx_t",
                    auth_method=method,
                    auth_name="Authorization",
                    secret_path="/etc/lia-egress/config/secrets/r/skillkey__notion_api_key.key",
                ),
            ),
        )
        document = yaml.safe_load(render_ruleset([run], RulesetConfig(max_body_bytes=1024)))
        [secrets] = [t for t in document["transforms"] if t["name"] == "secrets"]
        [rule] = secrets["config"]["secrets"]
        return {**rule["replace"], "hosts": [r["host"] for r in rule["rules"]]}

    def test_a_skill_key_is_swapped_in_its_header_and_in_the_query(self) -> None:
        rule = self._rule("header_or_query")
        assert rule["match_headers"] == ["Authorization"]
        assert rule["match_query"] is True
        # On its host alone, and never in a body.
        assert rule["hosts"] == ["api.notion.com"]
        assert rule["match_body"] is False

    @pytest.mark.parametrize(
        ("method", "headers", "query"),
        [("header", ["Authorization"], False), ("query", [], True)],
    )
    def test_a_connectors_one_carrier_is_unchanged(
        self, method: AuthMethod, headers: list[str], query: bool
    ) -> None:
        rule = self._rule(method)
        assert (rule["match_headers"], rule["match_query"]) == (headers, query)

    def test_the_carrier_survives_the_registry_and_an_unknown_one_is_refused(self) -> None:
        run = LiveRun(
            run_id="r",
            user_id="u",
            hosts=("api.notion.com",),
            credentials=(
                RunCredential(
                    connector="skillkey__k",
                    host="api.notion.com",
                    token="sbx_t",
                    auth_method="header_or_query",
                    auth_name="Authorization",
                    secret_path="/p/skillkey__k.key",
                ),
            ),
        )
        stored = run.to_serializable_dict()
        assert LiveRun.from_serializable_dict(stored) == run
        stored["credentials"][0]["auth_method"] = "body"
        with pytest.raises(ValueError, match="unknown auth method"):
            LiveRun.from_serializable_dict(stored)
