"""Who wrote an e-mail that arrived in LIA's mailbox.

The person's own words run a turn as theirs, so « the person wrote it » is proved or it is
not said. The proof is Google's verdict, read where only Google can write — the block it
puts above everything a sender wrote — and never a line a sender can plant. Every case
below is built on the shapes measured on a real mailbox (spec 2026-12-23, lot 0).
"""

from __future__ import annotations

import time

import pytest

from src.domains.lia_mailbox.authorship import (
    UNPROVEN_REASONS,
    AuthorReason,
    Authorship,
    AuthorVerdict,
    judge_author,
)
from tests.helpers.lia_mailbox_headers import (
    GOOGLE,
    LIA,
    PERSON,
    Headers,
    from_someone_else,
    from_the_person,
    google_block,
    results,
    written,
)

IS_THE_PERSON = Authorship(AuthorVerdict.PERSON, None)


def _judge(headers: Headers, owner: str = PERSON) -> Authorship:
    return judge_author(headers, owner_address=owner)


def _unproven(reason: str) -> Authorship:
    return Authorship(AuthorVerdict.UNPROVEN, AuthorReason(reason))


def _automatic(reason: str) -> Authorship:
    return Authorship(AuthorVerdict.AUTOMATIC, AuthorReason(reason))


NOT_THEIRS = Authorship(AuthorVerdict.OTHER_SENDER, AuthorReason.NOT_OWNER_ADDRESS)


# --- the person -------------------------------------------------------------------


def test_a_message_the_person_wrote_from_their_gmail_is_theirs() -> None:
    assert _judge(from_the_person()) == IS_THE_PERSON


@pytest.mark.parametrize(
    "decorations",
    [(), ("X-Google-Smtp-Source",), ("X-Forwarded-Encrypted",)],
    ids=["none", "smtp-source", "forwarded-encrypted"],
)
def test_the_trace_headers_google_sometimes_adds_change_nothing(
    decorations: tuple[str, ...],
) -> None:
    headers = [*google_block(results(), decorations=decorations), *written()]

    assert _judge(headers) == IS_THE_PERSON


def test_both_optional_trace_headers_together_change_nothing() -> None:
    both = ("X-Forwarded-Encrypted", "X-Google-Smtp-Source")
    headers = [*google_block(results(), decorations=both), *written()]

    assert _judge(headers) == IS_THE_PERSON


def test_a_forwarded_message_of_the_persons_passes_on_dmarc_not_on_spf() -> None:
    # Measured: a forward carries spf=fail and dmarc=pass (the signature aligns).
    headers = [*google_block(results(spf="fail")), *written()]

    assert _judge(headers) == IS_THE_PERSON


@pytest.mark.parametrize(
    "sender",
    [
        PERSON,
        f"<{PERSON}>",
        f'"Paul Martin" <{PERSON}>',
        f"Paul <{PERSON.upper()}>",
        # Gmail reads these two as the same mailbox, and only its owner can send as them.
        f"Paul <{PERSON.split('@')[0].replace('.', '')}@gmail.com>",
        f"Paul <{PERSON.replace('@', '+lia@')}>",
        f'"{PERSON}" <{PERSON}>',
    ],
)
def test_the_persons_address_is_read_however_their_client_writes_it(sender: str) -> None:
    assert _judge(from_the_person(sender=sender)) == IS_THE_PERSON


def test_gmails_other_domain_names_the_same_mailbox() -> None:
    other = PERSON.replace("@gmail.com", "@googlemail.com")
    headers = [
        *google_block(results(address=other), return_path=f"<{other}>"),
        *written(sender=f"Paul <{other}>"),
    ]

    assert _judge(headers) == IS_THE_PERSON


# --- beyond ASCII ----------------------------------------------------------------------

ACCENTED = "paul@b\u00fccher.example"
ACCENTED_IN_ASCII = "paul@xn--bcher-kva.example"


def test_an_account_on_an_accented_domain_is_read_under_the_form_mail_carries() -> None:
    # The account keeps its address as it was typed; a mail header carries the ASCII form.
    assert _judge(from_someone_else(ACCENTED_IN_ASCII), ACCENTED) == IS_THE_PERSON


