"""What makes a skill key acceptable (ADR-327 amendment 2026-12-04).

A key's name becomes an environment variable of the sandbox, its host a rule of
the egress proxy, its value a secret removed from whatever a command prints.
Each bound here is one the run relies on:

- a name LIA itself sets in the sandbox — the proxy, a trusted CA, the run's
  home — is never a key's: the guard below holds the reserved set to what the
  launchers REALLY set, so a variable added to a launcher is refused the day it
  is added;
- a host is the exact form the proxy matches;
- a value shorter than the scrub searches for is not kept: it would travel and
  never be removed from an output.
"""

from __future__ import annotations

from collections.abc import Callable

import pytest

from src.core.config import get_settings
from src.core.constants import (
    PYTHON_SANDBOX_EGRESS_TOKEN_ENV_PREFIX,
    SKILL_KEY_HEADER_MAX_CHARS,
    SKILL_KEY_NAME_MAX_CHARS,
)
from src.domains.agents.python_sandbox.egress.scrub import SCRUBBED, scrub_secrets
from src.domains.skills.command_sandbox import build_command_argv
from src.domains.skills.executor import EgressSpec, SkillScriptExecutor
from src.domains.skills.keys import (
    MIN_SECRET_CHARS,
    InvalidSkillKey,
    valid_header,
    valid_host,
    valid_name,
    valid_value,
)
from src.domains.skills.sandbox_env import SANDBOX_OWN_ENV

pytestmark = pytest.mark.unit


def _refusal(check: Callable[..., str], *args: object, **kwargs: object) -> tuple[str, str]:
    with pytest.raises(InvalidSkillKey) as caught:
        check(*args, **kwargs)
    return caught.value.field, caught.value.reason


class TestTheName:
    @pytest.mark.parametrize("name", ["NOTION_API_KEY", "X", "A1_B2", " OPENWEATHER_KEY "])
    def test_a_variable_a_command_reads_is_kept_trimmed(self, name: str) -> None:
        assert valid_name(name) == name.strip()

    @pytest.mark.parametrize(
        "name",
        ["", "lower_case", "1LEADING_DIGIT", "WITH-DASH", "WITH SPACE", "É_ACCENT", "A=B", "$(id)"],
    )
    def test_anything_a_shell_would_not_export_as_typed_is_malformed(self, name: str) -> None:
        assert _refusal(valid_name, name) == ("name", "malformed")

    def test_the_longest_name_is_the_columns_width(self) -> None:
        assert valid_name("K" * SKILL_KEY_NAME_MAX_CHARS)
        assert _refusal(valid_name, "K" * (SKILL_KEY_NAME_MAX_CHARS + 1)) == ("name", "malformed")

    @pytest.mark.parametrize("name", sorted(n for n in SANDBOX_OWN_ENV if n.isupper()))
    def test_a_name_lia_sets_in_the_sandbox_is_reserved(self, name: str) -> None:
        """A key named HTTPS_PROXY would replace the proxy with a token."""
        assert _refusal(valid_name, name) == ("name", "reserved")

    @pytest.mark.parametrize(
        "name",
        [
            f"{PYTHON_SANDBOX_EGRESS_TOKEN_ENV_PREFIX}BRAVE_SEARCH",  # a connector's token
            "PATH",
            "LD_PRELOAD",
            "NODE_OPTIONS",
            "NO_PROXY",
            "BASH_ENV",
        ],
    )
    def test_a_name_read_as_configuration_is_reserved(self, name: str) -> None:
        assert _refusal(valid_name, name) == ("name", "reserved")


