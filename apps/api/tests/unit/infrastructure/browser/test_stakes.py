"""What an act carries of the person, as rules (ADR-059 amendment (k)).

An act commits the person through what it carries of them and nothing else: a way to reach
them (an e-mail address by its shape, a phone number by the numbering plans, their own name,
a field that declares it takes one), or their account on the site. No rule reads a word of
any language. Every adverse pair below was measured on real forms (2026-12-09): a date is no
phone number, an author's name is nobody's identity, a company's register number is no card.
"""

from __future__ import annotations

import json

import pytest

from src.core.constants import BROWSER_PHONE_READ_CHARS
from src.infrastructure.browser.stakes import (
    ContextStakes,
    Owner,
    address_key,
    carries_contact,
    declares_a_read,
    declares_identity,
    is_card_number,
    region_of_number,
    region_of_site,
    region_of_timezone,
    sent_values,
    site_of,
)

pytestmark = pytest.mark.unit

_NOBODY = Owner()
_FRENCH = Owner(regions=("FR",))
_ADA = Owner(names=("Ada Lovelace",), regions=("FR",))
_SHOP = "https://shop.example/checkout"


# --- a way to reach someone ----------------------------------------------------------------


@pytest.mark.parametrize(
    "value",
    [
        "jean.test@example.org",
        "Jean <j.test@example.co.uk>",
        "mailto:jean@example.org",
        "josé@correo.example.es",
        "06 12 34 56 78",
        "06.12.34.56.78",
        "0612345678",
        "+33 6 12 34 56 78",
        "0033 6 12 34 56 78",
        "+44 20 7946 0958",
        "+1 (415) 555-2671",
        "+86 10 6552 9988",
        "Tél : 06 12 34 56 78 (le soir)",
    ],
)
def test_an_address_or_a_number_that_reaches_someone_is_a_contact(value: str) -> None:
    assert carries_contact([value], _FRENCH)


@pytest.mark.parametrize(
    "value",
    [
        "13/12/2026",
        "13.12.2026",
        "2026-12-13",
        "13-12-2026",
        "12/13/2026",
        "13 décembre 2026",
        "14:00-19:00",
        "1990-2025",
        "94300",
        "75011 Paris",
        "SW1A 1AA",
        "2 adultes",
        "1 250,00 €",
        "978-2-07-036002-4",
        "9782070360024",
        "LX123456789FR",
        "1Z999AA10123456784",
        "PQ4F6P0704956480128033Z",
        "552 100 554 00013",
        "552100554",
        "AF1234",
        "48.8566, 2.3522",
        "192.168.1.10",
        "v6.2.1",
        "frontend@2.4.1",
        "règlement (UE) 2016/679",
        "Albert Camus La Peste",
        "@lia",
        "a@b",
    ],
)
def test_what_a_consultation_types_is_no_contact(value: str) -> None:
    assert not carries_contact([value], _FRENCH)


def test_a_number_written_the_national_way_is_read_where_it_may_come_from() -> None:
    """The person's region and the site's: a foreign shop's own number is one there."""
    assert not carries_contact(["(415) 555-2671"], _FRENCH)
    assert carries_contact(["(415) 555-2671"], _FRENCH, regions=("US",))
    assert carries_contact(["020 7946 0958"], _NOBODY, regions=("GB",))
    assert not carries_contact(["020 7946 0958"], _NOBODY)


def test_a_number_no_plan_allocates_reaches_nobody() -> None:
    """The range a regulator reserves for fiction is shaped like a mobile number, and is none."""
    assert not carries_contact(["06 39 98 12 34"], _FRENCH)


def test_a_number_is_read_in_a_long_message_up_to_the_bound_and_an_address_anywhere() -> None:
    """The plans are bounded (they block the loop for seconds on a large value), the shape is not."""
    message = "Bonjour, " * 300  # 2 700 characters before the number
    beyond = "x " * BROWSER_PHONE_READ_CHARS

    assert carries_contact([message + "rappelez-moi au 06 12 34 56 78"], _FRENCH)
    assert not carries_contact([beyond + "06 12 34 56 78"], _FRENCH)
    assert not carries_contact([beyond, "06 12 34 56 78"], _FRENCH)
    assert carries_contact([beyond + "jean.test@example.org"], _FRENCH)


def test_values_are_judged_one_by_one_never_joined() -> None:
    """Four fields of a law's number, day, month and year make no phone number together."""
    assert not carries_contact(["06", "12", "34", "56", "78"], _FRENCH)
    assert not carries_contact(["196", "30", "06", "2003"], Owner(regions=("FR", "IT")))


