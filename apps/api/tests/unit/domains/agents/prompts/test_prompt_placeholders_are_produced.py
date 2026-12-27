"""Every placeholder a prompt file declares is filled by the module that loads it.

Measured 2026-09-12 (prompt audit): ``hitl_question_generator_prompt.txt`` carried
``{context_instructions}``, ``{tool_name}`` and ``{tool_args}`` since v1.0.0 while its
assembler only ever ``.replace()``d two other keys — the model read
``Tool name: {tool_name}`` on every confirmation, and the ``{{…}}`` few-shot examples,
written for ``str.format``, reached it with their braces doubled. The cache-hygiene
guard scans the STATIC prefix only, so a dead placeholder below the marker was
invisible to every guard.

This guard is the missing half: it reads, per prompt file, the modules that load it
(the file stem quoted in their source) and the keys those modules PRODUCE — keyword
arguments of ``.format(...)`` / ``.format_map({...})`` calls and the first argument of
``.replace("{key}", …)`` calls — then requires:

- every ``{placeholder}`` of the file to be produced by at least one loader;
- a file written for ``str.format`` (it contains ``{{``) to be loaded by a module
  that actually calls ``.format``, never one that only ``.replace``s.

A loader that spreads ``**kwargs`` into ``.format`` is read as producing anything
(the keys are not visible to an AST); the file is then only checked for the
doubled-brace rule. Prompt files nobody loads by their quoted stem are listed in
``LOADED_INDIRECTLY`` with the mechanism, so a genuinely orphaned placeholder cannot
hide behind a dynamic loader.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from pathlib import Path

import pytest

API_ROOT = Path(__file__).resolve().parents[5]
SRC = API_ROOT / "src"
PROMPTS_DIR = SRC / "domains" / "agents" / "prompts" / "v1"

# ``{name}`` — single braces only; ``{{name}}`` is an escaped literal for str.format.
_PLACEHOLDER_RE = re.compile(r"(?<!\{)\{([a-zA-Z_][a-zA-Z0-9_]*)\}(?!\})")

#: Produced by ``format_with_current_datetime`` (a ``.replace`` behind a helper) and
#: by ``get_current_datetime_context`` call sites — the one helper every assembler
#: shares, so it is credited to any module that calls it.
_DATETIME_HELPERS = frozenset({"format_with_current_datetime", "get_current_datetime_context"})

#: Modules that mention prompt stems for a reason other than loading them.
_NOT_LOADERS = (
    SRC / "domains" / "agents" / "prompts" / "prompt_loader.py",
    SRC / "core" / "config",
    SRC / "core" / "constants.py",
)

#: Prompt files whose stem is never quoted by a loader because the loader derives
#: the name (a table, a per-agent suffix). Each entry names the mechanism; the file
#: is still checked for the doubled-brace rule against that mechanism's module.
LOADED_INDIRECTLY: dict[str, str] = {}

#: Prompt files whose text is loaded in one module and RENDERED in another (the
#: name travels through a constant or a constructor argument). The renderer is
#: declared, source-relative, and read by the same AST walk — a wrong path or a
#: renderer that stopped producing a key fails the build.
RENDERED_BY: dict[str, tuple[str, ...]] = {
    # Loaded by ``rag_spaces/retrieval``, which renders a passage's labels; the lines
    # of a result's coverage are rendered by the module that counts it.
    "rag_context_format": ("domains/rag_spaces/coverage.py",),
    # Loaded by ``validator_lines``; each verdict is rendered where it is reached: the
    # validator, the loop rules, the checks of a plan's links (ADR-335) and instants.
    "semantic_validator_lines": (
        "domains/agents/orchestration/semantic_validator.py",
        "domains/agents/orchestration/for_each_rules.py",
        "domains/agents/orchestration/plan_link_check.py",
        "domains/agents/orchestration/plan_instant_check.py",
    ),
    # News reads the shared prompt store without importing the agent domain.
    "news_translation_prompt": ("domains/news/translation/planning.py",),
    # The name is a constant of ``briefing/constants.py``; ``briefing/llm.py`` formats.
    "briefing_greeting_prompt": ("domains/briefing/llm.py",),
    # The name is a constant of ``interactive_pages/prompts.py``; the service formats.
    "interactive_page_prompt": ("domains/interactive_pages/service.py",),
    # ``document_generation/prompts.py`` composes the common rules and one family's;
    # the service formats the composed template.
    "document_generation_prompt": ("domains/document_generation/service.py",),
    "document_generation_tabular_prompt": ("domains/document_generation/service.py",),
    "document_generation_sectioned_prompt": ("domains/document_generation/service.py",),
    "document_generation_slides_prompt": ("domains/document_generation/service.py",),
    # Loaded by name in the service, which renders it into the writer prompt's ``data``
    # placeholder, only for a document built on a dataset.
    "document_generation_data_prompt": ("domains/document_generation/service.py",),
    # Loaded by ``document_generation/prompts.document_lines``; the illustration
    # rules are rendered by the service, an image's prompt by the illustrations.
    "document_generation_lines": (
        "domains/document_generation/service.py",
        "domains/document_generation/illustrations.py",
    ),
    # Loaded by ``interactive_pages/prompts.load_page_lines``; the service renders
    # one line per map tile source.
    "interactive_page_lines": ("domains/interactive_pages/service.py",),
    # Loaded by ``rag_spaces/datasets/prompting.scaffold_lines``; the transcription's
    # messages render some lines, what a writer is told of a dataset the others.
    "document_dataset_lines": (
        "domains/rag_spaces/datasets/prompting.py",
        "domains/rag_spaces/datasets/material.py",
    ),
    # Loaded by ``interactive_pages/prompts.load_page_data_prompt``; the service renders
    # it into the page prompt's ``data`` placeholder, only for a page built on data.
    "interactive_page_data_prompt": ("domains/interactive_pages/service.py",),
    # Loaded by ``interactive_pages/prompts.load_page_run_lines``; the note a writer reads
    # to correct a page its run found at fault.
    "interactive_page_run_lines": ("domains/interactive_pages/run_note.py",),
    "briefing_synthesis_prompt": ("domains/briefing/llm.py",),
    # ``{language}`` is deliberately left for the per-language batch in
    # ``diagnostics/diagnosis.py`` (one variant per admin language).
    "diagnostician_prompt": ("domains/diagnostics/diagnosis.py",),
    # The engine returns the frame NAME and its dynamic block; the service formats.
    "psyche_embodied_faint": ("domains/psyche/service.py",),
    "psyche_embodied_frame": ("domains/psyche/service.py",),
    # The name is a constant of ``debrief/prompts.py``; ``debrief/llm.py`` formats.
    "relation_debrief_prompt": ("domains/relations/debrief/llm.py",),
    # Loaded once by ``shared/portrait_sources.portrait_lines`` (and by the
    # consolidation service for its own two scaffolds); each portrait source
    # renders its own keys (2026-09-16 design, part B).
    "journal_portrait_source_lines": (
        "domains/journals/conversation_sources.py",
        "domains/memories/portrait_source.py",
        "domains/interests/portrait_source.py",
        "domains/habits/portrait_source.py",
        "domains/relations/debrief/portrait_source.py",
        "domains/open_loops/portrait_source.py",
        "domains/workboard/portrait_source.py",
        "domains/scheduled_actions/portrait_source.py",
        "domains/reminders/portrait_source.py",
        "domains/bookmarks/portrait_source.py",
        "domains/journals/portrait_builder.py",
    ),
    # Loaded once by ``shared/discussion_lines.evidence_lines``; each discussion
    # source adapter renders its own evidence frame and usage nuance (ADR-284).
    "discussion_evidence_lines": (
        "domains/connectors/discussion_projections.py",
        "domains/habits/discussion_projection.py",
        "domains/interests/discussion_source.py",
        "domains/media/discussion_source.py",
        "domains/meetings/discussion_source.py",
        "domains/news/discussion_source.py",
        "domains/open_loops/discussion_source.py",
        "domains/reminders/discussion_source.py",
        "domains/sms/discussion_source.py",
        "infrastructure/proactive/private_session_discussion.py",
    ),
    # Loaded by the agents-side wrapper, rendered by the diagnostics builder.
    "runtime_failures_directive": ("domains/diagnostics/failure_context.py",),
    # Each is the ``prompt_name`` of a ``ReactSubAgentRunner``, which formats.
    "skill_react_agent_prompt": ("domains/agents/tools/react_runner.py",),
    "subagent_react_prompt": ("domains/agents/tools/react_runner.py",),
    "resident_charter": ("domains/agents/tools/react_runner.py",),
    # The heartbeat's work (2026-12-26): its values built by ``heartbeat/work``, carried by
    # the shared port, formatted by the runner with ``tool_groups`` the agents add.
    "heartbeat_work_prompt": ("domains/agents/tools/react_runner.py",),
    # Loaded by the phone's mandates; its ``personality`` line is rendered by the
    # ONE helper every voice mandate shares (ADR-301, ``personality_block``).
    "telephony_self_call_lines": ("domains/voice_sessions/mandate.py",),
    # Loaded once by ``mail_analysis/mail_block.lines``; the brief's context sections and its
    # appointment line are rendered by ``brief_block``, the cut of the person's labels by ``sort``.
    "mail_analysis_lines": (
        "domains/mail_analysis/brief_block.py",
        "domains/mail_analysis/sort.py",
    ),
    # Loaded once by ``heartbeat/prompt_lines.heartbeat_lines``; the context projection
    # renders the person's window and the pause's bounds into its lines.
    "heartbeat_prompt_lines": ("domains/heartbeat/context_prompt.py",),
}

#: Files whose ``{{x}}`` is NOT a ``str.format`` escape but a third party's own
#: variable syntax, filled by that party — the double brace must reach it intact.
#: Empty since 2026-11-18 (ADR-393): the phone agent's prompt, whose ``{{x}}`` are a
#: voice vendor's dynamic variables, became a ``str.format`` template (it takes the
#: vendor's own tool names) and writes them with FOUR braces, like any escape.
PROVIDER_TEMPLATE_SYNTAX: dict[str, str] = {}


def _prompt_files() -> list[Path]:
    return sorted(PROMPTS_DIR.glob("*.txt"))


def _is_excluded(path: Path) -> bool:
    return any(path == p or p in path.parents for p in _NOT_LOADERS)


@dataclass
class SourceSnapshot:
    """This run's source texts and exact double-quoted strings, in path order."""

    texts: dict[Path, str]
    loaders: dict[str, list[Path]]


