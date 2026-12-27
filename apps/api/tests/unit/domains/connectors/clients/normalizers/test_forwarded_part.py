"""A forward told from its writer's own words, and a signature told from them too.

Two readings a mailbox written TO needs (LIA's own, spec 2026-12-23), where every word of
the writer counts: what a forward carries is somebody else's text and must be told apart
from the line the writer put above it; and the block a mail client appends is not what
the writer said, however short what they said is.
"""

from __future__ import annotations

import pytest

from src.domains.connectors.clients.normalizers.reply_trimming import (
    forwarded_part,
    without_signature,
    written_words,
)

GMAIL_FORWARD = (
    "Résume-moi ça\n"
    "\n"
    "---------- Forwarded message ---------\n"
    "De : Fournisseur <sales@example.com>\n"
    "Date : mar. 22 déc. 2026 à 10:00\n"
    "Subject: Devis\n"
    "To: <paul@example.com>\n"
    "\n"
    "Bonjour, voici le devis.\n"
)

OUTLOOK_FORWARD = (
    "Tu en penses quoi ?\n"
    "\n"
    "________________________________\n"
    "De : Fournisseur <sales@example.com>\n"
    "Envoyé : lundi 21 décembre 2026 10:00\n"
    "À : Paul\n"
    "Objet : Devis\n"
    "\n"
    "Bonjour, voici le devis.\n"
)


def test_a_banner_splits_the_writers_line_from_what_is_forwarded() -> None:
    split = forwarded_part(GMAIL_FORWARD)

    assert split is not None
    own, carried = split
    assert own == "Résume-moi ça"
    assert carried.startswith("---------- Forwarded message ---------\nDe : Fournisseur")
    assert carried.endswith("Bonjour, voici le devis.")


@pytest.mark.parametrize(
    "banner",
    [
        "---------- Forwarded message ---------",
        "Begin forwarded message:",
        "-------- Message transféré --------",
        "Début du message réexpédié :",
        "-------- Weitergeleitete Nachricht --------",
        "---------- Mensaje reenviado ----------",
        "---------- Messaggio inoltrato ----------",
        "---------- 转发的邮件 ----------",
    ],
)
def test_every_clients_banner_is_read(banner: str) -> None:
    split = forwarded_part(f"Regarde\n\n{banner}\nFrom: someone@example.com\n\nHello")

    assert split is not None and split[0] == "Regarde"
    assert split[1].startswith(banner)


def test_a_forward_with_nothing_written_above_it_says_nothing_of_its_own() -> None:
    split = forwarded_part("---------- Forwarded message ---------\nFrom: a@example.com\n\nHi")

    assert split is not None
    assert split[0] == ""
    assert split[1].startswith("---------- Forwarded message")


def test_a_forward_some_clients_write_with_no_banner_is_read_by_its_subject() -> None:
    # Outlook draws a rule and the forwarded header block, and says « TR: » in the subject.
    split = forwarded_part(OUTLOOK_FORWARD, subject="TR: Devis")

    assert split is not None
    own, carried = split
    assert own == "Tu en penses quoi ?"
    assert carried.startswith("________________________________\nDe : Fournisseur")


def test_the_rule_above_the_forwarded_block_goes_with_it_across_blank_lines() -> None:
    spaced = OUTLOOK_FORWARD.replace("________________\nDe :", "________________\n\n\nDe :")

    split = forwarded_part(spaced, subject="TR: Devis")

    assert split is not None
    assert split[0] == "Tu en penses quoi ?"
    assert split[1].startswith("________________________________\n\n\nDe : Fournisseur")


@pytest.mark.parametrize(
    "above",
    [
        "Tu en penses quoi ?",
        "Tu en penses quoi ?\n\n",
        "Un tiret - et un autre\n",
        "____\n",
        "----- Urgent -----\n",
    ],
    ids=["text", "text-then-blank", "dashes-in-prose", "short-rule", "dashes-around-words"],
)
def test_a_line_that_is_no_rule_stays_the_writers(above: str) -> None:
    block = "De : Fournisseur <sales@example.com>\nObjet : Devis\n\nBonjour."

    split = forwarded_part(f"{above}\n{block}", subject="TR: Devis")

    assert split is not None
    assert split[0] == above.strip()
    assert split[1].startswith("De : Fournisseur")