# --- the person's own name -----------------------------------------------------------------


@pytest.mark.parametrize(
    "values",
    [
        ["Ada Lovelace"],
        ["LOVELACE Ada"],
        ["Ada", "Lovelace"],
        ["Mme Ada Lovelace", "London"],
    ],
)
def test_the_persons_whole_name_is_theirs_however_it_is_split(values: list[str]) -> None:
    assert carries_contact(values, _ADA)


@pytest.mark.parametrize(
    "values",
    [["Ada"], ["Lovelace"], ["Albert Camus"], ["Ada Byron"], ["Lovelace Street", "Adaptation"]],
)
def test_a_part_of_the_name_or_someone_elses_is_not(values: list[str]) -> None:
    assert not carries_contact(values, _ADA)


def test_a_name_is_folded_and_a_name_of_one_word_identifies_nobody() -> None:
    accented = Owner(names=("José García-Márquez",))

    assert carries_contact(["JOSE GARCIA MARQUEZ"], accented)
    assert not carries_contact(["Rose garden"], Owner(names=("Rose",)))


# --- what a field declares -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("input_type", "autocomplete"),
    [
        ("email", ""),
        ("tel", "off"),
        ("text", "name"),
        ("text", "given-name"),
        ("text", "family-name"),
        ("text", "nickname"),
        ("text", "username"),
        ("text", "email"),
        ("text", "tel-national"),
        ("text", "section-a billing street-address"),
        ("textarea", "shipping address-line1"),
        ("text", "impp"),
        ("TEXT", "Family-Name"),
    ],
)
def test_a_field_that_takes_a_way_to_reach_or_name_someone_declares_it(
    input_type: str, autocomplete: str
) -> None:
    assert declares_identity(input_type, autocomplete)


@pytest.mark.parametrize(
    ("input_type", "autocomplete"),
    [
        ("text", ""),
        ("text", "off"),
        ("search", "none"),
        ("text", "postal-code"),
        ("text", "shipping postal-code"),
        ("text", "address-level2"),
        ("select", "country-name"),
        ("text", "organization"),
        ("text", "bday"),
        ("textarea", ""),
        ("text", "cc-number"),
    ],
)
def test_a_postcode_a_town_or_a_birth_date_declares_nobody(
    input_type: str, autocomplete: str
) -> None:
    """Measured: a council lookup declares ``postal-code``, an age gate asks a birth date."""
    assert not declares_identity(input_type, autocomplete)


# --- a payment card ------------------------------------------------------------------------


@pytest.mark.parametrize(
    "value",
    [
        "4242424242424242",
        "4242 4242 4242 4242",
        "4242-4242-4242-4242",
        "5555555555554444",
        "378282246310005",
        "carte 4242 4242 4242 4242",
    ],
)
def test_a_payment_card_number_is_recognised_by_its_plan_and_check_digit(value: str) -> None:
    assert is_card_number(value)


@pytest.mark.parametrize(
    "value",
    [
        "4242424242424241",  # sixteen digits, the check digit wrong
        "55210055400013",  # a company's register number: fourteen digits, valid check digit
        "490154203237518",  # a device identifier: fifteen digits, valid check digit
        "9782070360024",  # a book's number
        "PQ4F6P0704956480128033Z",  # a parcel's
        "4242424242424242424242",  # digits beyond any card
        "0612345678",
        "13/12/2026",
        "",
    ],
)
def test_other_numbers_with_a_check_digit_are_no_card(value: str) -> None:
    assert not is_card_number(value)


# --- regions -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("url", "region"),
    [
        ("https://www.exemple.fr/contact", "FR"),
        ("https://shop.example.co.uk/basket", "GB"),
        ("https://www.beispiel.de/", "DE"),
        ("https://example.com/", None),
        ("https://europa.eu/", None),
        ("http://127.0.0.1:8000/", None),
        ("about:blank", None),
    ],
)
def test_a_sites_region_is_its_countrys_when_its_address_names_one(
    url: str, region: str | None
) -> None:
    assert region_of_site(url) == region


def test_a_persons_regions_come_from_their_clock_and_their_number() -> None:
    assert region_of_timezone("Europe/Paris") == "FR"
    assert region_of_timezone("Europe/Amsterdam") == "NL"  # a zone the merged table dropped
    assert region_of_timezone("America/New_York") == "US"
    assert region_of_timezone("Asia/Calcutta") == "IN"  # the name browsers still report
    assert region_of_timezone("UTC") is None
    assert region_of_timezone("Nowhere/Unknown") is None
    assert region_of_number("+33612345678") == "FR"
    assert region_of_number("+442079460958") == "GB"
    assert region_of_number("not a number") is None
    assert region_of_number(None) is None