def _read_sources(root: Path) -> SourceSnapshot:
    """Read and index this run once, without filesystem or substring rescans."""
    texts: dict[Path, str] = {}
    loaders: dict[str, list[Path]] = {}
    for path in sorted(root.rglob("*.py")):
        source = path.read_text(encoding="utf-8")
        texts[path] = source
        if _is_excluded(path):
            continue
        # Overlapping matches preserve the previous exact `"stem" in source`
        # rule even where one quote ends a string and begins another match.
        for stem in set(re.findall(r'(?="([^"\r\n]+)")', source)):
            loaders.setdefault(stem, []).append(path)
    return SourceSnapshot(texts, loaders)


@pytest.fixture(scope="module")
def source_texts() -> SourceSnapshot:
    """Each new test invocation owns a fresh snapshot; nothing survives the run."""
    return _read_sources(SRC)


def _loaders_of(stem: str, sources: SourceSnapshot) -> list[Path]:
    """Modules quoting the stem, plus the declared renderers (which must exist)."""
    found = list(sources.loaders.get(stem, ()))
    for relative in RENDERED_BY.get(stem, ()):
        renderer = SRC / relative
        assert renderer.is_file(), f"RENDERED_BY[{stem!r}] names a missing module: {relative}"
        if renderer not in found:
            found.append(renderer)
    return found


