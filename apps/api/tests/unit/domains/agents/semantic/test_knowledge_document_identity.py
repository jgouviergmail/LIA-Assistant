"""A space document is one identity: found by a search excerpt, read whole by its reader.

The RAG document id is a UUID of the person's own knowledge spaces. It is not a Drive file
id, a mail attachment handle or a Writing document, and no other reader accepts it (review
2026-11-25 §15). The account boundary is the reader's own: another account's document
answers as one that does not exist (``tests/integration/domains/rag_spaces/
test_document_text.py``).
"""

import pytest

from src.domains.agents.documents.catalogue_manifests import (
    search_user_documents_catalogue_manifest,
)
from src.domains.agents.documents.list_manifest import list_user_documents_catalogue_manifest
from src.domains.agents.documents.read_manifest import read_user_document_catalogue_manifest
from src.domains.agents.drive.catalogue_manifests import (
    get_files_catalogue_manifest,
    read_document_catalogue_manifest,
)
from src.domains.agents.emails.attachment_manifest import get_email_attachment_catalogue_manifest
from src.domains.agents.registry.catalogue import ToolManifest
from src.domains.agents.semantic.core_types import load_core_types
from src.domains.agents.semantic.semantic_type import TypeCategory
from src.domains.agents.semantic.source_grounding import output_meaning
from src.domains.agents.semantic.type_registry import TypeRegistry
from tests.helpers.semantic_links import suggested

pytestmark = pytest.mark.unit

KNOWLEDGE_DOCUMENT_ID = "knowledge_document_id"


def test_the_space_document_is_an_identity_of_its_own() -> None:
    registry = TypeRegistry()
    load_core_types(registry)
    declared = registry.get(KNOWLEDGE_DOCUMENT_ID)
    assert declared is not None
    assert declared.parent == "Identifier"
    assert declared.category == TypeCategory.RESOURCE_ID
    for other in ("file_id", "email_attachment_id"):
        assert registry.get(other) is not None
        assert other != declared.name


def test_a_search_excerpt_names_the_document_its_reader_reads_whole() -> None:
    # The reader takes a list: one excerpt's document is a list of one.
    assert suggested(
        search_user_documents_catalogue_manifest,
        read_user_document_catalogue_manifest,
        "document_ids",
    ) == ['["$steps.source.documents[0].document_id"]']
    assert suggested(
        search_user_documents_catalogue_manifest,
        read_user_document_catalogue_manifest,
        "document_ids[]",
    ) == ["$steps.source.documents[0].document_id"]


def test_a_listing_hands_its_whole_page_to_the_reader() -> None:
    # A request about a set of documents reads every document listed: the page's
    # identifiers travel as ONE list, first, then one document as a list of one.
    assert suggested(
        list_user_documents_catalogue_manifest,
        read_user_document_catalogue_manifest,
        "document_ids",
    ) == ["$steps.source.document_ids", '["$steps.source.documents[0].document_id"]']


def test_the_listing_s_identifiers_mean_the_documents_it_lists() -> None:
    registry = TypeRegistry()
    load_core_types(registry)
    by_path = {output.path: output for output in list_user_documents_catalogue_manifest.outputs}

    for path in ("document_ids", "documents[].document_id"):
        meaning = output_meaning(list_user_documents_catalogue_manifest, by_path[path], registry)
        assert meaning is not None and meaning.value_type == KNOWLEDGE_DOCUMENT_ID, path


@pytest.mark.parametrize(
    "source",
    [get_files_catalogue_manifest, get_email_attachment_catalogue_manifest],
    ids=["drive-file", "mail-attachment"],
)
@pytest.mark.parametrize("leaf", ["document_ids", "document_ids[]"])
def test_another_store_s_handle_is_never_offered_as_a_space_document(
    source: ToolManifest, leaf: str
) -> None:
    assert suggested(source, read_user_document_catalogue_manifest, leaf) == []


def test_a_space_document_is_never_offered_to_the_drive_reader() -> None:
    assert (
        suggested(
            search_user_documents_catalogue_manifest, read_document_catalogue_manifest, "file_id"
        )
        == []
    )