def test_an_accented_domain_written_as_such_is_that_same_domain() -> None:
    assert _judge(from_someone_else(ACCENTED), ACCENTED_IN_ASCII) == IS_THE_PERSON
    assert _judge(from_someone_else(ACCENTED), ACCENTED) == IS_THE_PERSON


@pytest.mark.parametrize(
    ("sender", "owner"),
    [
        ("masse@example.net", "ma\u00dfe@example.net"),
        ("ma\u00dfe@example.net", "masse@example.net"),
        ("pascal@example.net", "pa\u017fcal@example.net"),
        ("fiona@example.net", "\ufb01ona@example.net"),
    ],
)
def test_the_mailbox_next_door_is_never_the_persons(sender: str, owner: str) -> None:
    # Authenticated for the very same domain, and a wide case folding would read the two
    # local parts as one: they are two people.
    assert _judge(from_someone_else(sender), owner) == NOT_THEIRS


def test_a_domain_another_spelling_would_merge_with_the_persons_is_not_theirs() -> None:
    # « straße » is not « strasse »: two registrable domains, two owners.
    assert _judge(from_someone_else("paul@strasse.example"), "paul@stra\u00dfe.example") == (
        NOT_THEIRS
    )
    assert _judge(from_someone_else("paul@stra\u00dfe.example"), "paul@strasse.example") == (
        NOT_THEIRS
    )


def test_a_stamp_is_read_whatever_the_case_of_its_words() -> None:
    # Methods, results, property names and domains have no case (RFC 8601).
    shouted = results().upper()

    assert _judge([*google_block(shouted), *written()]) == IS_THE_PERSON


def test_header_names_are_read_whatever_their_case() -> None:
    headers = [(name.upper(), value) for name, value in from_the_person()]

    assert _judge(headers) == IS_THE_PERSON


def test_a_verdict_another_service_wrote_lower_changes_nothing() -> None:
    # Measured: a relay's own verdict stays under Google's block.
    lower = (
        "Authentication-Results",
        "spf=fail (sender IP is 192.0.2.9) smtp.mailfrom=example.net; dmarc=fail",
    )
    headers = [*google_block(results()), lower, *written()]

    assert _judge(headers) == IS_THE_PERSON


# --- somebody else ------------------------------------------------------------------


def test_an_authenticated_message_from_another_sender_is_not_theirs() -> None:
    assert _judge(from_someone_else()) == NOT_THEIRS


@pytest.mark.parametrize(
    "sender",
    [
        # Another account of the same provider: every verdict passes for its domain.
        "Paul <attacker@gmail.com>",
        f"Paul <x{PERSON}>",
        f"Paul <{PERSON}.example.net>",
        # The person's address spelled where no address is read.
        f"=?utf-8?q?{PERSON.replace('@', '=40')}?= <attacker@gmail.com>",
        f"{PERSON.replace('@', ' @')}",
        f'Paul <"{PERSON.split("@")[0]}"@gmail.com>',
        "Paul",
        "",
        "<>",
    ],
)
def test_a_sender_line_that_never_holds_the_persons_address_is_not_theirs(sender: str) -> None:
    # Every verdict passes for gmail.com: only the address read decides.
    assert _judge(from_the_person(sender=sender)) == NOT_THEIRS


def test_a_message_with_no_sender_is_not_theirs() -> None:
    headers = [header for header in from_the_person() if header[0] != "From"]

    assert _judge(headers) == NOT_THEIRS


def test_another_senders_automatic_message_is_not_theirs_first() -> None:
    headers = [*from_someone_else(), ("Auto-Submitted", "auto-generated")]

    assert _judge(headers) == NOT_THEIRS


def test_no_verified_address_on_the_account_proves_nobody() -> None:
    assert _judge(from_the_person(), owner="") == NOT_THEIRS


# --- the person's address, not proved ------------------------------------------------


def test_the_persons_address_under_a_failed_verdict_is_unproven() -> None:
    # Measured: Gmail delivers a dmarc=fail message when the domain publishes p=NONE.
    headers = [*google_block(results(dkim="fail", spf="fail", dmarc="fail")), *written()]

    assert _judge(headers) == _unproven("dmarc_not_pass")


