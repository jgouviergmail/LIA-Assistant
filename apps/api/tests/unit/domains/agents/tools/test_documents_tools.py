"""Documents domain — RAG Spaces as an active routable capability (P1, ADR-141).

The passive last-message injection stays; this tool lets the planner/ReAct
iterate over the user's document spaces with derived queries and combine
them with other domains.
"""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from src.domains.agents.registry.domain_taxonomy import DOMAIN_REGISTRY


@pytest.mark.unit
class TestDocumentDomainTaxonomy:
    def test_document_domain_registered_and_routable(self):
        config = DOMAIN_REGISTRY["document"]
        assert config.is_routable is True
        assert config.result_key == "documents"
        assert config.agent_names == ["document_agent"]

    # The chokepoint reads `settings` from whichever module hosts it (it moved
    # to analysis/domain_availability.py when the analyzer was shrunk under its
    # size ratchet). Patching the SETTINGS ATTRIBUTES rather than a module's
    # imported `settings` symbol keeps these tests bound to the behaviour
    # instead of to the current file layout — the earlier form silently stopped
    # constraining anything the day the function moved.
    def test_chokepoint_filters_domain_when_rag_disabled(self):
        from src.domains.agents.services.query_analyzer_service import (
            _build_available_domains,
        )

        with (
            patch("src.core.config.settings.telephony_enabled", False),
            patch("src.core.config.settings.rag_spaces_enabled", False),
            patch(
                "src.infrastructure.mcp.registration.get_admin_mcp_domains",
                return_value={},
            ),
        ):
            names = {d["name"] for d in _build_available_domains()}

        assert "document" not in names

    def test_chokepoint_keeps_domain_when_rag_enabled(self):
        from src.domains.agents.services.query_analyzer_service import (
            _build_available_domains,
        )

        with (
            patch("src.core.config.settings.telephony_enabled", False),
            patch("src.core.config.settings.rag_spaces_enabled", True),
            patch(
                "src.infrastructure.mcp.registration.get_admin_mcp_domains",
                return_value={},
            ),
        ):
            names = {d["name"] for d in _build_available_domains()}

        assert "document" in names


_DOCUMENT_ID = "11111111-2222-4333-8444-555555555555"


def _chunk(
    content="Le devis total est de 4 200 €", space="Devis", filename="devis.pdf", score=0.91
):
    return SimpleNamespace(
        content=content,
        space_name=space,
        original_filename=filename,
        score=score,
        document_id=_DOCUMENT_ID,
    )


def _runtime_ok():
    runtime = MagicMock()
    return runtime


@pytest.mark.unit
class TestSearchUserDocumentsTool:
    async def _call(self, *, rag_result, flag=True, query="montant du devis"):
        from contextlib import asynccontextmanager

        from src.domains.agents.tools import documents_tools

        @asynccontextmanager
        async def _db_ctx():
            yield MagicMock()

        config = SimpleNamespace(user_id=str(uuid4()))
        with (
            patch.object(
                documents_tools,
                "validate_runtime_config",
                return_value=config,
            ),
            patch.object(
                documents_tools,
                "settings",
                SimpleNamespace(rag_spaces_enabled=flag),
            ),
            patch("src.infrastructure.database.session.get_db_context", new=_db_ctx),
            patch(
                "src.domains.rag_spaces.retrieval.retrieve_rag_context",
                AsyncMock(return_value=rag_result),
            ),
        ):
            return await documents_tools.search_user_documents_tool.coroutine(
                query=query, runtime=_runtime_ok()
            )

    async def test_maps_chunks_to_documents(self):
        rag_result = SimpleNamespace(chunks=[_chunk()], spaces_searched=["Devis"])
        output = await self._call(rag_result=rag_result)

        assert output.success is True
        docs = output.structured_data["documents"]
        assert docs[0]["space"] == "Devis"
        assert docs[0]["filename"] == "devis.pdf"
        assert "4 200" in docs[0]["content"]
        assert output.structured_data["count"] == 1

    async def test_a_passage_reaches_the_model_whole_and_names_its_document(self):
        # Each passage was cut to 600 characters in silence (owner report 2026-11-26).
        passage = "Résolution 11-4 : adoptée. " * 37
        assert len(passage) > 600
        rag_result = SimpleNamespace(chunks=[_chunk(content=passage)], spaces_searched=["PV"])

        output = await self._call(rag_result=rag_result)

        (document,) = output.structured_data["documents"]
        assert document["content"] == passage
        assert document["document_id"] == _DOCUMENT_ID

    async def test_flag_off_returns_friendly_failure(self):
        output = await self._call(rag_result=None, flag=False)
        assert output.success is False
        assert output.error_code == "documents_not_configured"

    async def test_empty_result_is_success_with_zero(self):
        output = await self._call(rag_result=None)
        assert output.success is True
        assert output.structured_data["count"] == 0


