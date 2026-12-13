"""The turn's result domains, as the response node counts them (characterization, 2026-12-12).

Extracted from ``response_node`` unchanged: the domains come from the current turn's registry,
an unknown type counts as « other », and a turn of two domains or more is counted as a
composition.
"""

from __future__ import annotations

from unittest.mock import patch

import pytest

from src.domains.agents.data_registry.models import (
    RegistryItem,
    RegistryItemMeta,
    RegistryItemType,
)
from src.domains.agents.nodes.response_domains import (
    detect_response_result_domains,
    result_domains_of,
)

pytestmark = pytest.mark.unit


def _item(item_id: str, item_type: RegistryItemType) -> RegistryItem:
    return RegistryItem(
        id=item_id, type=item_type, payload={}, meta=RegistryItemMeta(source="test")
    )


class TestResultDomainsOf:
    def test_no_registry_has_no_domain(self) -> None:
        assert result_domains_of(None) == set()
        assert result_domains_of({}) == set()

    def test_each_item_names_its_result_key(self) -> None:
        registry = {
            "c": _item("c", RegistryItemType.CONTACT),
            "e": _item("e", RegistryItemType.EMAIL),
            "c2": _item("c2", RegistryItemType.CONTACT),
        }

        assert result_domains_of(registry) == {"contacts", "emails"}

    def test_a_plain_dict_item_is_read_too(self) -> None:
        assert result_domains_of({"c": {"type": "CONTACT"}}) == {"contacts"}

    def test_a_type_with_no_result_key_is_other(self) -> None:
        assert result_domains_of({"x": {"type": "NOT_A_TYPE"}}) == {"other"}


class TestDetectResponseResultDomains:
    def test_returns_the_turn_s_domains(self) -> None:
        domains = detect_response_result_domains(
            turn_type="action",
            agent_results_summary="Two contacts found.",
            current_turn_registry={"c": _item("c", RegistryItemType.CONTACT)},
            agent_results_raw={},
            run_id="run",
        )

        assert domains == {"contacts"}

    def test_a_turn_of_two_domains_is_counted_as_a_composition(self) -> None:
        registry = {
            "c": _item("c", RegistryItemType.CONTACT),
            "e": _item("e", RegistryItemType.EMAIL),
        }
        with (
            patch(
                "src.infrastructure.observability.metrics_agents.domain_detection_total"
            ) as detected,
            patch(
                "src.infrastructure.observability.metrics_agents.multi_domain_composition_total"
            ) as composed,
        ):
            detect_response_result_domains(
                turn_type="action",
                agent_results_summary="Results.",
                current_turn_registry=registry,
                agent_results_raw={"1:contacts": {}},
                run_id="run",
            )

        assert detected.labels.call_count == 2
        composed.labels.assert_called_once_with(composition_mode="sequential", domain_count="2")

    def test_a_metrics_failure_never_breaks_the_turn(self) -> None:
        with patch(
            "src.infrastructure.observability.metrics_agents.domain_detection_total"
        ) as detected:
            detected.labels.side_effect = RuntimeError("registry down")
            domains = detect_response_result_domains(
                turn_type=None,
                agent_results_summary="",
                current_turn_registry={"c": _item("c", RegistryItemType.CONTACT)},
                agent_results_raw={},
                run_id="run",
            )

        assert domains == {"contacts"}