class _Producers(ast.NodeVisitor):
    """Keys a module hands to ``str.format`` / ``str.replace`` on a template."""

    def __init__(self) -> None:
        self.keys: set[str] = set()
        self.calls_format = False
        self.spreads_kwargs = False

    def visit_Call(self, node: ast.Call) -> None:  # noqa: N802 — ast visitor API
        func = node.func
        if isinstance(func, ast.Attribute):
            # ``filled`` is the JEV question's own ``str.format`` over its
            # instructions tree (``typesafe_client``): same keyword contract.
            if func.attr in {"format", "filled"}:
                self.calls_format = True
                for kw in node.keywords:
                    if kw.arg is None:
                        self.spreads_kwargs = True
                    else:
                        self.keys.add(kw.arg)
            elif func.attr == "format_map" and node.args:
                self.calls_format = True
                mapping = node.args[0]
                if isinstance(mapping, ast.Dict):
                    self.keys.update(
                        k.value
                        for k in mapping.keys
                        if isinstance(k, ast.Constant) and isinstance(k.value, str)
                    )
                else:
                    self.spreads_kwargs = True
            elif func.attr == "replace" and node.args:
                first = node.args[0]
                if isinstance(first, ast.Constant) and isinstance(first.value, str):
                    self.keys.update(_PLACEHOLDER_RE.findall(first.value))
        if isinstance(func, ast.Name) and func.id in _DATETIME_HELPERS:
            self.keys.add("current_datetime")
        if isinstance(func, ast.Attribute) and func.attr in _DATETIME_HELPERS:
            self.keys.add("current_datetime")
        self.generic_visit(node)


