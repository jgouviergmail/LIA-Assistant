"""The cards of the skill and plugin operations: imports, the library, settings, removals (ADR-410).

A skill or a plugin is named by its name, where it comes from (a link, a
library), and what it brings — its skills and MCP servers, its files. What no
row shows is said: a file to pick in the browser, components a new version
drops, scripts that run in the sandbox, a version kept aside.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Final

from src.domains.agents.application.cards.checks import starts_from_nothing
from src.domains.agents.application.cards.engine import choice_words, enumerated
from src.domains.agents.application.cards.model import (
    CardContext,
    Consequence,
    Fact,
    Kind,
    Nature,
    Show,
    View,
    said_when_any,
    said_when_set,
)
from src.domains.agents.application.cards.shared import DOWNLOAD_STARTS, PERMANENT, size_words
from src.domains.agents.display.icons import Icons

__all__ = ["SKILL_VIEWS", "files_and_sizes", "files_count", "servers"]

_FAMILY: Final = "skill"

_PLUGIN_REMOVED: Final = "plugin_to_delete"
_PLUGIN_FILE: Final = "plugin_file_upload"
_PLUGIN_LINK: Final = "plugin_url_import"
_SKILL_FILE: Final = "skill_file_upload"
_LIBRARY: Final = "skill_library_import"
_PROPOSAL: Final = "skill_proposal_install"
_SKILL_REMOVED: Final = "skill_to_delete"
_SKILL_DOWNLOAD: Final = "skill_to_download"
_RESTORED: Final = "skill_to_restore"
_STATE: Final = "skill_personal_state"
_SKILL_LINK: Final = "skill_url_import"

_PICKED: Final = "the bounds the browser's file picker enforces, checked again at the upload"
_SAID_BELOW: Final = "said by the sentence below"
_AN_IDENTIFIER: Final = "an identifier: the card names the thing"
_KEPT_ASIDE: Final = "the version installed now, kept aside by the replacement"
_FILE_PICK: Final = Consequence("card.note.pick_file")


def servers(value: object, context: CardContext) -> str:
    """A package's MCP servers: each by its key, the host it reaches, and what keeps it out.

    A valid ``mcp.json`` leaves each server's issues on the server — the
    package's warnings hold only what disables MCP whole — so a server the
    import cannot keep says why, in the screen's words (``plugins.issue``).
    """
    if not isinstance(value, list) or not all(isinstance(item, Mapping) for item in value):
        raise ValueError("Servers that are not a list of servers")
    return enumerated((_server_words(server, context) for server in value), context)


def _server_words(server: Mapping[str, object], context: CardContext) -> str:
    """One server: « api (host) », then its issues when it has any."""
    key, host, issues = server.get("key"), server.get("host"), server.get("issues") or []
    if not isinstance(key, str) or not key:
        raise ValueError("A server with no name")
    if not isinstance(issues, list):
        raise ValueError("A server's issues that are not a list")
    named = f"{key} ({host})" if isinstance(host, str) and host else key
    if not issues:
        return named
    said = enumerated((choice_words("plugins.issue", issue, context) for issue in issues), context)
    return f"{named} — {said}"


def files_count(value: object, context: CardContext) -> str:
    """How many files a package holds."""
    if not isinstance(value, list):
        raise ValueError("Files that are not a list")
    return str(len(value))


def files_and_sizes(value: object, context: CardContext) -> str:
    """A package's files, one a line: each by its path and what it weighs.

    The card of a proposed skill shows no file's text, so what it installs is
    described by exactly this list — a single file stays on its row.
    """
    if not isinstance(value, list) or not all(isinstance(item, Mapping) for item in value):
        raise ValueError("Files that are not a list of files")
    return "\n".join(_file_words(file, context) for file in value)


def _file_words(file: Mapping[str, object], context: CardContext) -> str:
    """One file: « SKILL.md (1.2KB) »."""
    path = file.get("path")
    if not isinstance(path, str) or not path:
        raise ValueError("A file with no path")
    return f"{path} ({size_words(file.get('size_bytes'), context)})"


def _file_import(root: str, quota: str, replacement: str) -> View:
    """A skill or a plugin imported from a file the browser picks.

    Args:
        root: The envelope key.
        quota: What the account's quota counts (``max_personal_<quota>``).
        replacement: Key of the sentence a replacement says — a plugin drops the
            components its new version lacks, a skill is replaced whole.

    Returns:
        The view.
    """
    return View(
        nature=Nature.RUN,
        family=_FAMILY,
        facts=(
            Fact(f"{root}.previous.name", "card.label.replaces"),
            Fact(
                f"{root}.max_file_size_bytes",
                "card.label.max_file_size",
                Kind.OWN,
                words=size_words,
            ),
        ),
        hidden={
            f"{root}.previous": _KEPT_ASIDE,
            f"{root}.request": _AN_IDENTIFIER,
            f"{root}.allowed_extensions": _PICKED,
            f"{root}.max_decompressed_bytes": _PICKED,
            f"{root}.max_package_files": _PICKED,
            f"{root}.max_personal_{quota}": "the account's quota, checked again at the upload",
            f"{root}.browser_file_confirmation_required": _SAID_BELOW,
        },
        consequences=(
            _FILE_PICK,
            Consequence(replacement, f"{root}.previous", said_when_set),
        ),
    )


def _library(update: bool) -> View:
    """A skill from the library: what it is, where it comes from, what its files become.

    An install adds every file; an update also changes and drops some, and keeps
    the installed version aside.
    """
    preview = f"{_LIBRARY}.preview.preview"
    changes = f"{_LIBRARY}.preview.changes"
    hidden = {
        f"{_LIBRARY}.kind": "install or update: the title says which",
        preview: "what the library reported, checked again at the install",
    }
    files = [Fact(f"{changes}.added", "card.label.added", icon=Icons.FILE)]
    if update:
        hidden[f"{_LIBRARY}.previous"] = _KEPT_ASIDE
        files += [
            Fact(f"{changes}.modified", "card.label.modified", icon=Icons.FILE),
            Fact(f"{changes}.removed", "card.label.removed", icon=Icons.FILE),
        ]
    return View(
        nature=Nature.RUN,
        family=_FAMILY,
        facts=(
            Fact(f"{preview}.name", "card.label.skill"),
            Fact(f"{preview}.description", "card.label.description", Kind.BLOCK),
            Fact(f"{preview}.repository", "card.label.source", icon=Icons.LINK),
            *files,
        ),
        hidden=hidden,
        consequences=(Consequence("card.note.scripts_sandboxed", f"{preview}.has_scripts"),),
    )


SKILL_VIEWS: Final[Mapping[str, View]] = {
    "plugin.delete": View(
        nature=Nature.DELETE,
        family=_FAMILY,
        facts=(
            Fact(f"{_PLUGIN_REMOVED}.plugin.name", "card.label.plugin", icon=Icons.EXTENSION),
            Fact(f"{_PLUGIN_REMOVED}.plugin.skill_names", "card.label.skills"),
            Fact(f"{_PLUGIN_REMOVED}.plugin.server_names", "card.label.mcp_servers"),
        ),
        consequences=(
            PERMANENT,
            Consequence(
                "card.note.components_removed_with_it",
                f"{_PLUGIN_REMOVED}.plugin.skill_names",
                said_when_any,
            ),
            Consequence(
                "card.note.components_removed_with_it",
                f"{_PLUGIN_REMOVED}.plugin.server_names",
                said_when_any,
            ),
        ),
    ),
    "plugin_file.upload": _file_import(_PLUGIN_FILE, "plugins", "card.note.components_replaced"),
    "plugin_url.import": View(
        nature=Nature.RUN,
        family=_FAMILY,
        facts=(
            Fact(f"{_PLUGIN_LINK}.package.name", "card.label.plugin", icon=Icons.EXTENSION),
            Fact(f"{_PLUGIN_LINK}.package.version", "card.label.version"),
            Fact(f"{_PLUGIN_LINK}.package.description", "card.label.description", Kind.BLOCK),
            Fact(f"{_PLUGIN_LINK}.request.url", "card.label.address", icon=Icons.LINK),
            Fact(f"{_PLUGIN_LINK}.size_bytes", "card.label.size", Kind.OWN, words=size_words),
            # The plugin it replaces stands « before », under its own name.
            Fact(f"{_PLUGIN_LINK}.name", "card.label.replaces"),
            Fact(f"{_PLUGIN_LINK}.package.skill_names", "card.label.skills"),
            Fact(
                f"{_PLUGIN_LINK}.package.servers",
                "card.label.mcp_servers",
                Kind.OWN,
                words=servers,
            ),
            Fact(
                f"{_PLUGIN_LINK}.package.files",
                "card.label.files",
                Kind.OWN,
                words=files_count,
                icon=Icons.FILE,
            ),
            Fact(
                f"{_PLUGIN_LINK}.package.warnings",
                "card.label.warnings",
                Kind.CHOICE,
                choices="plugins.issue",
                icon=Icons.WARNING,
            ),
        ),
        hidden={
            f"{_PLUGIN_LINK}.filename": "the downloaded file's name: the link names it",
            f"{_PLUGIN_LINK}.request.replace_plugin_id": _AN_IDENTIFIER,
            f"{_PLUGIN_LINK}.package.has_scripts": "nothing runs at import: an import is files",
            f"{_PLUGIN_LINK}.package.spec_version": "the format the package declares, checked",
        },
        consequences=(
            Consequence(
                "card.note.components_replaced",
                f"{_PLUGIN_LINK}.request.replace_plugin_id",
                said_when_set,
            ),
        ),
    ),
    "skill_file.upload": _file_import(_SKILL_FILE, "skills", "card.note.skill_replaced"),
    "skill_library.install": _library(update=False),
    "skill_library.update": _library(update=True),
    # A skill LIA proposed in the chat, installed on a confirmation: the card
    # states what the proposal's own card states, and where its files are read.
    "skill_proposal.install": View(
        nature=Nature.RUN,
        family=_FAMILY,
        facts=(
            Fact(f"{_PROPOSAL}.name", "card.label.skill"),
            Fact(f"{_PROPOSAL}.description", "card.label.description", Kind.BLOCK),
            Fact(f"{_PROPOSAL}.replaces", "card.label.replaces"),
            Fact(
                f"{_PROPOSAL}.files",
                "card.label.files",
                Kind.OWN,
                words=files_and_sizes,
                icon=Icons.FILE,
            ),
            Fact(f"{_PROPOSAL}.changes.added", "card.label.added", icon=Icons.FILE),
            Fact(f"{_PROPOSAL}.changes.modified", "card.label.modified", icon=Icons.FILE),
            Fact(f"{_PROPOSAL}.changes.removed", "card.label.removed", icon=Icons.FILE),
        ),
        hidden={f"{_PROPOSAL}.request": _AN_IDENTIFIER},
        consequences=(
            Consequence("card.note.skill_replaced", f"{_PROPOSAL}.replaces", said_when_set),
            Consequence("card.note.proposal_files_on_its_card"),
        ),
        consistent=starts_from_nothing(_PROPOSAL),
        # Installed meanwhile by its own card's button: the result says so — the
        # one thing the act returns that a person reads (a fresh install returns
        # the skill's identifier, which names nothing to them).
        returned=(
            Fact(
                f"{_PROPOSAL}.already_installed",
                "card.label.outcome",
                Kind.CHOICE,
                choices="skill_proposal_already_installed",
            ),
        ),
    ),
    "skill_settings.delete": View(
        nature=Nature.DELETE,
        family=_FAMILY,
        facts=(
            Fact(f"{_SKILL_REMOVED}.skill.name", "card.label.skill"),
            Fact(f"{_SKILL_REMOVED}.skill.description", "card.label.description", Kind.BLOCK),
        ),
        consequences=(PERMANENT,),
    ),
    "skill_settings.download": View(
        nature=Nature.RUN,
        family=_FAMILY,
        facts=(
            Fact(f"{_SKILL_DOWNLOAD}.skill.name", "card.label.skill"),
            Fact(f"{_SKILL_DOWNLOAD}.filename", "card.label.file", icon=Icons.FILE),
            Fact(f"{_SKILL_DOWNLOAD}.file_bytes", "card.label.size", Kind.OWN, words=size_words),
        ),
        hidden={
            f"{_SKILL_DOWNLOAD}.skill": "the skill's own settings: the card names it",
            f"{_SKILL_DOWNLOAD}.request": _AN_IDENTIFIER,
            f"{_SKILL_DOWNLOAD}.content_type": "the file's type, which its name says",
        },
        consequences=(DOWNLOAD_STARTS,),
    ),
    "skill_settings.restore_previous": View(
        nature=Nature.RUN,
        family=_FAMILY,
        facts=(
            Fact(f"{_RESTORED}.name", "card.label.skill"),
            Fact(
                f"{_RESTORED}.version_put_aside_at",
                "card.label.previous_version_of",
                Kind.MOMENT,
            ),
        ),
        consequences=(Consequence("card.note.current_version_kept_aside"),),
    ),
    "skill_settings.update": View(
        nature=Nature.UPDATE,
        family=_FAMILY,
        facts=(
            Fact(f"{_STATE}.name", "card.label.skill"),
            Fact(
                f"{_STATE}.enabled_for_user",
                "card.label.for_your_account",
                Kind.CHOICE,
                Show.CHANGED,
                choices="switched",
                asked=f"{_STATE}.request.enabled",
            ),
        ),
    ),
    "skill_url.import": View(
        nature=Nature.RUN,
        family=_FAMILY,
        facts=(
            Fact(f"{_SKILL_LINK}.package.name", "card.label.skill"),
            Fact(f"{_SKILL_LINK}.package.description", "card.label.description", Kind.BLOCK),
            Fact(f"{_SKILL_LINK}.request.url", "card.label.address", icon=Icons.LINK),
            Fact(f"{_SKILL_LINK}.size_bytes", "card.label.size", Kind.OWN, words=size_words),
            Fact(f"{_SKILL_LINK}.previous.name", "card.label.replaces"),
        ),
        hidden={
            f"{_SKILL_LINK}.package": "the package's own settings: the card names it",
            f"{_SKILL_LINK}.previous": _KEPT_ASIDE,
            f"{_SKILL_LINK}.filename": "the downloaded file's name: the link names it",
            f"{_SKILL_LINK}.request.replace_skill_id": _AN_IDENTIFIER,
        },
        consequences=(
            Consequence(
                "card.note.skill_replaced",
                f"{_SKILL_LINK}.request.replace_skill_id",
                said_when_set,
            ),
        ),
    ),
}