@pytest.mark.parametrize(
    ("url", "site"),
    [
        ("https://shop.example.com/cart", "example.com"),
        ("https://www.example.co.uk/basket", "example.co.uk"),
        ("https://impots.gouv.fr/accueil", "impots.gouv.fr"),
        ("http://127.0.0.1:8000/echo", "127.0.0.1"),
    ],
)
def test_the_site_of_an_address_is_its_registrable_domain(url: str, site: str) -> None:
    assert site_of(url) == site


# --- what a request sends ------------------------------------------------------------------


def test_a_posted_forms_values_are_read_whatever_its_encoding() -> None:
    urlencoded = sent_values(
        "application/x-www-form-urlencoded; charset=UTF-8", b"d=13%2F12%2F2026&mail=ada%40x.org"
    )
    multipart = sent_values(
        "multipart/form-data; boundary=XX",
        b'--XX\r\nContent-Disposition: form-data; name="mail"\r\n\r\nada@x.org\r\n'
        b'--XX\r\nContent-Disposition: form-data; name="cv"; filename="cv.txt"\r\n'
        b"Content-Type: text/plain\r\n\r\njean@other.example\r\n--XX--\r\n",
    )

    assert urlencoded == ["13/12/2026", "ada@x.org"]
    assert multipart == ["ada@x.org"]  # a file's content is no value the form states


def test_a_scripts_payload_is_read_leaf_by_leaf_or_whole() -> None:
    payload = {"user": {"mail": "ada@x.org", "tags": ["a", 3]}, "ok": True}

    assert sent_values("application/json", json.dumps(payload).encode()) == ["ada@x.org", "a", "3"]
    assert sent_values("text/plain;charset=UTF-8", b'{"mail": "ada@x.org"}') == ["ada@x.org"]
    assert sent_values("text/plain;charset=UTF-8", b"mail=ada%40x.org") == [
        "mail=ada%40x.org",
        "mail=ada@x.org",
    ]
    assert sent_values("application/json", b"") == []


@pytest.mark.parametrize(
    "document",
    [
        "query Slots($day: Date!) { slots(day: $day) { id } }",
        "{ viewer { name } }",
        "# the day's slots\nquery { slots { id } }",
        "fragment F on Slot { id } query { slots { ...F } }",
        'query { search(text: "mutation of a gene") { title } }',
        'query { note(text: """a mutation { here }""") { id } }',
    ],
)
def test_a_graphql_query_declares_a_read(document: str) -> None:
    body = json.dumps({"query": document, "variables": {}}).encode()

    assert declares_a_read("application/json", body)


@pytest.mark.parametrize(
    "payload",
    [
        {"query": "mutation { book(slot: 4) { id } }"},
        {"query": "query { me { id } } mutation { leave { ok } }"},
        {"query": "subscription { slots { id } }"},
        {"operationName": "Book", "extensions": {"persistedQuery": {"sha256Hash": "ab"}}},
        {"slot": 4},
        [{"query": "{ me { id } }"}, {"query": "mutation { book { id } }"}],
        [],
        "query { me { id } }",
    ],
)
def test_anything_else_declares_none(payload: object) -> None:
    assert not declares_a_read("application/json", json.dumps(payload).encode())


def test_a_batch_of_queries_is_a_read_and_a_body_that_is_no_json_is_not() -> None:
    batch = [{"query": "{ a }"}, {"query": "query B { b }"}]

    assert declares_a_read("application/json", json.dumps(batch).encode())
    assert not declares_a_read("application/x-www-form-urlencoded", b"query=%7B+a+%7D")
    assert not declares_a_read("application/json", b"{not json")


# --- an address the person's records gave --------------------------------------------------


def test_an_address_is_recognised_by_its_host_and_path_whatever_its_query() -> None:
    confirm = address_key("https://Shop.Example/account/confirm?token=abc#top")

    assert confirm == address_key("https://shop.example/account/confirm/?token=abc&utm=x")
    assert confirm != address_key("https://shop.example/account")
    assert address_key("https://shop.example/?confirm=abc") != address_key("https://shop.example/")
    assert address_key("mailto:ada@example.org") == ""


# --- a form, read before the act -----------------------------------------------------------


def _form(
    *fields: tuple[str, str, str, str],
    method: str = "post",
    action: str = "https://shop.example/send",
    **facts: object,
) -> dict[str, object]:
    return {"method": method, "action": action, "fields": [list(f) for f in fields], **facts}


