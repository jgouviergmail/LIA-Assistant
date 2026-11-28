"""Writing character limits are boot settings with a zero-as-unlimited contract."""

import os
import subprocess
import sys

import pytest

pytestmark = pytest.mark.unit

_CHECK = """
import os
from collections.abc import Callable
from uuid import uuid4
from pydantic import ValidationError
from src.core.config import settings
from src.domains.writing.assist_schemas import ModelProposal, ModelSummary, WordPassageProposal
from src.domains.writing.review_schemas import ProposedEdit, ReviewCommand, WritingScope
from src.domains.writing.schemas import Content, CreateDocument, SaveDocument
from src.domains.writing.text_files import import_text
from src.domains.writing.word_files import import_word, new_word, render_word
from src.infrastructure.llm.anthropic_schema import uses_native_json_schema

text_limit = int(os.environ['WRITING_MAX_TEXT_CHARS'])
note_limit = int(os.environ['WRITING_MAX_REVIEW_NOTE_CHARS'])
assert settings.writing_max_text_chars == text_limit
assert settings.writing_max_review_note_chars == note_limit
text = 'x' * 240000 + '🌱'
note = 'x' * 2400 + '🌱'

def check(factory: Callable[[str], object], value: str, limit: int) -> None:
    if limit and len(value) > limit:
        try:
            factory(value)
        except ValidationError:
            return
        raise AssertionError('Configured positive ceiling was ignored')
    assert factory(value) is not None

check(lambda value: CreateDocument(command_id=uuid4(), title='Draft', format='txt', text=value), text, text_limit)
check(lambda value: SaveDocument(command_id=uuid4(), expected_revision=1, text=value), text, text_limit)
check(lambda value: ModelSummary(note=value, citation_keys=[]), text, text_limit)
check(lambda value: ModelProposal(note=value, replacement=None, citation_keys=[]), note, note_limit)
check(lambda value: ModelProposal(note='', replacement=value, citation_keys=[]), text, text_limit)
check(lambda value: ReviewCommand(command_id=uuid4(), expected_revision=1, decision='accept', text=value), text, text_limit)

for model, field, limit in [(CreateDocument, 'text', text_limit), (ModelSummary, 'note', text_limit), (ModelProposal, 'note', note_limit), (WordPassageProposal, 'note', note_limit)]:
    published = model.model_json_schema()['properties'][field]
    if limit:
        assert published['maxLength'] == limit
    else:
        assert 'maxLength' not in published
assert uses_native_json_schema('claude-sonnet-5-5', ModelSummary)
assert uses_native_json_schema('claude-sonnet-5-5', ModelProposal)
assert uses_native_json_schema('claude-sonnet-5-5', WordPassageProposal)

# A deployment ceiling cannot make already saved content unreadable.
assert Content(title='Saved', text=text).text == text
assert ProposedEdit(note=text).note == text
assert ProposedEdit(replacement=text).replacement == text
assert SaveDocument(command_id=uuid4(), expected_revision=1, text=None).text is None

if not text_limit or len(text) <= text_limit:
    assert import_text(uuid4(), 'draft.txt', text.encode()).text == text
    word_source = '\\n'.join(['x' * 3500] * 69)
    prepared, package = new_word(CreateDocument(command_id=uuid4(), title='Draft', format='docx', text=word_source))
    assert prepared.text == word_source
    assert import_word(uuid4(), 'draft.docx', package).text == word_source
    assert WritingScope(start=len(text) * 2, end=len(text) * 2).start == len(text) * 2
    settings.writing_max_text_chars = 1
    assert render_word(package, prepared.word_blocks) == package
"""


@pytest.mark.parametrize(("text_limit", "note_limit"), [(240_000, 2400), (300_000, 5000), (0, 0)])
def test_character_limits_and_published_schemas_follow_the_environment(
    text_limit: int, note_limit: int
) -> None:
    environment = {
        **os.environ,
        "WRITING_MAX_TEXT_CHARS": str(text_limit),
        "WRITING_MAX_REVIEW_NOTE_CHARS": str(note_limit),
    }
    result = subprocess.run(
        [sys.executable, "-c", _CHECK],
        env=environment,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
