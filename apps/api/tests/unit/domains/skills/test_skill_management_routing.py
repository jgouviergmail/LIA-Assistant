"""Who a request about skills is for: the settings, or the skill that writes them (ADR-327).

The query analyzer decides on two texts: the ``setting`` domain's description and
each skill's own. Neither said that an installed skill is the settings' to manage,
and the generator's promised an install: « installe la compétence que tu viens de me
proposer » went to the generator, which wrote the skill again (measured 2026-12-24:
twelve times out of twelve, and none once both texts said it).

How the analyzer READS them is measured on a real model, never here
(``task skills:detection:measure``). What is held here is that they keep saying what
the code does.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from src.core.application_tools import APPLICATION_TOOL_NAMES
from src.domains.agents.registry.domain_taxonomy import DOMAIN_REGISTRY
from src.domains.agents.services.analysis.query_analysis_schemas import QueryAnalysisOutput
from src.domains.skills.loader import parse_skill_file
from tests._repo_paths import repo_root_or_skip

pytestmark = pytest.mark.unit

GENERATOR_DIR = repo_root_or_skip() / "data" / "skills" / "system" / "skill-generator"

#: What the ``setting`` domain says it does to a skill, and the operation that does it.
MANAGED_BY = {
    "installing a skill": "install_lia_skill_proposal_tool",
    "from the skill library": "install_lia_library_skill_tool",
    "enabling": "update_lia_skill_settings_tool",
    "disabling": "update_lia_skill_settings_tool",
    "deleting": "delete_lia_skill_tool",
    "listing skills": "get_lia_skills_tool",
}

#: A click, in the six languages the gallery describes a skill in.
CLICK = {"fr": "clic", "en": "click", "es": "clic", "de": "klick", "it": "clic", "zh": "一键"}


@pytest.fixture(scope="module")
def generator() -> dict[str, Any]:
    skill = parse_skill_file(GENERATOR_DIR / "SKILL.md")
    assert skill is not None, "skill-generator: no readable SKILL.md"
    return skill


@pytest.mark.parametrize(("said", "operation"), sorted(MANAGED_BY.items()))
def test_the_settings_say_what_they_do_to_a_skill(said: str, operation: str) -> None:
    assert said in DOMAIN_REGISTRY["setting"].description
    assert operation in APPLICATION_TOOL_NAMES, "said, and served by no operation"


def test_the_settings_say_where_managing_a_skill_stops() -> None:
    """A skill to switch off is named, not asked for; writing one is not the settings'.

    Without the first bound, « désactive la compétence briefing-quotidien » named that
    skill beside the settings nineteen times out of forty, and a skill that carries its
    own plan is then RUN; with it, never in nineteen (measured 2026-12-25).
    """
    description = DOMAIN_REGISTRY["setting"].description

    assert "leaves skill_name null" in description
    assert "skill_name" in QueryAnalysisOutput.model_fields, "a field the analyzer fills"
    assert "NOT for writing a skill" in description


def test_the_generator_says_it_touches_no_domain(generator: dict[str, Any]) -> None:
    """The prompt's own rule for a skill that is the whole answer: no domain beside it.

    Without it, « modifie ma compétence » brought the settings beside the generator
    as soon as they said they manage skills (six times out of six).
    """
    assert "touches no functional domain" in generator["description"]


def test_no_description_of_the_generator_promises_a_click(generator: dict[str, Any]) -> None:
    """A messaging channel or a linked device draws no card: there is nothing to click."""
    translations = json.loads((GENERATOR_DIR / "translations.json").read_text("utf-8"))

    assert CLICK["en"] not in generator["description"].lower()
    assert set(translations) == set(CLICK)
    promised = [lang for lang, word in CLICK.items() if word in translations[lang].lower()]
    assert promised == []
