"""What an instance references, and that every correction asks the same door.

The catalogue correction never stops offering a model something still names. What names a
model is read from the INSTANCE: its configuration overrides, the slots' code defaults, its
failover chain as its own environment sets it, and every model a variable pins. The first
correction read the failover chain's code default instead; the day that default moved to a
model's new name, an instance still naming the old one would have lost its row — and one target
of its failover chain with it.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from scripts.llm_catalogue.write_correction import last_correction
from src.core.config import settings
from src.core.constants import FALLBACK_MODELS_DEFAULT
from src.domains.llm_config.constants import LLM_DEFAULTS
from src.infrastructure.llm.catalogue.references import (
    NAMED_IN_THE_DATABASE,
    models_an_instance_references,
    models_named_outside_the_database,
    models_named_under,
)
from tests.unit.test_no_deprecated_model_referenced_guard import DIRECT_MODEL_DEFAULTS

pytestmark = pytest.mark.unit

_VERSIONS = Path(__file__).resolve().parents[5] / "alembic" / "versions"
#: The decision a correction applies (``sync_diff``), and the door its references come through.
_THE_PLAN = "plan_correction"
_THE_DOOR = "models_an_instance_references"
#: What the first correction read in the door's place.
_THE_CODE_S_OWN_CHAIN = "FALLBACK_MODELS_DEFAULT"


def _outside(fallback_models: str = "", **environ: str) -> frozenset[str]:
    return models_named_outside_the_database(
        configured={"fallback_models": fallback_models}, environ=environ
    )


def test_a_variable_that_pins_a_model_names_it() -> None:
    named = models_named_under(
        {"TELEPHONY_AGENT_MODEL": " pinned-model ", "LOG_LEVEL": "debug", "EMPTY_MODEL": "  "}
    )

    assert named == frozenset({"pinned-model"})


def test_a_setting_that_names_a_model_names_it() -> None:
    """The instance's resolved settings: a code default it never overrode included."""
    named = models_named_under(
        {
            "memory_embedding_model": "an-embedding-model",
            "fallback_models": "first-of-a-chain, second-of-a-chain",
            "voice_stt_model_path": "/models/a-file-not-a-model",
            "llm_request_timeout": 30,
            "remodelled": "not-a-model-either",
            "unset_model": None,
        }
    )

    assert named == frozenset({"an-embedding-model", "first-of-a-chain", "second-of-a-chain"})


def test_a_constant_of_the_code_that_names_a_model_names_it() -> None:
    """A default the code calls directly sits in no slot and in no setting."""
    named = models_named_under(
        {
            "SOME_STT_MODEL_DEFAULT": "a-transcriber",
            "SOME_LIVE_DEFAULT_MODEL": "a-live-model",
            "SOME_CHAIN_MODELS_DEFAULT": "first, second",
            "SOME_REALTIME_MODELS": ("one-of-several", "another"),
            "SOME_STT_MODEL_PATH_DEFAULT": "/models/a-file-not-a-model",
            "SOME_LIVE_MODEL_PREFIX": "a-prefix-not-a-model",
            "SOME_MODEL_DEFAULT_MAX_OUTPUT_TOKENS": 4096,
        }
    )

    assert named == frozenset(
        {"a-transcriber", "a-live-model", "first", "second", "one-of-several", "another"}
    )


@pytest.mark.parametrize(
    "model", [model for _, model in DIRECT_MODEL_DEFAULTS.values()], ids=list(DIRECT_MODEL_DEFAULTS)
)
def test_every_default_the_code_calls_directly_is_referenced(model: str) -> None:
    """The live voice, a transcription: a call that no slot and no setting would show."""
    assert model.removeprefix("models/") in _outside()


def test_a_model_spelled_as_an_sdk_resource_is_referenced_under_its_catalogue_name() -> None:
    """A Gemini setting may say ``models/<name>``; the catalogue row says ``<name>``."""
    named = models_named_under({"MEMORY_EMBEDDING_MODEL": " models/an-embedding-model ,models/"})

    assert named == frozenset({"models/an-embedding-model", "an-embedding-model", "models/"})