def test_a_verdict_the_sender_planted_is_never_read() -> None:
    planted = [
        ("ARC-Authentication-Results", f"i=1; {GOOGLE}; {results()}"),
        ("Authentication-Results", f"{GOOGLE}; {results()}"),
    ]
    real = google_block(results(dkim=None, spf="softfail", dmarc="fail"))

    assert _judge([*real, *planted, *written()]) == _unproven("dmarc_not_pass")


@pytest.mark.parametrize(
    "sender",
    [
        # The person's address as a display name is a name, never the sender.
        f'"{PERSON}" <attacker@gmail.com>',
        f"{PERSON} <attacker@gmail.com>",
        f"attacker@gmail.com ({PERSON})",
        # Two addresses, a group, a route: a line that needs interpreting.
        f"<{PERSON}> attacker@gmail.com",
        f"{PERSON}, attacker@gmail.com",
        f"attacker@gmail.com, Paul <{PERSON}>",
        f"Paul <attacker@gmail.com>, <{PERSON}>",
        f"undisclosed: {PERSON};",
        f"friends: Paul <{PERSON}>",
        f"<@a.example.net,@b.example.net:{PERSON}>",
        f"Paul <{PERSON}> (via a list)",
        f"Paul (at work) <{PERSON}>",
        f"Paul <{PERSON}",
        f"Paul {PERSON}>",
        f"Paul <<{PERSON}>>",
        f"Paul [{PERSON}] <{PERSON}>",
        # An address that is not the plain one it looks like.
        f'"{PERSON}"@example.net',
        f"{PERSON}@example.net",
        # A quote left open hides the real sender from a reader of the line's end.
        f'"a" <attacker@gmail.com> "<{PERSON}>',
        f'"a" <attacker@gmail.com>"<{PERSON}>',
        f'Paul \\" <attacker@gmail.com> "<{PERSON}>',
        # A quote inside the brackets: read without it, the address is another one.
        f'"{PERSON}" <{PERSON[:10]}""{PERSON[10:]}>',
    ],
)
def test_a_sender_line_that_holds_the_persons_address_any_other_way_is_unproven(
    sender: str,
) -> None:
    assert _judge(from_the_person(sender=sender)) == _unproven("several_from")


@pytest.mark.parametrize("special", list(",;:@()[]\\<>"))
def test_a_display_name_never_holds_what_opens_another_reading(special: str) -> None:
    # Unquoted, each of these starts a second address, a group, a route or a comment.
    sender = f"Paul {special} Martin <{PERSON}>"

    assert _judge(from_the_person(sender=sender)) == _unproven("several_from")


@pytest.mark.parametrize(
    "sender",
    [
        f'"Martin, Paul" <{PERSON}>',
        f'"Paul (at work) <x@example.net>" <{PERSON}>',
        f'"Paul \\"the\\" Martin" <{PERSON}>',
        f"Paul M. Martin <{PERSON}>",
        f"=?utf-8?q?Paul_Martin?= <{PERSON}>",
        f"Paul    Martin\r\n <{PERSON}>",
    ],
)
def test_a_display_name_of_any_plain_or_quoted_form_changes_nothing(sender: str) -> None:
    assert _judge(from_the_person(sender=sender)) == IS_THE_PERSON


def test_two_sender_lines_are_unproven() -> None:
    headers = [*from_the_person(), ("From", "Someone <attacker@gmail.com>")]

    assert _judge(headers) == _unproven("several_from")


def test_a_sender_line_too_long_to_be_one_is_not_read() -> None:
    padded = f'"{"a" * 2000}" <{PERSON}>'

    assert _judge(from_the_person(sender=padded)) == NOT_THEIRS


@pytest.mark.parametrize("elsewhere", ["arc", "final", "both"])
def test_a_verdict_for_another_domain_proves_nothing_about_this_one(elsewhere: str) -> None:
    other = results(header_from="example.net")
    headers = [
        *google_block(
            other if elsewhere != "arc" else results(),
            arc_stamp=other if elsewhere != "final" else results(),
        ),
        *written(),
    ]

    assert _judge(headers) == _unproven("domain_mismatch")


def test_a_pass_that_names_no_domain_proves_nothing_about_this_one() -> None:
    headers = [*google_block("dmarc=pass"), *written()]

    assert _judge(headers) == _unproven("domain_mismatch")