@pytest.mark.unit
class TestReadUserDocumentTool:
    """One document of the user's spaces, read whole by windows (owner request 2026-11-26)."""

    async def _read(self, read, *, document_id=_DOCUMENT_ID, offset=0, flag=True, budget=20_000):
        from src.domains.agents.tools import documents_tools

        config = SimpleNamespace(user_id=str(uuid4()))
        with (
            patch.object(documents_tools, "validate_runtime_config", return_value=config),
            patch.object(documents_tools, "settings", SimpleNamespace(rag_spaces_enabled=flag)),
            patch.object(documents_tools, "read_document_text", AsyncMock(return_value=read)),
            patch.object(documents_tools, "read_window_budget", return_value=budget),
        ):
            return await documents_tools.read_user_document_tool.coroutine(
                document_id=document_id, runtime=_runtime_ok(), offset=offset
            )

    @staticmethod
    def _minutes(text):
        from src.domains.rag_spaces.document_text import DocumentText

        return DocumentText(
            document_id=_DOCUMENT_ID, filename="PV AG 2017.docx", space_name="Copro", text=text
        )

    async def test_a_document_comes_whole_when_the_slot_holds_it(self):
        text = "\n".join(f"Résolution 11-{index} : adoptée." for index in range(1, 900))

        output = await self._read(self._minutes(text))

        assert output.success is True
        assert output.structured_data["content"] == text
        assert output.structured_data["next_offset"] is None
        assert output.structured_data["filename"] == "PV AG 2017.docx"
        assert "the text ends here" in output.message

    async def test_a_long_document_says_where_to_read_on(self):
        text = "\n".join(f"Résolution 11-{index} : adoptée." for index in range(1, 900))

        first = await self._read(self._minutes(text), budget=1_000)
        following = await self._read(
            self._minutes(text), offset=first.structured_data["next_offset"], budget=1_000
        )

        assert f"offset={first.structured_data['next_offset']}" in first.message
        assert following.structured_data["offset"] == first.structured_data["end"]
        assert text.startswith(
            first.structured_data["content"] + following.structured_data["content"]
        )

    @pytest.mark.parametrize(
        ("refusal", "code"),
        [("not_found", "NOT_FOUND"), ("not_ready", "NOT_FOUND")],
    )
    async def test_a_document_not_read_says_why(self, refusal, code):
        from src.domains.rag_spaces.document_text import DocumentTextRefusal

        output = await self._read(DocumentTextRefusal(refusal))

        assert output.success is False
        assert output.error_code == code

    async def test_an_id_that_is_no_id_is_a_document_not_found(self):
        output = await self._read(self._minutes("x"), document_id="PV AG 2017")

        assert output.success is False
        assert output.error_code == "NOT_FOUND"

    async def test_flag_off_returns_friendly_failure(self):
        output = await self._read(self._minutes("x"), flag=False)

        assert output.error_code == "documents_not_configured"
