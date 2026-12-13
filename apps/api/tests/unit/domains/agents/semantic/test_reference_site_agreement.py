"""The site parser reads exactly what the executor resolves, form by form (ADR-335).

ADR-335 amendment 2026-12-06. The guard judges a chained value by the site it is
read from; a form the executor resolves but the parser ignores reaches a
role-bearing parameter unjudged. Every field of the fixture holds a unique marker:
the markers the REAL resolver then the REAL Jinja evaluator render into a value
must be exactly the markers read at the sites ``value_sites`` finds. A form added
to the resolver or the evaluator belongs in ``FORMS``; a form missing there is the
omission this test exists to catch.
"""

import json
import re
from datetime import UTC, datetime
from typing import Any

import pytest

from src.domains.agents.data_registry.positions import registry_items_in_order
from src.domains.agents.orchestration.condition_evaluator import ReferenceResolver
from src.domains.agents.orchestration.jinja_evaluator import JinjaTemplateEvaluator
from src.domains.agents.semantic.reference_sites import ReferenceSite, value_sites

pytestmark = pytest.mark.unit

_MARKER = re.compile(r"M-([a-z_]+)")
STEPS: dict[str, dict[str, object]] = {
    "step_1": {
        "success": True,
        "events": [
            {
                "summary": "Dentist",
                "location": "M-event_label",
                "location_address": "M-event_address",
                "attendees": [{"email": "M-attendee_email"}],
            }
        ],
    },
    "step_2": {
        "success": True,
        "contacts": [{"name": "M-contact_name", "addresses": [{"city": "M-contact_city"}]}],
    },
}
CONTEXT: dict[str, object] = {
    "contacts": [{"name": "M-context_name", "addresses": [{"city": "M-context_city"}]}]
}
REGISTRY: dict[str, dict[str, Any]] = {
    "place_1": {
        "id": "place_1",
        "type": "PLACE",
        "payload": {"name": "M-registry_name", "address": "M-registry_address"},
        "meta": {"timestamp": datetime.now(UTC).isoformat()},
    }
}
_BODIES = frozenset(_MARKER.findall(json.dumps([STEPS, CONTEXT, REGISTRY])))

# Every form the resolver (``ReferenceResolver``) and the evaluator
# (``JinjaTemplateEvaluator``) resolve, each once.
FORMS = (
    "$steps.step_1.events[0].location_address",
    "$steps.step_1.events[*].location",
    "$steps.step_1.events[?(@.summary=='Dentist')].location_address",
    "$steps.step_1.events[0].attendees[*].email",
    "$steps.step_1.events[0].location,$steps.step_2.contacts[0].name",
    "$context.contacts[0].addresses[0].city",
    "$contexts.contacts[0].name",
    "context.contacts[0].name",
    "contacts[0].addresses[0].city",
    "items[0].address",
    "Weather near ($steps.step_1.events[0].location_address) tomorrow",
    "Weather near $steps.step_1.events[0].location_address tomorrow",
    "Close to ($context.contacts[0].addresses[0].city)",
    "{{ steps.step_1.events[0].location_address }}",
    "{{ step_1.events[0].location_address }}, France",
    "{{ steps.step_1.events[0].location | upper }}",
    "{{ steps.step_1.events[0].location.split('-')[1] }}",
    "{% for e in steps.step_1.events %}{{ e.location_address }}{% endfor %}",
    "{% set c = steps.step_2.contacts[0] %}{{ c.addresses[0].city }}",
    "{{ steps.step_1.events[0].location ~ ' / ' ~ steps.step_2.contacts[0].name }}",
    "{{ steps.step_1.events[0].location if steps.step_1.events else 'none' }}",
    "{% if steps.step_2.contacts %}{{ steps.step_2.contacts[0].name }}{% endif %}",
    "{{ steps.step_1.events | length }}",
    "Lyon",
)


def _read(site: ReferenceSite) -> object:
    """The fixture value the site names, navigated like the resolver navigates."""
    if site.origin == "steps":
        value: object = STEPS.get(site.head)
    elif site.origin == "context":
        cards = CONTEXT.get(site.head)
        value = cards[site.index or 0] if isinstance(cards, list) else None
    else:
        value = registry_items_in_order(REGISTRY)[site.index or 0].get("payload")
    for name, indexes in re.findall(r"([A-Za-z_][A-Za-z_0-9]*)((?:\[\d+\])*)", site.path):
        value = value.get(name) if isinstance(value, dict) else None
        for index in re.findall(r"\d+", indexes):
            value = value[int(index)] if isinstance(value, list) else None
    return value


def _rendered(form: str) -> set[str]:
    """The markers the executor renders for ``form``: resolver first, then Jinja."""
    resolved = ReferenceResolver().resolve_args(
        {"value": form}, STEPS, context=CONTEXT, registry=REGISTRY
    )
    rendered = json.dumps(
        JinjaTemplateEvaluator().evaluate_parameters(resolved, STEPS, "consumer")
    ).lower()
    # A filter or a method may reshape the text (``upper``, ``split``): its body stays.
    return {body for body in _BODIES if body in rendered}


@pytest.mark.parametrize("form", FORMS)
def test_the_parser_reads_exactly_what_the_executor_renders(form: str) -> None:
    read = {
        body
        for site in value_sites(form)
        if isinstance(value := _read(site), str)
        for body in _MARKER.findall(value)
    }
    assert read == _rendered(form)


def test_a_selector_is_judged_on_the_field_it_selects_and_named_as_written() -> None:
    (site,) = value_sites("$steps.step_1.events[*].location")
    assert (site.path, site.reference) == ("events[0].location", "$steps.step_1.events[*].location")


def test_a_text_the_resolver_reads_whole_but_cannot_parse_reads_nothing() -> None:
    """``$steps.x, France`` fails at execution: nothing is judged in its stead."""
    assert value_sites("$steps.step_2.contacts[0].addresses[0].city, France") == ()