def _producers(path: Path, sources: SourceSnapshot) -> _Producers:
    visitor = _Producers()
    source = sources.texts.get(path)
    if source is None:
        # A declared renderer may sit outside the scanned application tree.
        source = path.read_text(encoding="utf-8")
    visitor.visit(ast.parse(source, filename=str(path)))
    return visitor


@pytest.mark.parametrize("prompt", _prompt_files(), ids=lambda p: p.stem)
def test_every_placeholder_has_a_producer(prompt: Path, source_texts: SourceSnapshot) -> None:
    """A ``{placeholder}`` nobody fills reaches the model as literal text."""
    text = prompt.read_text(encoding="utf-8")
    placeholders = set(_PLACEHOLDER_RE.findall(text))
    loaders = _loaders_of(prompt.stem, source_texts)
    if not loaders:
        assert prompt.stem in LOADED_INDIRECTLY, (
            f"{prompt.name} is loaded by no module quoting its stem — either it is an "
            "orphan (delete it) or its loader derives the name: declare the mechanism "
            "in LOADED_INDIRECTLY."
        )
        return
    if not placeholders:
        return
    produced: set[str] = set()
    for loader in loaders:
        visitor = _producers(loader, source_texts)
        if visitor.spreads_kwargs:
            return  # keys invisible to the AST; only the brace rule applies
        produced |= visitor.keys
    missing = placeholders - produced
    assert not missing, (
        f"{prompt.name} declares {sorted(missing)} but none of its loaders "
        f"({', '.join(p.relative_to(SRC).as_posix() for p in loaders)}) produces them: "
        "the model reads the placeholder as literal text. Fill it or delete it."
    )


@pytest.mark.parametrize("prompt", _prompt_files(), ids=lambda p: p.stem)
def test_doubled_braces_are_rendered_by_format(prompt: Path, source_texts: SourceSnapshot) -> None:
    """``{{`` is an escape for ``str.format``; a ``.replace``-only loader ships it doubled."""
    text = prompt.read_text(encoding="utf-8")
    if "{{" not in text or prompt.stem in PROVIDER_TEMPLATE_SYNTAX:
        return
    loaders = _loaders_of(prompt.stem, source_texts)
    if not loaders:
        return  # covered by the producer test
    formatting = [p for p in loaders if _producers(p, source_texts).calls_format]
    assert formatting, (
        f"{prompt.name} contains '{{{{' (a str.format escape) but its loaders "
        f"({', '.join(p.relative_to(SRC).as_posix() for p in loaders)}) never call "
        ".format(): the model receives doubled braces. Render it with .format() or "
        "write single braces."
    )
