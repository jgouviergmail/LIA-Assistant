"""The post net's rules, as rules: what leaves, what waits, whose it is (ADR-059 (g), (k)).

A request waits for the person when it carries something of them (``stakes.py``): a document
at any time, a script's send only while an act of the agent's runs and from the document the
act began on. The act's first held request names it; another frame's is refused in silence.
The person at the wheel, and the act they confirmed, send as they please.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pytest

from src.infrastructure.browser.post_net import PostIdentity, PostNet, identity_of

pytestmark = pytest.mark.unit

_PAGE = "https://shop.example/contact"
_FORM = {"content-type": "application/x-www-form-urlencoded"}


@dataclass(frozen=True)
class _Sent:
    """A request as the net reads it."""

    url: str = "https://shop.example/send"
    method: str = "POST"
    resource_type: str = "fetch"
    headers: dict[str, str] = field(default_factory=lambda: {"content-type": "application/json"})
    post_data_buffer: bytes | None = b"{}"


def _document(body: bytes, url: str = "https://shop.example/send") -> _Sent:
    return _Sent(url=url, resource_type="document", headers=_FORM, post_data_buffer=body)


def _net_with_a_typed_address() -> PostNet:
    net = PostNet()
    net.stakes.typed("E-mail", "ada@example.org", identifying=False, page_url=_PAGE)
    return net


def test_a_document_that_carries_nothing_of_the_person_leaves() -> None:
    net = PostNet()

    assert not net.holds(_document(b"d=13%2F12%2F2026"), of_act=True, page_url=_PAGE)
    assert net.take_held() is None


def test_the_acts_first_held_document_names_it_with_why_it_waits() -> None:
    net = PostNet()
    first = _document(b"mail=ada%40example.org")
    second = _document(b"mail=ada%40example.org", url="https://shop.example/again")

    assert net.holds(first, of_act=True, page_url=_PAGE)
    assert net.holds(second, of_act=True, page_url=_PAGE)

    held = net.take_held()
    assert held is not None
    assert held.identity.url == "https://shop.example/send"
    assert held.identity.document and held.stakes == ("contact",)
    assert net.take_held() is None  # read once


def test_another_frames_document_is_refused_without_naming_the_act() -> None:
    net = PostNet()

    assert net.holds(_document(b"mail=ada%40example.org"), of_act=False, page_url=_PAGE)
    assert net.take_held() is None  # nothing left, and the act is not charged with it


def test_a_permit_lets_the_exact_document_leave_once() -> None:
    net = PostNet()
    confirmed = _document(b"mail=ada%40example.org")
    other = _document(b"mail=ada%40example.org&plus=1")
    net.permit(identity_of(confirmed))

    assert net.holds(other, of_act=True, page_url=_PAGE)  # another body than the card's
    assert not net.holds(confirmed, of_act=True, page_url=_PAGE)
    assert net.take_passed() == identity_of(confirmed)
    assert net.holds(confirmed, of_act=True, page_url=_PAGE)  # the permit is spent


def test_while_a_permit_names_the_confirmed_acts_document_no_other_document_leaves() -> None:
    """Even one that carries nothing: the person confirmed that document, on that page."""
    net = PostNet()
    confirmed = _document(b"article=Livre")
    net.permit(identity_of(confirmed))
    net.begin_act(confirmed=True)

    assert net.holds(_document(b"article=Disque"), of_act=True, page_url=_PAGE)
    held = net.take_held()
    assert held is not None and held.stakes == ()  # held by the permit, not by what it carries
    assert not net.holds(_Sent(), of_act=True, page_url=_PAGE)  # the act's own sends are theirs
    assert not net.holds(confirmed, of_act=True, page_url=_PAGE)
    assert net.take_passed() == identity_of(confirmed)


def test_a_scripts_send_is_the_agents_only_while_its_act_runs() -> None:
    net = _net_with_a_typed_address()
    lead = _Sent(post_data_buffer=b'{"mail": "ada@example.org"}')

    assert not net.holds(lead, of_act=True, page_url=_PAGE)  # typed, no act: the page's own

    net.begin_act()
    assert net.holds(lead, of_act=True, page_url=_PAGE)
    held = net.take_held()
    assert held is not None and not held.identity.document
    assert held.stakes == ("contact",)
    assert held.carried == (("E-mail", "ada@example.org"),)

    net.revoke()
    assert not net.holds(lead, of_act=True, page_url=_PAGE)


def test_what_another_document_sends_during_an_act_is_not_the_acts() -> None:
    """The next page loading, a frame of another site: neither is charged to the act."""
    net = _net_with_a_typed_address()
    net.begin_act()

    assert not net.holds(
        _Sent(post_data_buffer=b'{"mail": "ada@example.org"}'), of_act=False, page_url=_PAGE
    )
    assert net.take_held() is None


@pytest.mark.parametrize("resource_type", ["fetch", "xhr", "ping"])
def test_a_page_sends_by_three_roads(resource_type: str) -> None:
    net = _net_with_a_typed_address()
    net.begin_act()
    sent = _Sent(resource_type=resource_type, post_data_buffer=b'{"mail": "ada@example.org"}')

    assert net.holds(sent, of_act=True, page_url=_PAGE)


def test_what_is_no_send_of_a_page_is_never_held() -> None:
    net = _net_with_a_typed_address()
    net.begin_act()
    report = _Sent(resource_type="other", post_data_buffer=b'{"mail": "ada@example.org"}')

    assert not net.holds(report, of_act=True, page_url=_PAGE)


async def test_under_account_an_act_holds_what_it_sends_there() -> None:
    net = PostNet()
    await net.stakes.grant_account(_PAGE)
    net.begin_act()

    assert net.holds(_Sent(post_data_buffer=b'{"slot": 4}'), of_act=True, page_url=_PAGE)
    assert not net.holds(_Sent(url="https://audience.example/collect"), of_act=True, page_url=_PAGE)
    held = net.take_held()
    assert held is not None and held.stakes == ("account",)


async def test_the_act_the_person_confirmed_sends_what_it_sends() -> None:
    net = _net_with_a_typed_address()
    await net.stakes.grant_account(_PAGE)
    document = _document(b"mail=ada%40example.org")
    send = _Sent(post_data_buffer=b'{"mail": "ada@example.org"}')

    net.begin_act(confirmed=True)
    assert not net.holds(document, of_act=True, page_url=_PAGE)
    assert not net.holds(send, of_act=True, page_url=_PAGE)

    net.revoke()
    assert net.holds(document, of_act=True, page_url=_PAGE)  # the next act is judged again


async def test_the_person_at_the_wheel_sends_as_they_please() -> None:
    net = _net_with_a_typed_address()
    await net.stakes.grant_account(_PAGE)
    document = _document(b"mail=ada%40example.org")

    net.give_wheel()
    assert net.person_drives
    assert not net.holds(document, of_act=True, page_url=_PAGE)

    net.take_wheel()
    assert net.holds(document, of_act=True, page_url=_PAGE)


def test_a_permit_compares_a_multipart_body_whatever_its_boundary() -> None:
    def letter(boundary: str) -> _Sent:
        body = f'--{boundary}\r\nContent-Disposition: form-data; name="objet"\r\n\r\nBonjour\r\n'
        return _Sent(
            resource_type="document",
            headers={"content-type": f"multipart/form-data; boundary={boundary}"},
            post_data_buffer=f"{body}--{boundary}--\r\n".encode(),
        )

    assert identity_of(letter("aaa111")) == identity_of(letter("zzz999"))
    assert PostIdentity("POST", "https://shop.example/send").admits(identity_of(letter("x")))