class TestTheSandboxOwnVariables:
    """The reserved set is what the launchers set, held by the argv they BUILD.

    A variable added to a launcher tomorrow and not reserved fails here: a
    person's key could then be given its name, and would replace it.
    """

    TOKEN = "NOTION_API_KEY"

    @staticmethod
    def _names(argv: list[str]) -> set[str]:
        return {
            argv[index + 1].split("=", 1)[0]
            for index, flag in enumerate(argv[:-1])
            if flag == "--env"
        }

    def _launched(self) -> list[set[str]]:
        """What the four launches set: a command and a script, offline and on the network."""
        # A deployment may leave the sandbox's PYTHONPATH empty: set here, so the
        # variable is seen whatever the environment the suite runs in.
        settings = get_settings().model_copy(
            update={"skills_script_sandbox_pythonpath": "/opt/sandbox"}
        )
        egress = EgressSpec(
            network="n",
            proxy_url="http://proxy:3128",
            ca_volume="ca",
            ca_dir="/ca",
            ca_file="/ca/ca.crt",
            tokens={self.TOKEN: "sbx_token"},
        )
        return [
            self._names(
                build_command_argv(
                    skill_name="s",
                    command="true",
                    container_name="c",
                    budget_seconds=5,
                    text_limit=1024,
                    settings=settings,
                    egress=network,
                )
            )
            for network in (None, egress)
        ] + [
            self._names(
                SkillScriptExecutor._build_sandbox_command(
                    source="pass",
                    skill_name="s",
                    container_name="c",
                    timeout=5,
                    settings=settings,
                    egress=network,
                )
            )
            for network in (None, egress)
        ]

    def test_every_variable_a_launch_sets_is_reserved_but_the_keys_own(self) -> None:
        for names in self._launched():
            assert names - {self.TOKEN} <= SANDBOX_OWN_ENV
        # A key travels under its own name, on a network run alone.
        assert [self.TOKEN in names for names in self._launched()] == [False, True, False, True]

    def test_no_reserved_name_is_one_nothing_sets(self) -> None:
        """A stale entry would refuse a name for no reason."""
        assert SANDBOX_OWN_ENV <= set().union(*self._launched())


class TestTheHost:
    def test_it_is_the_exact_form_the_proxy_matches(self) -> None:
        assert valid_host(" API.Notion.com. ") == "api.notion.com"

    @pytest.mark.parametrize(
        "host",
        [
            "",
            "https://api.notion.com",
            "api.notion.com/v1",
            "api.notion.com:443",
            "10.0.0.1",
            "localhost",
        ],
    )
    def test_an_address_a_port_or_an_ip_is_malformed(self, host: str) -> None:
        assert _refusal(valid_host, host) == ("host", "malformed")


class TestTheHeader:
    @pytest.mark.parametrize("header", ["Authorization", "x-api-key", " X-Subscription-Token "])
    def test_a_header_name_is_kept_as_typed(self, header: str) -> None:
        """The proxy matches it whatever its case (measured 2026-12-04)."""
        assert valid_header(header) == header.strip()

    @pytest.mark.parametrize(
        "header",
        [
            "",
            "Authorization: Bearer",
            "X Api Key",
            "1-Digit",
            "H" * (SKILL_KEY_HEADER_MAX_CHARS + 1),
        ],
    )
    def test_anything_else_is_malformed(self, header: str) -> None:
        assert _refusal(valid_header, header) == ("header_name", "malformed")


class TestTheValue:
    def test_a_paste_loses_the_blanks_around_it(self) -> None:
        assert valid_value("  sk-live-0123456789  \n", max_chars=64) == "sk-live-0123456789"

    @pytest.mark.parametrize(
        ("value", "reason"),
        [
            ("   ", "empty"),
            ("x" * (MIN_SECRET_CHARS - 1), "too_short"),
            ("x" * 65, "too_long"),
            ("first-line\nsecond-line", "malformed"),
            ("tab\tinside-the-key", "malformed"),
        ],
    )
    def test_what_a_header_could_not_carry_or_a_scrub_could_not_find(
        self, value: str, reason: str
    ) -> None:
        assert _refusal(valid_value, value, max_chars=64) == ("value", reason)

    def test_the_shortest_key_kept_is_one_the_output_scrub_removes(self) -> None:
        """The bound is the scrub's own: a kept key is always a searched one."""
        shortest = valid_value("k" * MIN_SECRET_CHARS, max_chars=64)
        assert scrub_secrets(f"the service said {shortest}!", [shortest]) == (
            f"the service said {SCRUBBED}!"
        )
        # One character less is not searched for — which is why it is not kept.
        shorter = "k" * (MIN_SECRET_CHARS - 1)
        assert scrub_secrets(f"echo {shorter}", [shorter]) == f"echo {shorter}"