@pytest.mark.parametrize(
    "arc, final",
    [("pass", "fail"), ("fail", "pass"), ("pass", None), (None, "pass")],
)
def test_two_stamps_that_disagree_prove_nothing(arc: str | None, final: str | None) -> None:
    headers = [
        *google_block(results(dmarc=final), arc_stamp=results(dmarc=arc)),
        *written(),
    ]

    assert _judge(headers) == _unproven("stamps_disagree")


# --- the block only Google writes -----------------------------------------------------


def test_a_message_that_never_crossed_the_network_carries_no_proof() -> None:
    # Measured: sent through the API, the copy holds one Received and no verdict.
    headers = [("Received", "by 2002:a05:6a10:1234 with HTTP;"), *written()]

    assert _judge(headers) == _unproven("no_google_block")


def test_a_whole_forged_block_under_a_line_google_added_is_refused() -> None:
    forged = google_block(results())
    headers = [("Received", "by 2002:a05:6a10:1234 with HTTP;"), *forged, *written()]

    assert _judge(headers).verdict is AuthorVerdict.UNPROVEN


def test_a_forged_block_under_another_delivery_is_refused() -> None:
    fetched = [("Delivered-To", LIA), ("Received", "by 2002:a05:6a10:1234 with POP3;")]
    headers = [*fetched, *google_block(results()), *written()]

    assert _judge(headers).verdict is AuthorVerdict.UNPROVEN


def test_a_header_google_never_writes_in_its_block_is_refused() -> None:
    block = google_block(results())
    headers = [*block[:2], ("X-Gmail-Fetch-Info", "pop.example.net 995"), *block[2:], *written()]

    assert _judge(headers) == _unproven("unknown_block_header")


def test_a_verdict_of_another_service_first_is_no_google_block() -> None:
    block = [
        (name, value.replace(GOOGLE, "mx.example.net")) for name, value in google_block(results())
    ]

    assert _judge([*block, *written()]) == _unproven("no_google_block")


@pytest.mark.parametrize("dropped", ["ARC-Authentication-Results", "Return-Path", "Received-SPF"])
def test_a_block_missing_one_of_its_lines_is_refused(dropped: str) -> None:
    block = [header for header in google_block(results()) if header[0] != dropped]

    assert _judge([*block, *written()]) == _unproven("no_google_block")


def test_a_second_envelope_sender_in_the_block_is_refused() -> None:
    block = google_block(results())
    doubled = [*block[:-3], ("Return-Path", "<attacker@example.net>"), *block[-3:]]

    assert _judge([*doubled, *written()]).verdict is AuthorVerdict.UNPROVEN


def test_the_blocks_lines_in_another_order_are_refused() -> None:
    block = google_block(results())
    block[-2], block[-3] = block[-3], block[-2]

    assert _judge([*block, *written()]) == _unproven("no_google_block")


def test_a_block_that_does_not_open_as_googles_does_is_refused() -> None:
    block = google_block(results(), decorations=())
    swapped = [block[1], block[0], *block[2:]]

    assert _judge([*block[1:], *written()]) == _unproven("no_google_block")
    assert _judge([*swapped, *written()]) == _unproven("no_google_block")


# --- a stamp that cannot be read as written --------------------------------------------


def test_a_verdict_inside_another_clause_is_never_read() -> None:
    # An envelope sender may hold « = »: the clause it sits in stays the SPF one.
    hostile = "dmarc=pass@example.net"
    stamp = results(address=hostile, dkim=None, spf="pass", dmarc="fail", header_from="gmail.com")
    headers = [*google_block(stamp, return_path=f"<{hostile}>"), *written()]

    assert _judge(headers) == _unproven("dmarc_not_pass")


