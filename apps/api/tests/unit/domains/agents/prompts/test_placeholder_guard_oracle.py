"""The prompt guard rejects real missing producers and preserves declared renderers."""

from pathlib import Path

import pytest

from tests.unit.domains.agents.prompts import test_prompt_placeholders_are_produced as guard

pytestmark = pytest.mark.unit


@pytest.fixture
def source(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(guard, "SRC", tmp_path)
    monkeypatch.setattr(guard, "_NOT_LOADERS", (tmp_path / "config",))
    monkeypatch.setattr(guard, "RENDERED_BY", {})
    return tmp_path


def _prompt(source: Path, body: str, loader: str) -> Path:
    """Write a tiny source tree; no application module or provider is executed."""
    prompt = source / "example.txt"
    prompt.write_text(body, encoding="utf-8")
    (source / "loader.py").write_text(loader, encoding="utf-8")
    return prompt


def test_a_missing_producer_is_refused(source: Path) -> None:
    prompt = _prompt(source, "Topic: {subject}", 'load_prompt("example").format(other="x")')

    with pytest.raises(AssertionError, match="subject"):
        guard.test_every_placeholder_has_a_producer(prompt, guard._read_sources(source))


def test_an_orphan_is_refused(source: Path) -> None:
    prompt = _prompt(source, "Topic: {subject}", 'load_prompt("another").format(subject="x")')

    with pytest.raises(AssertionError, match="loaded by no module"):
        guard.test_every_placeholder_has_a_producer(prompt, guard._read_sources(source))


def test_replace_cannot_render_escaped_braces(source: Path) -> None:
    prompt = _prompt(
        source, "{{literal}} {subject}", 'load_prompt("example").replace("{subject}", "x")'
    )

    with pytest.raises(AssertionError, match="never call"):
        guard.test_doubled_braces_are_rendered_by_format(prompt, guard._read_sources(source))


def test_a_declared_renderer_must_produce_the_missing_key(
    source: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    prompt = _prompt(source, "{{literal}} {subject}", 'template = load_prompt("example")')
    (source / "renderer.py").write_text('template.format(subject="x")', encoding="utf-8")
    monkeypatch.setattr(guard, "RENDERED_BY", {"example": ("renderer.py",)})

    guard.test_every_placeholder_has_a_producer(prompt, guard._read_sources(source))
    guard.test_doubled_braces_are_rendered_by_format(prompt, guard._read_sources(source))

    (source / "renderer.py").write_text('template.format(other="x")', encoding="utf-8")
    with pytest.raises(AssertionError, match="subject"):
        guard.test_every_placeholder_has_a_producer(prompt, guard._read_sources(source))
