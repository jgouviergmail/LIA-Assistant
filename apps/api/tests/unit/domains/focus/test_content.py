"""The encrypted envelope preserves explicit lineage without widening write authority."""

from uuid import uuid4

import pytest
from pydantic import ValidationError

from src.core.exceptions import BaseAPIException
from src.core.security.utils import encrypt_data
from src.domains.focus.content import encrypt_content, read_content, replace_content, session_of
from src.domains.focus.schemas import PrivateContent, SessionView

pytestmark = pytest.mark.unit


def test_legacy_content_is_read_as_an_independent_session() -> None:
    identity = uuid4()
    words = PrivateContent(intention="Existing title", recap="Existing recap")
    encrypted = encrypt_data(words.model_dump_json())
    assert read_content(encrypted) == words
    assert session_of(encrypted, identity) == SessionView(id=identity, title=words.intention)
    assert session_of(None, identity) == SessionView(id=identity, title="")


def test_title_changes_are_confined_to_the_preparation() -> None:
    identity = uuid4()
    words = PrivateContent(intention="Initial title")
    encrypted = encrypt_content(words, SessionView(id=identity, title=words.intention))
    revised = PrivateContent(intention="Final title")
    with pytest.raises(BaseAPIException):
        replace_content(encrypted, identity, revised)
    prepared = replace_content(encrypted, identity, revised, preparation=True)
    assert read_content(prepared) == revised
    assert session_of(prepared, identity).title == "Final title"


def test_editing_a_child_or_a_recap_never_replaces_the_parent_title() -> None:
    parent = SessionView(id=uuid4(), title="Root title")
    child = uuid4()
    encrypted = encrypt_content(PrivateContent(intention="Step one"), parent)
    changed = replace_content(
        encrypted, child, PrivateContent(intention="A better step"), preparation=True
    )
    assert session_of(changed, child) == parent
    saved = replace_content(
        changed,
        child,
        PrivateContent(intention="A better step", recap="Done", next_step="Continue"),
    )
    assert session_of(saved, child) == parent
    assert read_content(saved).next_step == "Continue"


def test_request_content_cannot_forge_the_session_identity_or_title() -> None:
    with pytest.raises(ValidationError):
        PrivateContent.model_validate(
            {"intention": "Own words", "session": {"id": str(uuid4()), "title": "Forged"}}
        )