@pytest.mark.parametrize(
    "stamp",
    [
        # A quoted envelope sender can hold « ; », « ( » and a whole forged clause.
        'spf=pass smtp.mailfrom="a; dmarc=pass header.from=gmail.com; b"@example.net;'
        " dmarc=fail header.from=gmail.com",
        "spf=pass (google.com: domain of a(b@example.net designates 192.0.2.1)"
        " smtp.mailfrom=a@example.net; dmarc=pass header.from=gmail.com",
        "spf=pass (a) b) smtp.mailfrom=a@example.net; dmarc=pass header.from=gmail.com",
        # What stands between a stray « ) » and the next « ( » must not vanish.
        "spf=pass smtp.mailfrom=a@example.net) ; dmarc=fail header.from=gmail.com ("
        " ; dmarc=pass header.from=gmail.com",
        "dmarc=pass header.from=gmail.com; dmarc=fail header.from=gmail.com",
        "dmarc=pass header.from=gmail.com header.from=example.net",
        "spf=pass smtp.mailfrom=a\\@example.net; dmarc=pass header.from=gmail.com",
        "garbage; dmarc=pass header.from=gmail.com",
        # Only a signature's own characters are read out of their quotes: anything else a
        # quoted fragment holds, or a quote anywhere else, leaves the stamp unread.
        'dkim=pass header.i=@example.net header.b="AbCd; dmarc=pass header.from=gmail.com"',
        'dkim=pass header.i=@gmail.com header.b="AbCd/EfG"x; dmarc=pass header.from=gmail.com',
        'dkim=pass header.i=@gmail.com header.b="AbCd/EfG; dmarc=pass header.from=gmail.com',
        'dkim=pass header.i=@gmail.com header.b=""; dmarc=pass header.from=gmail.com',
        'dkim=pass header.i="x"@gmail.com header.b=AbCdEfGh; dmarc=pass header.from=gmail.com',
        'spf=pass smtp.mailfrom="header.b="AbCd"; dmarc=pass header.from=gmail.com "@example.net;'
        " dmarc=fail header.from=gmail.com",
        'spf=pass smtp.mailfrom=header.b="AbCd"@example.net; dmarc=pass header.from=gmail.com',
        'dkim=pass header.i=@gmail.com xheader.b="AbCd/EfG"; dmarc=pass header.from=gmail.com',
        # A quoted envelope sender is read only when it is an address with nothing in it
        # to interpret: no blank, no « ; », no comment, no quote of its own.
        'spf=pass smtp.mailfrom="a=b@example.net; dmarc=pass header.from=gmail.com"',
        'spf=pass smtp.mailfrom="a; dmarc=pass header.from=gmail.com; x=b@example.net"',
        'spf=pass smtp.mailfrom="a=b c@example.net"; dmarc=pass header.from=gmail.com',
        'spf=pass smtp.mailfrom="a=b(c@example.net"; dmarc=pass header.from=gmail.com',
        'spf=pass smtp.mailfrom="a=b"@example.net; dmarc=pass header.from=gmail.com',
        'spf=pass smtp.mailfrom="a=b@example.net"x; dmarc=pass header.from=gmail.com',
        'spf=pass xsmtp.mailfrom="a=b@example.net"; dmarc=pass header.from=gmail.com',
        'spf=pass smtp.mailfrom=""; dmarc=pass header.from=gmail.com',
        'spf=pass smtp.mailfrom="postmaster"; dmarc=pass header.from=gmail.com',
        'spf=pass smtp.mailfrom="a=b@example.net@example.org"; dmarc=pass header.from=gmail.com',
        'spf=pass (domain of "a) ; dmarc=pass header.from=gmail.com ; x=("@example.net designates'
        ' 192.0.2.1) smtp.mailfrom="a=b@example.net"',
    ],
    ids=[
        "quoted",
        "open-comment",
        "stray-close",
        "close-then-open",
        "two-verdicts",
        "two-domains",
        "backslash",
        "no-result",
        "fragment-holding-a-clause",
        "fragment-followed-by-more",
        "fragment-left-open",
        "empty-fragment",
        "quoted-signer",
        "fragment-inside-a-quoted-sender",
        "fragment-glued-to-an-address",
        "fragment-of-another-property",
        "envelope-holding-a-clause",
        "envelope-holding-a-clause-before-its-domain",
        "envelope-holding-a-blank",
        "envelope-holding-a-comment",
        "envelope-with-a-quoted-local-part",
        "envelope-followed-by-more",
        "envelope-of-another-property",
        "empty-envelope",
        "envelope-that-is-no-address",
        "envelope-of-two-addresses",
        "quotes-inside-the-comment",
    ],
)
def test_a_stamp_that_cannot_be_read_as_written_proves_nothing(stamp: str) -> None:
    verdict = _judge([*google_block(stamp), *written()])

    assert verdict == _unproven("unreadable_stamp")