def _serving(owner: Owner = _FRENCH) -> ContextStakes:
    stakes = ContextStakes()
    stakes.serve(owner)
    return stakes


def test_a_posted_search_for_a_date_commits_nothing() -> None:
    """The form the old rule held in production: one plain field, a date, posted."""
    form = _form(("d", "13/12/2026", "text", ""), action="https://club.example/slots")

    assert _serving().of_form(form, "https://club.example/") == ()


def test_a_form_carrying_a_contact_asks_whatever_its_method() -> None:
    typed = _form(("Email", "ada@example.org", "text", ""), method="get")
    declared = _form(("nom", "Grace Hopper", "text", "name"))

    assert _serving().of_form(typed, _SHOP) == ("contact",)
    assert _serving().of_form(declared, _SHOP) == ("contact",)


def test_a_form_the_browser_will_not_send_commits_nothing() -> None:
    form = _form(("Email", "ada@example.org", "email", ""), valid=False)

    assert _serving().of_form(form, _SHOP) == ()


async def test_under_the_persons_account_a_form_asks_unless_it_only_reads() -> None:
    stakes = _serving()
    await stakes.grant_account("https://www.shop.example/login")
    slot = ("slot", "4", "text", "")

    assert stakes.of_form(_form(slot), _SHOP) == ("account",)
    assert stakes.of_form(_form(slot, method="get"), _SHOP) == ()  # a read, by HTTP's contract
    assert stakes.of_form(_form(slot, action="https://pay.example/go"), _SHOP) == ("account",)
    assert stakes.of_form(_form(slot), "https://elsewhere.example/") == ("account",)
    assert stakes.of_form(_form(slot, action="https://b.example/x"), "https://a.example/") == ()


async def test_a_form_may_carry_both_and_a_filled_secret_is_the_accounts() -> None:
    stakes = _serving()
    signing_in = _form(("login", "ada", "text", ""), secret=True)
    await stakes.grant_account(_SHOP)

    assert _serving().of_form(signing_in, _SHOP) == ("account",)
    assert stakes.of_form(_form(("mail", "ada@example.org", "email", "")), _SHOP) == (
        "contact",
        "account",
    )


# --- a request, judged on the wire ---------------------------------------------------------

_FORM_TYPE = "application/x-www-form-urlencoded"


def _sent(stakes: ContextStakes, **request: object) -> tuple[tuple[str, ...], tuple]:
    defaults: dict[str, object] = {
        "method": "POST",
        "url": "https://shop.example/api",
        "resource_type": "fetch",
        "content_type": "application/json",
        "body": b"{}",
        "page_url": _SHOP,
    }
    return stakes.of_send(**{**defaults, **request})  # type: ignore[arg-type]


def test_a_document_posted_with_nothing_of_the_person_passes() -> None:
    """The day a results page changes by a script posting a form with no button."""
    stakes = _serving()

    posted = _sent(
        stakes, resource_type="document", content_type=_FORM_TYPE, body=b"dc=14%2F12%2F2026"
    )

    assert posted == ((), ())


def test_a_document_posted_with_a_contact_is_held_typed_or_not() -> None:
    stakes = _serving()

    posted = _sent(
        stakes, resource_type="document", content_type=_FORM_TYPE, body=b"mail=ada%40example.org"
    )

    assert posted[0] == ("contact",)


def test_a_scripts_send_is_held_for_what_was_typed_never_for_a_shape() -> None:
    """A payload names images and versions in an address's shape: only what was typed counts."""
    stakes = _serving()
    stakes.typed("E-mail", "ada@example.org", identifying=False, page_url=_SHOP)
    stakes.typed("Recherche", "tennis", identifying=False, page_url=_SHOP)

    carrying = _sent(stakes, body=b'{"lead": {"mail": "ada@example.org"}, "q": "tennis"}')
    encoded = _sent(stakes, content_type="text/plain", body=b"mail=ada%40example.org")
    shaped = _sent(stakes, body=b'{"img": "https://cdn.example/logo@2x.png", "mail": "x@y.org"}')

    assert carrying == (("contact",), (("E-mail", "ada@example.org"),))
    assert encoded[0] == ("contact",)
    assert shaped == ((), ())


def test_what_a_declared_field_took_is_remembered_and_a_short_value_is_not() -> None:
    stakes = _serving()
    stakes.typed("Nom", "Hopper", identifying=True, page_url=_SHOP)
    stakes.typed("Initiale", "Ada", identifying=True, page_url=_SHOP)

    assert _sent(stakes, body=b'{"name": "Hopper"}')[0] == ("contact",)
    assert _sent(stakes, body=b'{"country": "Canada", "first": "Ada"}') == ((), ())


