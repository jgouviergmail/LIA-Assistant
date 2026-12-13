"""A pure reference is read by Jinja's parser, and never rendered by it.

What must hold: a direct field or index access, written as a template or as a ``$``
reference, has ONE canonical form; a transformation stays the text it was; a pure access
the resolver cannot represent is refused — and the environment that parses them could not
emit raw markup if it were ever asked to render (py/jinja2/autoescape-false).
"""

from __future__ import annotations

import pytest

from src.domains.agents.registry.value_contracts import SemanticContractError
from src.domains.agents.semantic import reference_sites
from src.domains.agents.semantic.reference_bindings import preserve_reference_values
from src.domains.agents.semantic.reference_sites import plain_reference

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("written", "canonical"),
    [
        ("{{ steps.search.contacts[0].email }}", "$steps.search.contacts[0].email"),
        ("{{ context.user.name }}", "$context.user.name"),
        ("{{ steps.a.b['c'] }}", "$steps.a.b.c"),
        ("{{ steps.a.b[0][1].c }}", "$steps.a.b[0][1].c"),
        ("{{ steps['a'].b }}", "$steps.a.b"),
        ("$steps.search.contacts[0].email", "$steps.search.contacts[0].email"),
    ],
)
def test_a_pure_access_has_one_canonical_form(written: str, canonical: str) -> None:
    assert plain_reference(written) == canonical
    assert preserve_reference_values({"to": [written]}) == {"to": [canonical]}


@pytest.mark.parametrize(
    "written",
    [
        "{{ steps.a | upper }}",
        "{{ steps.a.b }} and {{ steps.c }}",
        "{{ steps.a",
        "{{ other.a.b }}",
        "plain text",
    ],
)
def test_anything_else_stays_the_text_it_was(written: str) -> None:
    assert plain_reference(written) is None
    assert preserve_reference_values(written) == written


def test_a_pure_access_the_resolver_cannot_represent_is_refused() -> None:
    with pytest.raises(SemanticContractError):
        preserve_reference_values("{{ steps.a.b[-1] }}")


def test_the_parser_could_not_render_raw_markup() -> None:
    """It only parses today; an environment that escapes stays harmless the day it renders."""
    template = reference_sites._REFERENCE_PARSER.from_string("{{ value }}")
    assert template.render(value="<b>") == "&lt;b&gt;"