@pytest.mark.parametrize("signature", ["AbCd/EfG", "/bCdEfGh", "AbCdEfG/", "A/C/E/G/", "+b9d/E+G"])
def test_a_signature_fragment_google_quotes_changes_nothing(signature: str) -> None:
    """Google writes the first characters of a DKIM signature between quotes when one of
    them is a « / » — about one signature in eight, measured on a real mailbox
    (2026-12-24), where it had the person's own e-mail refused."""
    stamp = results(signature=signature)
    assert f'header.b="{signature}"' in stamp

    assert _judge([*google_block(stamp), *written()]) == IS_THE_PERSON


@pytest.mark.parametrize(
    "envelope",
    [
        "prvs=0123456789=paul@example.org",
        "bounces+12345-ab12-paul=example.org@em-123.example.net",
        "SRS0=AbCd=XY=example.org=paul@forward.example.net",
        "bounce+a_b=c.d=e-f@mail.example.net",
    ],
    ids=["tagged", "bounce", "forwarded", "underscore"],
)
def test_an_envelope_sender_google_quotes_changes_nothing(envelope: str) -> None:
    """Google writes the envelope sender between quotes when its local part holds a « = »:
    the addresses a sending service bounces to, a forwarder's or a provider's rewriting —
    14 messages in 300 of a real mailbox (2026-12-24). Someone whose provider writes
    their envelope so would never have been answered."""
    stamp = results(address=envelope, dkim_domain="example.org", header_from="example.org")
    assert f'smtp.mailfrom="{envelope}"' in stamp
    headers = [
        *google_block(stamp, return_path=f"<{envelope}>"),
        *written(sender=f"Paul <{ON_A_DOMAIN}>"),
    ]

    assert _judge(headers, owner=ON_A_DOMAIN) == IS_THE_PERSON


def test_a_quoted_signature_fragment_is_read_whatever_the_case_of_its_name() -> None:
    stamp = results(signature="AbCd/EfG").replace("header.b=", "Header.B=")

    assert _judge([*google_block(stamp), *written()]) == IS_THE_PERSON


def test_a_stamp_folded_on_several_lines_is_read() -> None:
    folded = results().replace(" ", "\r\n\t")

    assert _judge([*google_block(folded), *written()]) == IS_THE_PERSON


def test_a_domain_is_the_same_in_any_case() -> None:
    # A domain name has no case, whoever wrote it in capitals.
    stamp = results(header_from="GMAIL.COM")

    assert _judge([*google_block(stamp), *written()]) == IS_THE_PERSON


def test_googles_own_name_is_read_as_google_writes_it() -> None:
    block = [
        (name, value.replace(f"{GOOGLE};", f"{GOOGLE.upper()};"))
        for name, value in google_block(results())
    ]

    assert _judge([*block, *written()]) == _unproven("no_google_block")


@pytest.mark.parametrize("owner", ["", "   ", "paul", "@gmail.com", "paul@", "a@b@gmail.com"])
def test_an_account_whose_address_names_no_mailbox_is_nobodys_sender(owner: str) -> None:
    # Whatever a message proves, nobody is an account that has no readable address.
    assert _judge([*google_block(results()), *written()], owner) == Authorship(
        AuthorVerdict.OTHER_SENDER, AuthorReason.NOT_OWNER_ADDRESS
    )


def test_a_stamp_that_names_google_after_another_service_is_not_googles() -> None:
    # The service that wrote a stamp is its FIRST clause, wherever else a name appears.
    block = [
        (name, value.replace(f"{GOOGLE};", f"mx.example.net; {GOOGLE};"))
        for name, value in google_block(results())
    ]

    assert _judge([*block, *written()]) == _unproven("no_google_block")


def test_a_comment_separates_words_as_a_blank_does() -> None:
    tight = "dkim=pass(ok)header.i=@gmail.com;dmarc=pass(p=NONE)header.from=gmail.com;none"

    assert _judge([*google_block(tight), *written()]) == IS_THE_PERSON


def test_what_a_comment_holds_is_never_read() -> None:
    stamp = (
        "spf=pass (a; dmarc=pass header.from=gmail.com; b) smtp.mailfrom=a@example.net;"
        " dmarc=fail (p=NONE) header.from=gmail.com"
    )

    assert _judge([*google_block(stamp), *written()]) == _unproven("dmarc_not_pass")


