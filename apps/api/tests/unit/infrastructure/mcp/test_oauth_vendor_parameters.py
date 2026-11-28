"""The declared table of authorization parameters a vendor requires beyond OAuth.

Measured on 2026-11-25: Dropbox issues a refresh token only when the authorization URL
carries ``token_access_type=offline`` (its OAuth guide), so every Dropbox sign-in LIA made
expired after 4 hours. The table names the server by its ISSUER, says why and where.
"""

from urllib.parse import urlparse

import pytest

from src.infrastructure.mcp.oauth_vendor_parameters import (
    VENDOR_AUTHORIZATION_PARAMETERS,
    vendor_parameters_for,
)

pytestmark = pytest.mark.unit


def test_dropbox_is_asked_for_offline_access() -> None:
    assert vendor_parameters_for("https://www.dropbox.com") == {"token_access_type": "offline"}


@pytest.mark.parametrize(
    "issuer",
    [None, "", "https://www.dropbox.com/", "https://dropbox.com", "https://auth.example.com"],
)
def test_only_the_exact_issuer_gets_its_parameters(issuer: str | None) -> None:
    assert vendor_parameters_for(issuer) == {}


def test_every_entry_is_declared_whole() -> None:
    issuers = [entry.issuer for entry in VENDOR_AUTHORIZATION_PARAMETERS]

    assert len(issuers) == len(set(issuers))
    for entry in VENDOR_AUTHORIZATION_PARAMETERS:
        assert urlparse(entry.issuer).scheme == "https"
        assert entry.parameters
        assert entry.reason.strip()
        assert urlparse(entry.source).scheme == "https"
        assert all(isinstance(value, str) and value for value in entry.parameters.values())