def test_a_forwarded_block_that_opens_the_body_has_nothing_above_it() -> None:
    block = "De : Fournisseur <sales@example.com>\nObjet : Devis\n\nBonjour."

    assert forwarded_part(block, subject="TR: Devis") == ("", block)
    assert forwarded_part(f"\n\n{block}", subject="TR: Devis") == ("", block)


def test_a_header_block_alone_is_a_reply_never_a_forward() -> None:
    # The same block under « RE: » is the history of a reply: no forward is read.
    assert forwarded_part(OUTLOOK_FORWARD, subject="RE: Devis") is None
    assert forwarded_part(OUTLOOK_FORWARD) is None


def test_a_forward_subject_with_nothing_forwarded_in_the_body_is_the_writers_text() -> None:
    assert forwarded_part("Voici ce que j'en pense, en trois points.", subject="Fwd: Devis") is None


def test_a_sentence_that_names_a_forwarded_message_is_no_banner() -> None:
    assert forwarded_part("See the forwarded message below, it is long.\n\nThanks") is None


def test_text_with_no_forward_is_none() -> None:
    assert forwarded_part("") is None
    assert forwarded_part("Bonjour\n\nÀ demain") is None


# --- the signature alone --------------------------------------------------------------


@pytest.mark.parametrize(
    "body, kept",
    [
        ("oui\n\nEnvoyé de mon iPhone", "oui"),
        ("D'accord pour jeudi\n-- \nPaul Martin\n06 00 00 00 00", "D'accord pour jeudi"),
        ("Yes\n\nSent from my phone", "Yes"),
        # A body that is its signature says nothing.
        ("-- \nPaul", ""),
        ("Envoyé de mon iPhone", ""),
    ],
)
def test_the_signature_leaves_however_short_the_words_above_it(body: str, kept: str) -> None:
    assert without_signature(body) == kept


@pytest.mark.parametrize("body", ["", "oui", "Du pain\net du lait\n", "a -- b\nc"])
def test_a_body_with_no_signature_is_unchanged(body: str) -> None:
    assert without_signature(body) == body


def test_a_quoted_signature_is_history_not_the_writers() -> None:
    body = "> Bonne journée\n> -- \n> LIA\n\noui"

    assert without_signature(body) == body


# --- what the writer wrote, however short ----------------------------------------------

WROTE = "Le mar. 23 déc. 2026 à 14:02, LIA <assistant@example.com> a écrit :"


@pytest.mark.parametrize(
    "body, written",
    [
        # Above the history it quotes: the common layout.
        (f"oui\n\n{WROTE}\n\n> Je déplace le rendez-vous ?\n", "oui"),
        (f"D'accord\n\nEnvoyé de mon iPhone\n\n{WROTE}\n> Je déplace ?", "D'accord"),
        ("Yes\n\n> On Wed, 23 Dec 2026, LIA wrote:\n> Shall I move it?", "Yes"),
        (
            "OK\n\nDe : LIA <assistant@example.com>\nEnvoyé : mercredi\nObjet : Météo\n\nPluie.",
            "OK",
        ),
        # Nothing quoted at all.
        ("  Du pain\net du lait\n\n", "Du pain\net du lait"),
        ("Du pain\n-- \nPaul", "Du pain"),
        ("", ""),
    ],
)
def test_what_the_writer_wrote_is_kept_however_short(body: str, written: str) -> None:
    assert written_words(body) == written


def test_an_answer_written_under_its_quote_keeps_the_whole_body() -> None:
    body = f"{WROTE}\n> Je déplace ?\n\noui"

    assert written_words(body) == body
    # The block the mail client appended under the answer still leaves.
    assert written_words(f"{body}\n\n-- \nPaul Martin") == body


def test_answers_written_between_the_quoted_lines_keep_the_whole_body() -> None:
    body = "> Je déplace à jeudi ?\noui\n> Je préviens Marie ?\nnon"

    assert written_words(body) == body


@pytest.mark.parametrize(
    "body",
    [
        f"{WROTE}\n\n> Je déplace ?\n> Coût : 1 200 jetons.\n",
        "> Je déplace ?\n>\n> LIA\n",
        "De : LIA <assistant@example.com>\nEnvoyé : mercredi\nObjet : Météo\n\nPluie.",
        "Envoyé de mon iPhone",
        f"Envoyé de mon iPhone\n\n{WROTE}\n> Je déplace ?",
    ],
    ids=["quote", "bare-quote", "header-block", "signature", "signature-over-quote"],
)
def test_a_body_that_only_quotes_or_signs_says_nothing(body: str) -> None:
    assert written_words(body) == ""