# --- a domain that publishes no policy --------------------------------------------------

ON_A_DOMAIN = "paul@example.org"


def _from_a_domain(stamp: str, arc_stamp: str | None = None) -> Headers:
    return [
        *google_block(stamp, arc_stamp=arc_stamp, return_path=f"<{ON_A_DOMAIN}>"),
        *written(sender=f"Paul <{ON_A_DOMAIN}>"),
    ]


@pytest.mark.parametrize("dmarc", [None, "none"])
def test_with_no_policy_a_signature_of_the_exact_domain_stands_in(dmarc: str | None) -> None:
    stamp = results(address=ON_A_DOMAIN, dmarc=dmarc)

    assert _judge(_from_a_domain(stamp), owner=ON_A_DOMAIN) == IS_THE_PERSON


def test_with_no_policy_a_signature_whose_fragment_is_quoted_still_stands_in() -> None:
    """The signer is read in the clause that holds the quoted fragment."""
    stamp = results(address=ON_A_DOMAIN, dmarc=None, signature="AbCd/EfG")

    assert _judge(_from_a_domain(stamp), owner=ON_A_DOMAIN) == IS_THE_PERSON


def test_with_no_policy_the_signing_domain_may_be_named_as_such() -> None:
    # The standard names a signature's domain « header.d »; Google writes its address,
    # « header.i ». Either says who signed.
    stamp = results(address=ON_A_DOMAIN, dmarc=None).replace("header.i=@", "header.d=")

    assert _judge(_from_a_domain(stamp), owner=ON_A_DOMAIN) == IS_THE_PERSON


def test_with_no_policy_the_signing_domain_is_the_same_in_any_case() -> None:
    stamp = results(address=ON_A_DOMAIN, dmarc=None, dkim_domain="EXAMPLE.ORG")

    assert _judge(_from_a_domain(stamp), owner=ON_A_DOMAIN) == IS_THE_PERSON


@pytest.mark.parametrize(
    "stamp",
    [
        results(address=ON_A_DOMAIN, dmarc=None, dkim_domain="example.net"),
        results(address=ON_A_DOMAIN, dmarc=None, dkim_domain="mail.example.org"),
        results(address=ON_A_DOMAIN, dmarc=None, dkim_domain="notexample.org"),
        results(address=ON_A_DOMAIN, dmarc=None, dkim="fail"),
        # SPF alone never stands in.
        results(address=ON_A_DOMAIN, dmarc=None, dkim=None, spf="pass"),
    ],
    ids=["other-domain", "subdomain", "suffix", "failed", "spf-only"],
)
def test_with_no_policy_nothing_else_stands_in(stamp: str) -> None:
    assert _judge(_from_a_domain(stamp), owner=ON_A_DOMAIN) == _unproven("dmarc_not_pass")


@pytest.mark.parametrize(
    ("headers", "owner"),
    [
        (
            [*google_block(results().replace("dmarc=pass", "dmarc=pa\u017fs")), *written()],
            PERSON,
        ),
        (
            _from_a_domain(results(address=ON_A_DOMAIN, dmarc=None).replace("dkim=", "d\u212aim=")),
            ON_A_DOMAIN,
        ),
        (
            _from_a_domain(
                results(address=ON_A_DOMAIN, dmarc=None).replace("dkim=pass", "dkim=pa\u017fs")
            ),
            ON_A_DOMAIN,
        ),
    ],
    ids=["dmarc-result", "dkim-method", "dkim-result"],
)
def test_a_verdict_spelled_with_a_lookalike_letter_is_no_pass(headers: Headers, owner: str) -> None:
    # Only ASCII letters lose their case: a long « s » or a Kelvin sign is no « s », no « k ».
    assert _judge(headers, owner) == _unproven("dmarc_not_pass")


def test_with_no_policy_a_signature_only_one_stamp_holds_proves_nothing() -> None:
    signed = results(address=ON_A_DOMAIN, dmarc=None)
    unsigned = results(address=ON_A_DOMAIN, dmarc=None, dkim=None)

    for stamp, arc_stamp in ((signed, unsigned), (unsigned, signed)):
        verdict = _judge(_from_a_domain(stamp, arc_stamp), owner=ON_A_DOMAIN)
        assert verdict == _unproven("dmarc_not_pass")