async def test_under_account_a_send_asks_unless_it_declares_a_read_or_awaits_no_answer() -> None:
    stakes = _serving()
    await stakes.grant_account(_SHOP)
    query = json.dumps({"query": "{ slots { id } }"}).encode()
    mutation = json.dumps({"query": "mutation { book(slot: 4) { id } }"}).encode()

    assert _sent(stakes, body=b'{"slot": 4}')[0] == ("account",)
    assert _sent(stakes, method="DELETE", body=b"")[0] == ("account",)
    assert _sent(stakes, body=mutation)[0] == ("account",)
    assert _sent(stakes, body=query)[0] == ()
    assert _sent(stakes, resource_type="ping", body=b"clicked=next")[0] == ()
    assert _sent(stakes, url="https://audience.example/collect")[0] == ()


async def test_a_document_asks_when_its_page_or_its_address_is_under_account() -> None:
    stakes = _serving()
    await stakes.grant_account(_SHOP)
    document = {"resource_type": "document", "content_type": _FORM_TYPE, "body": b"slot=4"}

    assert _sent(stakes, **document)[0] == ("account",)
    assert _sent(stakes, url="https://pay.example/go", **document)[0] == ("account",)
    assert (
        _sent(stakes, url="https://pay.example/go", page_url="https://x.example/", **document)[0]
        == ()
    )


def test_without_an_account_a_declared_write_carries_nothing_of_anyone() -> None:
    stakes = _serving()

    assert _sent(stakes, method="PUT", body=b'{"rating": 5}') == ((), ())
    assert _sent(stakes, method="DELETE", body=b"") == ((), ())


def test_a_beacon_carrying_what_was_typed_is_still_a_contact() -> None:
    stakes = _serving()
    stakes.typed("E-mail", "ada@example.org", identifying=False, page_url=_SHOP)

    assert _sent(stakes, resource_type="ping", body=b"id=ada%40example.org")[0] == ("contact",)


# --- the account a context acts under ------------------------------------------------------


async def test_an_account_is_granted_by_site_and_kept_with_the_context() -> None:
    kept: list[str] = []

    async def keep(mark: str) -> None:
        kept.append(mark)

    stakes = ContextStakes()
    stakes.kept_by(keep)

    await stakes.grant_account("https://www.shop.example/login")
    await stakes.grant_account("https://api.shop.example/v1")  # the same site: nothing new
    await stakes.grant_account("https://id.example.org/sso")

    assert stakes.under_account("https://pay.shop.example/")
    assert not stakes.under_account("https://other.example/")
    assert not stakes.under_account("about:blank")
    assert kept == ["shop.example", "shop.example|example.org"]


async def test_another_worker_reads_the_account_from_the_contexts_mark() -> None:
    first = ContextStakes()
    await first.grant_account(_SHOP)
    adopted = ContextStakes()

    adopted.restore(first.mark)

    assert adopted.under_account("https://shop.example/pay")
    assert not ContextStakes().under_account("https://shop.example/pay")


async def test_a_mark_too_long_to_keep_puts_every_site_under_account() -> None:
    """Failing closed: an account the mark could not hold is never forgotten."""
    stakes = ContextStakes()
    for index in range(400):
        await stakes.grant_account(f"https://site-{index}.example-{index}.org/")
    adopted = ContextStakes()
    adopted.restore(stakes.mark)

    assert len(stakes.mark) < 4000
    assert adopted.under_account("https://never-seen.example/")


def test_an_address_the_persons_records_gave_is_known_whatever_its_query() -> None:
    stakes = ContextStakes()
    stakes.serve(_FRENCH, [address_key("https://shop.example/confirm?token=abc")])

    assert stakes.is_private("https://shop.example/confirm?token=abc&x=1")
    assert not stakes.is_private("https://shop.example/")


def test_a_new_task_forgets_the_previous_tasks_addresses_not_the_account() -> None:
    stakes = ContextStakes()
    stakes.serve(_FRENCH, [address_key("https://shop.example/confirm?token=abc")])
    stakes.typed("E-mail", "ada@example.org", identifying=False, page_url=_SHOP)

    stakes.serve(_ADA)

    assert not stakes.is_private("https://shop.example/confirm?token=abc")
    assert stakes.owner is _ADA
    assert _sent(stakes, body=b'{"mail": "ada@example.org"}')[0] == ("contact",)
