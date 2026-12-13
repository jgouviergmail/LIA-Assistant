"""The skill and plugin drafts no test builds, through the production schemas (ADR-410).

A library update that adds a script and drops a file, and a plugin package that
describes itself — each changed on its own model, both sides written by the
operation's own ``public_scope``, sealed by the factory.
"""

from __future__ import annotations

from uuid import uuid4

from src.domains.agents.application.action_preparation import build_action_content
from src.domains.agents.application.plugin_url_import_schemas import PluginUrlImportPatch
from src.domains.agents.application.plugin_url_import_spec import PLUGIN_URL_IMPORT_OPERATION
from src.domains.agents.application.skill_library_import_schemas import LibraryImportPatch
from src.domains.agents.application.skill_library_import_spec import LIBRARY_UPDATE_OPERATION
from tests.unit.domains.agents.application.cards.drafts import prepared, recorded

__all__ = ["library_update_with_a_script", "plugin_that_describes_itself"]


def library_update_with_a_script(added: str, removed: str) -> dict[str, object]:
    """A library update that brings a script and drops a file of the installed version."""
    intent = recorded("skill_library.update")["intent"]
    selected = LibraryImportPatch.model_validate(intent).skill_library_import
    changes = selected.preview.changes.model_copy(
        update={"added": [*selected.preview.changes.added, added], "removed": [removed]}
    )
    preview = selected.preview.model_copy(
        update={
            "preview": selected.preview.preview.model_copy(update={"has_scripts": True}),
            "changes": changes,
        }
    )
    updated = selected.model_copy(update={"preview": preview})
    return prepared(
        build_action_content(
            uuid4(),
            LIBRARY_UPDATE_OPERATION,
            LibraryImportPatch(skill_library_import=updated),
            {"skill_library_import": updated.previous},
            {"skill_library_import": updated.public_scope()},
        )
    )


def plugin_that_describes_itself(description: str) -> dict[str, object]:
    """A plugin package that carries its own description (``plugin.json``)."""
    intent = recorded("plugin_url.import")["intent"]
    selected = PluginUrlImportPatch.model_validate(intent).plugin_url_import
    described = selected.model_copy(
        update={"package": selected.package.model_copy(update={"description": description})}
    )
    previous = described.state.previous
    return prepared(
        build_action_content(
            uuid4(),
            PLUGIN_URL_IMPORT_OPERATION,
            PluginUrlImportPatch(plugin_url_import=described),
            {"plugin_url_import": previous.model_dump(mode="json") if previous else None},
            {"plugin_url_import": described.public_scope()},
        )
    )
