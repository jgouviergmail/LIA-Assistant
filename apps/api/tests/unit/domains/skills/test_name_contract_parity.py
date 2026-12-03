"""Anti-drift parity tests (ADR-118, S4).

Three copies of the skill-name contract exist by necessity — the loader
(boot-time scan), the import service (import-time strict validation), and the
sandboxed generator script ``validate_skill.py`` (which cannot import app
modules). These tests pin them together so a change in one place fails CI
instead of silently diverging.

Also pins the generator script's hardcoded ``VALID_AGENTS`` against the
``DOMAIN_REGISTRY`` single source of truth: a renamed/removed agent would
otherwise silently break every generated plan_template, and a NEW agent must
be a conscious decision (either added to the script or to the exclusion list
below).
"""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path
from types import ModuleType

import pytest

from src.core.constants import (
    SKILLS_DESCRIPTION_MAX_LENGTH,
    SKILLS_NAME_MAX_LENGTH,
)
from src.domains.skills import import_service, loader

pytestmark = pytest.mark.unit

# Agents present in DOMAIN_REGISTRY but deliberately NOT offered to generated
# plan_templates. Adding a new agent to the taxonomy without deciding its
# generator exposure fails the parity test below — extend either the script's
# VALID_AGENTS or this list, consciously.
GENERATOR_EXCLUDED_AGENTS = frozenset(
    {
        "devops_agent",  # admin-only in-container CLI
        # A page is asked for in the chat, where it is shown: a skill has its own
        # frames, and a generated plan has no use for a second one (ADR-370).
        "interactive_page_agent",
        "health_agent",  # personal health data, feature-flagged
        "sms_agent",  # private phone archive; no implicit generated-template access
        "news_article_agent",  # Read-only News tools have no generated-template entry yet.
        "sub_agent_agent",  # internal delegation, not a plan-executable domain agent
        # Real paid outbound calls to real people, feature-flagged, HITL-confirmed
        # per call — generated skills must never be able to place phone calls.
        "telephony_agent",
        # Peers program (ADR-180): interpersonal actions toward OTHER USERS
        # (relayed messages, cross-user reads), feature-flagged, draft-confirmed
        # per send — kept out of generated skills until deliberately designed.
        "peer_agent",
        # Workboard (ADR-276): its tools can hand work to ANOTHER account and
        # delete a ticket with its whole history. Same reasoning as the peers
        # program — a generated skill is text a model wrote, and this surface
        # is too young to be handed to one. Revisit deliberately.
        "ticket_agent",
        # Account configuration includes consent and layout changes. Keep the
        # setting surface outside generated templates until a bounded permission
        # review deliberately defines its exposure; interactive runtime is unchanged.
        "setting_agent",
        # Media (ADR-401): a young surface behind MEDIA_ENABLED (off by default), whose
        # cinema rides the instance's TMDB key and whose watchlist write is a two-way
        # act. A generated template reaches it once its tools have a deliberate entry
        # in tool-catalogue.md, as the ticket surface will.
        "broadcast_agent",
        "film_agent",
        "series_agent",  # Same Media policy: no generated-template catalogue entry yet.
    }
)


def _find_validator_script() -> Path | None:
    """Locate the generator's validate_skill.py from any checkout/mount layout."""
    for parent in Path(__file__).resolve().parents:
        candidate = parent / "data" / "skills" / "system" / "skill-generator"
        script = candidate / "scripts" / "validate_skill.py"
        if script.is_file():
            return script
    return None


def _load_validator_module() -> ModuleType:
    script = _find_validator_script()
    if script is None:
        pytest.skip("skill-generator validate_skill.py not found in this checkout")
    spec = importlib.util.spec_from_file_location("skill_validator_under_test", script)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestNameContractParity:
    def test_loader_and_import_service_patterns_match(self) -> None:
        assert loader.SKILL_NAME_PATTERN.pattern == import_service._SKILL_NAME_PATTERN.pattern

    def test_validator_script_pattern_matches(self) -> None:
        validator = _load_validator_module()
        assert validator.NAME_PATTERN.pattern == import_service._SKILL_NAME_PATTERN.pattern

    def test_reserved_prefixes_match(self) -> None:
        validator = _load_validator_module()
        assert set(validator.RESERVED_PREFIXES) == set(import_service._RESERVED_PREFIXES)

    def test_length_limits_match_constants(self) -> None:
        validator = _load_validator_module()
        assert validator.NAME_MAX_LENGTH == SKILLS_NAME_MAX_LENGTH
        assert validator.DESCRIPTION_MAX_LENGTH == SKILLS_DESCRIPTION_MAX_LENGTH


