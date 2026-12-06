"""« Does this page belong to a declared site »: ONE reading for News' sources and Media's sites.

What must hold: the host or one of its sub-domains (``www.`` aside), never a look-alike host; a
path prefix as whole segments, never a path that only begins with the same letters; anything
that is not an address belongs to no site.
"""

from __future__ import annotations

import pytest

from src.infrastructure.web_content.urls import declared_site_holds

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("site", "address", "held"),
    [
        ("insee.fr", "https://www.insee.fr/fr/statistiques/1", True),
        ("insee.fr", "https://bdm.insee.fr/series/1", True),
        ("insee.fr", "https://insee.fr.example.org/x", False),
        ("insee.fr", "https://notinsee.fr/x", False),
        ("insee.fr", "https://example.org/insee.fr", False),
        ("ec.europa.eu/eurostat", "https://ec.europa.eu/eurostat/web/1", True),
        ("ec.europa.eu/eurostat", "https://ec.europa.eu/eurostat", True),
        ("ec.europa.eu/eurostat", "https://ec.europa.eu/eurostat/", True),
        ("ec.europa.eu/eurostat", "https://ec.europa.eu/eurostatistics/1", False),
        ("ec.europa.eu/eurostat", "https://ec.europa.eu/commission/1", False),
        ("lemonde.fr/cinema", "https://www.lemonde.fr/cinema/article/1.html", True),
        ("lemonde.fr/cinema", "https://www.lemonde.fr/cinemascope/1.html", False),
        ("insee.fr", "not an address", False),
        ("insee.fr", "", False),
    ],
)
def test_a_page_belongs_to_its_declared_site_alone(site: str, address: str, held: bool) -> None:
    assert declared_site_holds(site, address) is held
