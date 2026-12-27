"""What an instance references in the model catalogue.

The catalogue correction (``sync_diff.plan_correction``) never stops offering a model
something still names: a row that leaves the catalogue leaves ``ModelCapabilitiesCache``, and
whatever named it falls back to a conservative profile, silently — a live conversation loses
its camera (``live/model_vision.py``), a failover chain loses a target
(``failover.usable_fallback_models`` serves active rows only).

**What names a model is read from the INSTANCE**, in the four places one can be named:

- its database: the slots' configuration, and the live model each person chose on their own
  connector (:data:`NAMED_IN_THE_DATABASE`);
- its settings, as they resolve: the failover chain, the embedding models, a model a domain
  pins;
- its environment;
- the code it runs: the slots' defaults, and every constant a provider path calls directly.

One door assembles them, for the migrations that carry a correction and for the pre-deployment
report (``scripts/llm_catalogue/preflight.py``), so the three cannot disagree. Names are found
by how they are SPELLED, never enumerated: the next one added would be forgotten. A value that
matches no catalogue row only widens a set read for membership, so doubt keeps.

The first correction read the failover chain's CODE default instead of the instance's chain.
On 2026-12-24 that default moved to a model's new name while production still named the old
one: the next correction would have taken one of its chain's two targets away.
"""

from __future__ import annotations

import os
from collections.abc import Iterable, Mapping
from typing import Final

from src.core import constants
from src.core.config import settings
from src.domains.llm_config import constants as llm_config_constants

#: What names a model in the database, by the current schema. A correction keeps its own copy,
#: frozen with the schema of its revision; a guard holds the newest one to this
#: (``test_instance_references.py``). A connector that holds no model, or no settings at all,
#: names none.
NAMED_IN_THE_DATABASE: Final = """
    SELECT model FROM llm_config_overrides WHERE model IS NOT NULL
    UNION
    SELECT metadata->>'model' FROM connectors WHERE metadata->>'model' IS NOT NULL
"""

#: How a setting, a variable or a constant that names a model is spelled: one model, a
#: comma-separated chain of them, or a sequence.
_NAMES_A_MODEL: Final = ("_model", "_models", "_model_default", "_models_default")
#: The Gemini SDK's resource spelling: a setting may say ``models/<name>`` where the
#: catalogue row says ``<name>``.
_SDK_RESOURCE_PREFIX: Final = "models/"


def _names_of(chain: str) -> set[str]:
    """The model names of a comma-separated chain: as written, and as the catalogue spells them."""
    written = {part.strip() for part in chain.split(",") if part.strip()}
    bare = {name.removeprefix(_SDK_RESOURCE_PREFIX) for name in written}
    return written | {name for name in bare if name}


def _texts_of(value: object) -> tuple[str, ...]:
    """The texts a value holds: itself, or the texts of a sequence; anything else, none."""
    if isinstance(value, str):
        return (value,)
    if isinstance(value, list | tuple | set | frozenset):
        return tuple(item for item in value if isinstance(item, str))
    return ()


def models_named_under(values: Mapping[str, object]) -> frozenset[str]:
    """Model names held under a name that says it holds one, whatever domain owns it.

    Reads an environment (``TELEPHONY_AGENT_MODEL``), a settings dump
    (``memory_embedding_model``, ``fallback_models``) and a module's constants
    (``OPENAI_STT_MODEL_DEFAULT``) alike.

    Args:
        values: Names and their values.

    Returns:
        Every model a value names, under a name spelled as one that names a model.
    """
    return frozenset(
        model
        for name, value in values.items()
        if name.lower().endswith(_NAMES_A_MODEL)
        for text in _texts_of(value)
        for model in _names_of(text)
    )


def models_named_outside_the_database(
    *, configured: Mapping[str, object], environ: Mapping[str, str]
) -> frozenset[str]:
    """Model names the code, an instance's settings and its environment reach for.

    Args:
        configured: The instance's settings, as they resolve (code default or environment).
        environ: The instance's environment.

    Returns:
        The slots' code defaults, every constant that names a model, and every model a
        setting or a variable names.
    """
    slots = llm_config_constants.LLM_DEFAULTS.values()
    named = {config.model for config in slots if config.model}
    for values in (vars(constants), vars(llm_config_constants), configured, environ):
        named |= models_named_under(values)
    return frozenset(named)


def models_an_instance_references(in_the_database: Iterable[str | None]) -> frozenset[str]:
    """Every model name something on THIS instance points at.

    Read where the instance's environment is loaded: a migration runs in the instance's own
    container, and the pre-deployment report says which environment it assumed.

    Args:
        in_the_database: The models the database names (:data:`NAMED_IN_THE_DATABASE`), read
            by the caller from the instance it is aimed at.

    Returns:
        Those models, with everything the code, this process's settings and its environment
        reach for.
    """
    named = {name.strip() for name in in_the_database if name and name.strip()}
    return frozenset(named) | models_named_outside_the_database(
        configured=settings.model_dump(), environ=os.environ
    )


__all__ = [
    "NAMED_IN_THE_DATABASE",
    "models_an_instance_references",
    "models_named_outside_the_database",
    "models_named_under",
]