def test_the_instance_s_own_failover_chain_is_referenced() -> None:
    """The chain an environment sets, not the one the code would default to."""
    assert {"theirs-first", "theirs-second"} <= _outside(" theirs-first , theirs-second ,")


def test_the_code_s_failover_default_is_referenced_too() -> None:
    """A doubt keeps: an instance that sets no chain runs the default."""
    defaults = {part.strip() for part in FALLBACK_MODELS_DEFAULT.split(",") if part.strip()}

    assert defaults and defaults <= _outside("theirs-only")


def test_every_slot_s_default_model_is_referenced() -> None:
    defaults = {config.model for config in LLM_DEFAULTS.values() if config.model}

    assert defaults and defaults <= _outside()


def test_a_model_an_environment_variable_pins_is_referenced() -> None:
    assert "pinned-model" in _outside(SOME_AGENT_MODEL="pinned-model")


def test_nothing_empty_is_ever_a_reference() -> None:
    assert "" not in _outside(" , ,", BLANK_MODEL="   ")


def test_the_door_reads_this_process_s_settings_and_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A migration runs where the instance's environment is loaded: the door reads it there."""
    monkeypatch.setattr(settings, "fallback_models", "chain-of-this-instance")
    monkeypatch.setattr(settings, "memory_embedding_model", "embeds-on-this-instance")
    monkeypatch.setenv("SOME_DOMAIN_AGENT_MODEL", "pinned-on-this-instance")

    referenced = models_an_instance_references(["configured-on-a-slot", None, "  "])

    assert {
        "configured-on-a-slot",
        "chain-of-this-instance",
        "embeds-on-this-instance",
        "pinned-on-this-instance",
    } <= referenced
    assert not {None, "", "  "} & set(referenced)


def _names_in_code(path: Path) -> set[str]:
    """Every name a migration's CODE uses: its prose may name what its code may not."""
    return {
        name
        for node in ast.walk(ast.parse(path.read_text("utf-8")))
        for name in (
            getattr(node, "id", None),
            getattr(node, "attr", None),
            *(alias.name for alias in getattr(node, "names", ()) if isinstance(alias, ast.alias)),
        )
        if isinstance(name, str)
    }


def _corrections() -> dict[str, set[str]]:
    """The migrations that apply the plan, with the names their code uses."""
    return {
        path.name: _names_in_code(path)
        for path in sorted(_VERSIONS.glob("*.py"))
        # A text filter first: there are hundreds of migrations and two or three corrections.
        if _THE_PLAN in path.read_text("utf-8") and _THE_PLAN in _names_in_code(path)
    }


def test_the_initial_correction_and_the_one_after_a_refresh_are_both_found() -> None:
    corrections = list(_corrections())

    assert len(corrections) >= 2, corrections
    assert any("llm_catalogue_initial_correction" in name for name in corrections)


def test_every_correction_asks_the_door_what_the_instance_references() -> None:
    without_the_door = [name for name, names in _corrections().items() if _THE_DOOR not in names]

    assert without_the_door == []


def test_the_command_copies_the_newest_revision_that_applies_the_plan() -> None:
    """It knows a correction by its signature: one written by hand under another would be passed
    over in silence, and an older one copied in its place (``task llm:catalogue:correct``)."""
    assert last_correction(_VERSIONS).name == max(_corrections())


def test_the_newest_correction_reads_the_database_as_the_door_says() -> None:
    """A revision keeps its statement, frozen with its schema; the newest one is the door's.

    The next correction is written from the last: one that forgot a table would take a model
    away from whoever chose it there.
    """
    newest = max(_corrections())
    statements = {
        " ".join(node.value.split())
        for node in ast.walk(ast.parse((_VERSIONS / newest).read_text("utf-8")))
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    }

    assert " ".join(NAMED_IN_THE_DATABASE.split()) in statements, newest


def test_no_correction_reads_the_code_s_failover_default_by_itself() -> None:
    """The door reads it BESIDE the instance's own chain, never in its place."""
    reading_it = [name for name, names in _corrections().items() if _THE_CODE_S_OWN_CHAIN in names]

    assert reading_it == []
