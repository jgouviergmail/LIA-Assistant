"""Which page a kept login may be typed into: its site's own host, or its « www. » twin (ADR-419)."""

from __future__ import annotations

from uuid import uuid4

import pytest

from src.domains.vault.crypto import seal
from src.domains.vault.models import PASSWORD_FIELD, USERNAME_FIELD, VaultLogin
from src.domains.vault.sign_in import opened, page_is_site

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "url",
    [
        "https://linkedin.com/login",
        "https://www.linkedin.com/login?session_redirect=/feed",
        "https://WWW.LinkedIn.com./checkpoint/lg/login-submit",
    ],
)
def test_the_kept_host_and_its_www_twin_are_the_site(url: str) -> None:
    assert page_is_site(url, "linkedin.com")


@pytest.mark.parametrize(
    "url",
    [
        # A sibling subdomain is another site: the browser's wider « site » holds cookies, not this.
        "https://fr.linkedin.com/login",
        "https://linkedin.com.evil.example/login",
        "https://evil.example/linkedin.com",
        "http://www.linkedin.com/login",
        "https://linkedin.com:8443/login",
        "about:blank",
        "",
    ],
)
def test_any_other_page_is_not_the_site(url: str) -> None:
    assert not page_is_site(url, "linkedin.com")


def test_a_login_opens_whole_for_the_sign_in_and_hides_its_password() -> None:
    owner, login_id = uuid4(), uuid4()
    row = VaultLogin(
        id=login_id,
        user_id=owner,
        site="example.org",
        username_sealed=seal(
            "p@example.org", user_id=owner, login_id=login_id, field=USERNAME_FIELD
        ),
        password_sealed=seal(" s3cret ", user_id=owner, login_id=login_id, field=PASSWORD_FIELD),
    )

    login = opened(row)

    assert (login.site, login.username, login.password.get_secret_value()) == (
        "example.org",
        "p@example.org",
        " s3cret ",
    )
    assert "s3cret" not in repr(login)