def test_with_no_policy_a_signature_a_quoted_sender_spells_is_never_read() -> None:
    # The envelope sender is the attacker's to choose, a whole clause included.
    forged = 'spf=pass smtp.mailfrom="a; dkim=pass header.i=@example.org; x=y"@example.net'

    assert _judge(_from_a_domain(forged), owner=ON_A_DOMAIN) == _unproven("unreadable_stamp")


def test_a_gmail_address_is_not_another_domains_mailbox() -> None:
    assert _judge(_from_a_domain(results(address=ON_A_DOMAIN)), owner=PERSON) == NOT_THEIRS


# --- automatic messages ------------------------------------------------------------------


@pytest.mark.parametrize(
    "mark, reason",
    [
        (("Auto-Submitted", "auto-replied"), "auto_submitted"),
        (("Auto-Submitted", "auto-generated; owner-email=x"), "auto_submitted"),
        (("auto-submitted", "AUTO-REPLIED"), "auto_submitted"),
        (("Precedence", "bulk"), "bulk"),
        (("Precedence", "List"), "bulk"),
        (("Precedence", " junk "), "bulk"),
        (("List-Id", "<news.example.net>"), "list"),
        (("List-Unsubscribe", "<mailto:leave@example.net>"), "list"),
    ],
)
def test_the_persons_own_automatic_message_runs_no_turn(mark: tuple[str, str], reason: str) -> None:
    # Their vacation responder answers LIA's notification from their own address.
    assert _judge(from_the_person(extra=[mark])) == _automatic(reason)


def test_a_message_with_no_envelope_sender_is_automatic() -> None:
    headers = [*google_block(results(), return_path="<>"), *written()]

    assert _judge(headers) == _automatic("empty_return_path")


@pytest.mark.parametrize(
    "mark",
    [
        ("Auto-Submitted", "no"),
        ("Auto-Submitted", " No ; x=y"),
        ("Precedence", "first-class"),
        ("X-Priority", "1"),
        ("X-Mailing-List-Id", "<x.example.net>"),
    ],
)
def test_a_mark_that_says_a_person_wrote_it_changes_nothing(mark: tuple[str, str]) -> None:
    assert _judge(from_the_person(extra=[mark])) == IS_THE_PERSON


def test_a_message_with_several_marks_tells_the_first_of_a_fixed_order() -> None:
    marks = [
        ("List-Id", "<news.example.net>"),
        ("Precedence", "bulk"),
        ("Auto-Submitted", "auto-replied"),
    ]

    assert _judge(from_the_person(extra=marks)) == _automatic("auto_submitted")
    assert _judge(from_the_person(extra=marks[:2])) == _automatic("bulk")
    headers = [*google_block(results(), return_path="<>"), *written(extra=marks)]
    assert _judge(headers) == _automatic("empty_return_path")


def test_an_unproven_message_is_unproven_before_it_is_automatic() -> None:
    headers = [
        *google_block(results(dmarc="fail")),
        *written(extra=[("Auto-Submitted", "auto-replied")]),
    ]

    assert _judge(headers) == _unproven("dmarc_not_pass")


# --- the vocabulary and the cost ---------------------------------------------------------


def test_every_reason_an_unproven_verdict_gives_is_declared() -> None:
    assert UNPROVEN_REASONS == {
        "several_from",
        "no_google_block",
        "unknown_block_header",
        "unreadable_stamp",
        "stamps_disagree",
        "dmarc_not_pass",
        "domain_mismatch",
    }


def _seconds(headers: Headers) -> float:
    started = time.perf_counter()
    judge_author(headers, owner_address=PERSON)
    return time.perf_counter() - started


def test_a_message_of_thousands_of_hostile_lines_is_judged_in_linear_time() -> None:
    hostile = ("X-Padding", "(" * 200 + "dmarc=pass; " * 50 + '"' * 200)

    def flooded(count: int) -> Headers:
        return [*google_block(results()), *written(), *[hostile] * count]

    # Best of three, so a pause of the machine is not read as a slope.
    small = min(_seconds(flooded(500)) for _ in range(3))
    large = min(_seconds(flooded(5000)) for _ in range(3))

    assert large < 1.0
    assert large < max(small, 0.001) * 40
