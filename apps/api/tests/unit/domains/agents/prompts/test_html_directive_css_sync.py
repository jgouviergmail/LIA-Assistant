"""Sync guard: the HTML response directive, its vocabulary and the stylesheet (ADR-177).

Every ``lia-*`` class the directive advertises must exist in
``apps/web/src/styles/lia-components.css`` — a class advertised but unstyled
renders as plain markup and the feature dies invisibly (the registry-
completeness doctrine applied to the prompt/CSS pair). Runs as a plain unit
test: the backend CI job checks out the whole monorepo, so the stylesheet is
always present.

The directive and the declared vocabulary (``display/response_vocabulary``)
are held to each other in both directions (ADR-177 amendment 2026-11-23,
ADR-284): a class the prompt teaches and the code does not know is one the
structure normaliser cannot hold an answer to, and a component the code
enforces and the prompt never shows is a rule the model cannot follow.
"""

from __future__ import annotations

import re

import pytest

from src.domains.agents.display.response_vocabulary import (
    RESPONSE_COMPONENTS,
    declared_classes,
)
from src.domains.agents.prompts import load_prompt
from tests._repo_paths import repo_root_or_skip

pytestmark = [pytest.mark.unit]

# Shared helper instead of a private Taskfile.yml walk: skips cleanly under the
# flat /app container mount instead of raising at import (ADR-241 follow-up).
_CSS_PATH = repo_root_or_skip() / "apps" / "web" / "src" / "styles" / "lia-components.css"
#: The icons the chat draws from its own artwork (``MarkdownIconSpan``).
_ICONS_PATH = (
    repo_root_or_skip()
    / "apps"
    / "web"
    / "src"
    / "components"
    / "chat"
    / "material-symbol-icons.ts"
)
#: The placeholder the component schemas write where a name goes.
_ICON_PLACEHOLDER = "icon_name"


#: A code block names its language in a class (``language-python``,
#: ``language-[ext]``): the highlighter's, not the vocabulary's.
_CODE_LANGUAGE_PREFIX = "language-"


def _classes_taught_by(directive: str) -> set[str]:
    """Every class a directive writes in a ``class`` attribute.

    A choice of modifiers, written ``[a|b|c]``, is unfolded into each of them.
    """
    classes: set[str] = set()
    for group in re.findall(r'class="([^"]+)"', directive):
        for token in group.split():
            if token.startswith(_CODE_LANGUAGE_PREFIX):
                continue
            classes.update(token.strip("[]").split("|"))
    return classes


def _advertised_classes() -> set[str]:
    return _classes_taught_by(str(load_prompt("html_response_directive")))


def _undeclared(directive: str) -> list[str]:
    """Classes a directive teaches that the vocabulary does not declare."""
    return sorted(_classes_taught_by(directive) - declared_classes())


def _untaught(directive: str) -> list[str]:
    """Classes the vocabulary declares that a directive never shows."""
    return sorted(declared_classes() - _classes_taught_by(directive))


def test_advertised_lia_classes_exist_in_stylesheet() -> None:
    css = _CSS_PATH.read_text(encoding="utf-8")
    lia_classes = {c for c in _advertised_classes() if c.startswith("lia-")}
    assert lia_classes, "directive advertises no lia-* class — was it rewritten?"
    missing = sorted(c for c in lia_classes if f".{c}" not in css)
    assert not missing, (
        f"classes advertised by html_response_directive.txt but absent from "
        f"lia-components.css: {missing} — the component would render unstyled."
    )


def test_icon_class_exists_in_stylesheet() -> None:
    directive = str(load_prompt("html_response_directive"))
    if "material-symbols-outlined" in directive:
        css = _CSS_PATH.read_text(encoding="utf-8")
        assert "material-symbols-outlined" in css, (
            "the directive advertises Material Symbols icons but the stylesheet "
            "carries no rule for them"
        )


def test_directive_invariants() -> None:
    directive = str(load_prompt("html_response_directive"))
    assert "lia-response" in directive, "wrapper class dropped from the directive"
    assert "NEVER emit a <style> block" in directive, (
        "the no-inline-style rule was dropped — the LLM would burn ~550 tokens "
        "of discarded CSS per reply again"
    )
    assert (
        "lia-callout-success" in directive
    ), "success callout undocumented — CSS supports it (ADR-177 vocabulary)"
    assert len(directive.splitlines()) <= 96, (
        "directive over its token budget (2x the pre-ADR-177 length): trim it "
        "instead of paying the cost on every action turn"
    )


def test_the_directive_teaches_only_what_the_vocabulary_declares() -> None:
    directive = str(load_prompt("html_response_directive"))
    assert not _undeclared(directive), (
        f"html_response_directive.txt teaches {_undeclared(directive)}, which "
        "display/response_vocabulary.py does not declare: the structure normaliser "
        "cannot hold an answer to a component it does not know."
    )


def test_the_vocabulary_declares_only_what_the_directive_teaches() -> None:
    directive = str(load_prompt("html_response_directive"))
    assert not _untaught(directive), (
        f"display/response_vocabulary.py declares {_untaught(directive)}, which "
        "html_response_directive.txt never shows: the model is held to a rule it "
        "was not told (ADR-184)."
    )


def test_every_component_is_written_on_its_element_in_the_directive() -> None:
    """The element is the grammar's: the prompt may not teach another one."""
    directive = str(load_prompt("html_response_directive"))
    wrong = sorted(
        f'<{element} class="{component.css_class}'
        for component in RESPONSE_COMPONENTS
        for element in re.findall(
            rf'<([a-z0-9]+) class="{re.escape(component.css_class)}[ "]', directive
        )
        if element != component.element
    )
    assert not wrong, f"the directive writes a component on another element: {wrong}"


def _icons_named_by(directive: str) -> set[str]:
    """Every icon a directive names: in its markup, and in the list it recommends."""
    named = set(
        re.findall(r'<span class="material-symbols-outlined">([a-z0-9_]+)</span>', directive)
    )
    recommended = re.search(r"Use a name the host draws: ([a-z0-9_, ]+)\.", directive)
    if recommended:
        named.update(name.strip() for name in recommended.group(1).split(","))
    return named - {_ICON_PLACEHOLDER}


def test_every_icon_the_directive_names_is_one_the_host_draws() -> None:
    """A name outside the chat's catalogue falls back to the icon font, which
    spells an unknown name out letter by letter: the prompt names only artwork."""
    catalogue = set(re.findall(r"^\s*'?([a-z0-9_]+)'?\s*:", _ICONS_PATH.read_text("utf-8"), re.M))
    named = _icons_named_by(str(load_prompt("html_response_directive")))
    assert len(named) >= 20, "the directive no longer recommends icon names — was it rewritten?"
    assert not sorted(named - catalogue), (
        f"html_response_directive.txt names icons the chat has no artwork for: "
        f"{sorted(named - catalogue)} (material-symbol-icons.ts)"
    )


def test_the_guard_refuses_a_directive_and_a_vocabulary_that_disagree() -> None:
    """A guard that could not fail proves nothing (ADR-245 amendment)."""
    invented = '<div class="lia-response"><ul class="lia-invented"><li>x</li></ul></div>'
    assert _undeclared(invented) == ["lia-invented"]
    assert "lia-kv" in _untaught(invented)