class TestValidAgentsParity:
    def _taxonomy_agents(self) -> set[str]:
        from src.domains.agents.registry.domain_taxonomy import DOMAIN_REGISTRY

        return {agent for domain in DOMAIN_REGISTRY.values() for agent in domain.agent_names}

    def test_every_validator_agent_exists_in_taxonomy(self) -> None:
        """A renamed/removed agent must fail here, not in silent generation errors."""
        validator = _load_validator_module()
        unknown = set(validator.VALID_AGENTS) - self._taxonomy_agents()
        assert not unknown, (
            f"validate_skill.py VALID_AGENTS references agents absent from "
            f"DOMAIN_REGISTRY: {sorted(unknown)} — update the script"
        )

    def test_new_taxonomy_agents_are_consciously_classified(self) -> None:
        """Every taxonomy agent is either generator-exposed or explicitly excluded."""
        validator = _load_validator_module()
        unclassified = (
            self._taxonomy_agents() - set(validator.VALID_AGENTS) - GENERATOR_EXCLUDED_AGENTS
        )
        assert not unclassified, (
            f"New agents in DOMAIN_REGISTRY not classified for the skill generator: "
            f"{sorted(unclassified)} — add them to validate_skill.py VALID_AGENTS "
            f"(and tool-catalogue.md) or to GENERATOR_EXCLUDED_AGENTS in this test"
        )

    @pytest.mark.parametrize(
        ("agent", "tool", "valid"),
        [
            ("setting_agent", "update_lia_preferences_tool", False),
            ("sms_agent", "list_sms_tool", False),
            ("contact_agent", "get_contacts_tool", True),
        ],
    )
    def test_generated_templates_keep_unapproved_sensitive_domains_out_of_the_tool_offer(
        self,
        agent: str,
        tool: str,
        valid: bool,
    ) -> None:
        validator = _load_validator_module()
        content = f"""---
name: configuration-oracle
description: Checks the reviewed generated-template tool scope.
plan_template:
  steps:
    - step_id: step_1
      step_type: TOOL
      agent_name: {agent}
      tool_name: {tool}
---
Perform the declared step.
"""
        result = validator.validate_skill(content)
        assert result["valid"] is valid
        if not valid:
            assert any(agent in error for error in result["errors"])


class TestStepTypeParity:
    """The skill generator names the step types a template can run, and only those.

    Four copies had drifted apart (ADR-346 amendment): the runtime ran TOOL
    steps from a template, the skill guide offered REPLAN and HUMAN, the
    generator's specification and validator PARALLEL and RESPONSE. A copy that
    names a type the runtime refuses sends the model writing the skill to a
    template that never runs as written. The guide's own guard is
    ``test_skill_guide_step_types_sync.py``.
    """

    @staticmethod
    def _runtime_types() -> set[str]:
        from src.domains.agents.services.planner.strategies.skill_bypass import (
            TEMPLATE_STEP_TYPES,
        )

        return {step_type.value for step_type in TEMPLATE_STEP_TYPES}

    @staticmethod
    def _named_types(text: str) -> set[str]:
        """Upper-case identifiers of three letters or more, the way a type is spelled."""
        return set(re.findall(r"(?<![A-Za-z])[A-Z][A-Z_]{2,}(?![A-Za-z])", text))

    def test_the_generator_validates_exactly_what_a_template_runs(self) -> None:
        validator = _load_validator_module()
        assert set(validator.VALID_STEP_TYPES) == self._runtime_types()

    def test_the_generator_specification_names_the_same_types(self) -> None:
        script = _find_validator_script()
        if script is None:
            pytest.skip("skill-generator not found in this checkout")
        spec = script.parents[1] / "references" / "format-specification.md"
        lines = [
            line
            for line in spec.read_text(encoding="utf-8").splitlines()
            if line.lstrip().startswith("step_type:")
        ]
        assert len(lines) == 1, "the specification declares step_type exactly once"
        assert self._named_types(lines[0]) == self._runtime_types()
