"""Header lists shaped like what Gmail hands over, for the tests of LIA's own mailbox.

The shapes are the ones measured on a real mailbox (lot 0 of the spec, 2026-12-23):
every message that arrived over the network starts with the block Google writes — its
verdict last — and whatever the sender wrote follows. Every address is fictional: the
Gmail ones carry a local part longer than Gmail allows, so they can name no account.
"""

from __future__ import annotations

from collections.abc import Sequence

#: The account's verified address, and the mailbox the person created for LIA.
PERSON = "the.person.of.this.fixture.is.fictional@gmail.com"
LIA = "the.assistant.of.this.fixture.is.fictional@gmail.com"
SOMEONE = "someone@example.net"

GOOGLE = "mx.google.com"

Headers = list[tuple[str, str]]


def results(
    *,
    address: str = PERSON,
    dkim: str | None = "pass",
    dkim_domain: str | None = None,
    spf: str = "pass",
    dmarc: str | None = "pass",
    header_from: str | None = None,
    signature: str = "AbCdEfGh",
) -> str:
    """The verdicts of one stamp, as Google writes them.

    Args:
        address: The envelope sender the SPF clause names.
        dkim: The DKIM result, None for a message that carries no signature.
        dkim_domain: The signing domain, the address's own by default.
        spf: The SPF result.
        dmarc: The DMARC result, None when the stamp carries no DMARC verdict.
        header_from: The domain DMARC judged, the address's own by default.
        signature: The first characters of the DKIM signature. Google writes them between
            quotes when one of them is a « / », which no bare word may hold (measured on a
            real mailbox, 2026-12-24: about one signature in eight).

    Returns:
        The clauses, « ; »-separated, with Google's comments.
    """
    domain = address.rsplit("@", 1)[1]
    clauses: list[str] = []
    if dkim is not None:
        fragment = f'"{signature}"' if "/" in signature else signature
        clauses.append(
            f"dkim={dkim} header.i=@{dkim_domain or domain} header.s=20230601 header.b={fragment}"
        )
    # The envelope sender is written bare in the comment and, when its local part holds a
    # « = » (a bounce address, a forwarder's rewriting), between quotes as the property's
    # value (measured on a real mailbox, 2026-12-24: 14 messages in 300).
    envelope = f'"{address}"' if "=" in address.rsplit("@", 1)[0] else address
    clauses.append(
        f"spf={spf} (google.com: domain of {address} designates 192.0.2.41 as permitted sender)"
        f" smtp.mailfrom={envelope}"
    )
    if dmarc is not None:
        clauses.append(
            f"dmarc={dmarc} (p=NONE sp=QUARANTINE dis=NONE) header.from={header_from or domain}"
        )
        clauses.append(f"dara={dmarc} header.i=@{domain}")
    return ";\n       ".join(clauses)


def google_block(
    stamp: str,
    *,
    arc_stamp: str | None = None,
    return_path: str = f"<{PERSON}>",
    decorations: Sequence[str] = ("X-Google-Smtp-Source",),
) -> Headers:
    """The leading block Google writes on a message received from the network.

    Args:
        stamp: The verdicts of its ``Authentication-Results``.
        arc_stamp: The verdicts of its ``ARC-Authentication-Results``, the same by default.
        return_path: The envelope sender Google recorded.
        decorations: The optional trace headers between the first ``Received`` and
            ``X-Received`` (``X-Google-Smtp-Source``, ``X-Forwarded-Encrypted``).

    Returns:
        The block, its ``Authentication-Results`` last.
    """
    return [
        ("Delivered-To", LIA),
        ("Received", "by 2002:a05:6a10:1234:b0:567:89ab:cdef with SMTP id ab1csp123456pxc;"),
        *[(name, "AGHT+IExampleExampleExample") for name in decorations],
        ("X-Received", "by 2002:a17:90b:1234:b0:567:89ab:cdef with SMTP id cd2mr123456pjb.1;"),
        (
            "ARC-Seal",
            "i=1; a=rsa-sha256; t=1766494931; cv=none; d=google.com; s=arc-20240605; b=Ex",
        ),
        (
            "ARC-Message-Signature",
            "i=1; a=rsa-sha256; c=relaxed/relaxed; d=google.com; s=arc-20240605;"
            " h=to:subject:message-id:date:from:mime-version:dkim-signature; bh=Ex=; b=Ex",
        ),
        ("ARC-Authentication-Results", f"i=1; {GOOGLE};\n       {arc_stamp or stamp}"),
        ("Return-Path", return_path),
        (
            "Received",
            f"from mail-sor-f41.example.net (mail-sor-f41.example.net. [192.0.2.41]) by {GOOGLE}"
            f" with SMTPS id ef3sor123456pgb.1 for <{LIA}> (Google Transport Security);",
        ),
        ("Received-SPF", "pass (google.com: domain of the sender designates 192.0.2.41);"),
        ("Authentication-Results", f"{GOOGLE};\n       {stamp}"),
    ]


def written(
    *,
    sender: str = f"Paul <{PERSON}>",
    subject: str = "Courses",
    message_id: str = "<CAExample1@mail.gmail.com>",
    extra: Sequence[tuple[str, str]] = (),
) -> Headers:
    """What the sender's own system wrote, under Google's block.

    Args:
        sender: The ``From`` header value.
        subject: The subject.
        message_id: The ``Message-ID``.
        extra: More headers of the sender's (a reply's ``In-Reply-To``, automatic marks).

    Returns:
        The sender's headers, in the order Gmail writes them.
    """
    return [
        ("DKIM-Signature", "v=1; a=rsa-sha256; c=relaxed/relaxed; d=gmail.com; s=20230601; b=Ex"),
        ("X-Google-DKIM-Signature", "v=1; a=rsa-sha256; c=relaxed/relaxed; d=1e100.net; b=Ex"),
        ("X-Gm-Message-State", "AOJu0YExampleExample"),
        ("MIME-Version", "1.0"),
        ("From", sender),
        ("Date", "Wed, 23 Dec 2026 14:02:11 +0100"),
        ("Message-ID", message_id),
        ("Subject", subject),
        ("To", LIA),
        *extra,
        ("Content-Type", 'multipart/alternative; boundary="000000000000example"'),
    ]


def from_the_person(
    *, sender: str = f"Paul <{PERSON}>", extra: Sequence[tuple[str, str]] = ()
) -> Headers:
    """A message the person wrote from their Gmail: every verdict passes."""
    return [*google_block(results()), *written(sender=sender, extra=extra)]


def from_someone_else(
    address: str = SOMEONE,
    *,
    extra: Sequence[tuple[str, str]] = (),
    subject: str = "Courses",
    message_id: str = "<CAExample1@mail.gmail.com>",
) -> Headers:
    """An authenticated message from ``address``: another sender by default.

    Every verdict passes for the address's own domain, so the same message is the
    person's for an account whose verified address it is.
    """
    return [
        *google_block(results(address=address), return_path=f"<{address}>"),
        *written(
            sender=f"Someone <{address}>", subject=subject, message_id=message_id, extra=extra
        ),
    ]


__all__ = [
    "GOOGLE",
    "LIA",
    "PERSON",
    "SOMEONE",
    "Headers",
    "from_someone_else",
    "from_the_person",
    "google_block",
    "results",
    "written",
]
