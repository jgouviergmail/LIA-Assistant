"""Documents domain — RAG Spaces as an active routable capability (P1, ADR-141).

The passive last-message injection stays; this tool lets the planner/ReAct
iterate over the user's document spaces with derived queries and combine
them with other domains.
"""

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID, uuid4

import pytest

from src.domains.agents.registry.domain_taxonomy import DOMAIN_REGISTRY
from src.domains.rag_spaces.coverage import CorpusSizes, SpaceSize, coverage_of
from src.domains.rag_spaces.document_listing import DocumentFilter, DocumentPage, ListedDocument
from src.domains.rag_spaces.retrieved_context import RAGContext, RAGRetrievedChunk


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
    content="Le devis total est de 4 200 €",
    space="Devis",
    filename="devis.pdf",
    score=0.91,
    provenance=None,
    index=0,
    document_id=_DOCUMENT_ID,
):
    return RAGRetrievedChunk(
        content=content,
        score=score,
        space_name=space,
        original_filename=filename,
        chunk_index=index,
        document_id=document_id,
        provenance=provenance,
    )


def _covered(chunks, *, parts, documents, passages, matched, more_may_match=False):
    """A served result with its coverage, as the search builds it."""
    space = uuid4()
    held = {UUID(chunk.document_id) for chunk in chunks}
    sizes = CorpusSizes(
        parts=dict.fromkeys(held, parts),
        space_of=dict.fromkeys(held, space),
        spaces={space: SpaceSize(documents=documents, passages=passages)},
    )
    coverage = coverage_of(chunks, sizes, matched=matched, more_may_match=more_may_match)
    return RAGContext(chunks=list(chunks), coverage=coverage)


def _runtime_ok():
    runtime = MagicMock()
    return runtime


#: What one tool result may hold, as the slot says it (patched: the tool reads it, never a setting).
_RESULT_BUDGET = 12_345


@pytest.mark.unit
class TestSearchUserDocumentsTool:
    async def _call(self, *, rag_result, flag=True, query="montant du devis", **arguments):
        from contextlib import asynccontextmanager

        from src.domains.agents.tools import documents_tools

        @asynccontextmanager
        async def _db_ctx():
            yield MagicMock()

        config = SimpleNamespace(user_id=str(uuid4()))
        self.search = AsyncMock(return_value=rag_result)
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
            patch.object(documents_tools, "read_window_budget", return_value=_RESULT_BUDGET),
            patch("src.infrastructure.database.session.get_db_context", new=_db_ctx),
            patch("src.domains.rag_spaces.retrieval.retrieve_rag_context", self.search),
        ):
            return await documents_tools.search_user_documents_tool.coroutine(
                query=query, runtime=_runtime_ok(), **arguments
            )

    async def test_the_search_is_bounded_by_what_a_tool_result_may_hold(self):
        # Ten excerpts asked, six served: the tool inherited the 2 000 tokens of the block a
        # message is given unasked, and never said so (measured 2026-12-23, 19 searches).
        await self._call(rag_result=RAGContext(chunks=[_chunk()]), max_results=10)

        asked = self.search.await_args.kwargs
        assert (asked["limit"], asked["max_context_tokens"]) == (10, _RESULT_BUDGET)
        # A search a turn asks for declares nothing: only what a message is given is unasked.
        assert "unasked" not in asked

    async def test_a_result_states_what_it_covers(self):
        first = _chunk(index=1)
        second = _chunk(content="Acompte de 30 %", index=4)
        rag_result = _covered(
            [first, second], parts=7, documents=13, passages=138, matched=24, more_may_match=True
        )

        output = await self._call(rag_result=rag_result)

        data = output.structured_data
        assert (data["count"], data["matched"], data["matched_at_least"]) == (2, 24, True)
        assert data["truncated"] is True
        assert data["spaces"] == [
            {"space": "Devis", "documents_shown": 1, "documents": 13, "passages": 138}
        ]
        assert [(d["part"], d["parts"]) for d in data["documents"]] == [(2, 7), (5, 7)]
        # The tool's own words carry counts and what they mean; a space's name stays data.
        assert output.message.startswith(
            "Coverage of this result: 2 passages shown out of at least 24 that matched"
        )
        assert "Devis" not in output.message
        assert output.message.endswith("of a document made of several parts.")

    async def test_a_result_that_shows_all_that_matched_is_not_truncated(self):
        rag_result = _covered([_chunk()], parts=1, documents=1, passages=1, matched=1)

        output = await self._call(rag_result=rag_result)

        data = output.structured_data
        assert (data["matched"], data["matched_at_least"], data["truncated"]) == (1, False, False)
        assert (data["documents"][0]["part"], data["documents"][0]["parts"]) == (1, 1)
        assert output.message == (
            "Coverage of this result: the 1 passages that matched the request are all shown."
        )

    async def test_a_passage_whose_place_is_not_known_says_none(self):
        rag_result = RAGContext(
            chunks=[_chunk()],
            coverage=coverage_of([_chunk()], CorpusSizes(), matched=3, more_may_match=False),
        )

        output = await self._call(rag_result=rag_result)

        (document,) = output.structured_data["documents"]
        assert "part" not in document and "parts" not in document
        assert output.structured_data["spaces"] == []
        assert output.structured_data["truncated"] is True

    @pytest.mark.parametrize(("matched", "status"), [(24, "partial"), (1, "unknown")])
    async def test_a_cut_makes_the_read_partial_for_a_request_that_asked_for_everything(
        self, matched, status
    ):
        # ADR-336: a request anchored on « all » is not satisfied by a search that left
        # matching passages out; shown whole, the search still proves no completeness.
        from src.core.context import request_tool_manifests_ctx
        from src.domains.agents.analysis.requested_outcomes import GoalRequirement
        from src.domains.agents.registry.semantic_inventory import collect_static_manifests
        from src.domains.agents.services.outcome_evidence import (
            observe_requested_outcome,
            requested_outcome_coverage,
        )

        rag_result = _covered([_chunk()], parts=7, documents=13, passages=138, matched=matched)
        output = await self._call(rag_result=rag_result)
        goal = GoalRequirement(
            domain="document",
            label="every amount of the quotes",
            source_quote="tous les montants",
            collection_key="documents",
            requires_complete=True,
        )

        token = request_tool_manifests_ctx.set(collect_static_manifests())
        try:
            evidence = observe_requested_outcome(
                "search_user_documents_tool",
                {},
                {"success": True, "structured_data": output.structured_data},
            )
        finally:
            request_tool_manifests_ctx.reset(token)

        assert evidence is not None
        assert requested_outcome_coverage([goal], [evidence], timezone="UTC")[0].status == status

    async def test_maps_chunks_to_documents(self):
        rag_result = RAGContext(chunks=[_chunk()])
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
        rag_result = RAGContext(chunks=[_chunk(content=passage)])

        output = await self._call(rag_result=rag_result)

        (document,) = output.structured_data["documents"]
        assert document["content"] == passage
        assert document["document_id"] == _DOCUMENT_ID

    async def test_the_tool_publishes_sent_at_and_sender(self):
        """A mail excerpt says which message it is; a file's excerpt carries neither key."""
        from src.domains.rag_spaces.mail_provenance import MailProvenance

        at = datetime(2026, 3, 1, 8, 0, tzinfo=UTC)
        rag_result = RAGContext(
            chunks=[
                _chunk(provenance=MailProvenance(sent_at=at, sender="Ana <ana@example.test>")),
                _chunk(provenance=MailProvenance(sent_at=at, sender=None)),
                _chunk(),
            ]
        )

        signed, unsigned, plain = (await self._call(rag_result=rag_result)).structured_data[
            "documents"
        ]

        assert signed["sent_at"] == "2026-03-01T08:00+00:00"
        assert signed["sender"] == "Ana <ana@example.test>"
        assert unsigned["sent_at"] == "2026-03-01T08:00+00:00" and "sender" not in unsigned
        assert "sent_at" not in plain and "sender" not in plain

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
    """Documents of the user's spaces, read whole by windows (owner request 2026-11-26).

    One or several: a request about a set of documents reads them as one text, each
    announced by its name (2026-12-23).
    """

    #: How many documents one call may take (patched: the tool reads the setting).
    PAGE_MAX = 4

    async def _read(self, *reads, document_ids=None, offset=0, flag=True, budget=20_000):
        """Call the tool; ``reads`` are what the text door answers, in the order asked."""
        from src.domains.agents.tools import asked_documents, documents_tools

        config = SimpleNamespace(user_id=str(uuid4()))
        self.door = AsyncMock(return_value=list(reads))
        asked = [_DOCUMENT_ID] if document_ids is None else document_ids
        with (
            patch.object(asked_documents, "validate_runtime_config", return_value=config),
            patch.object(asked_documents, "settings", SimpleNamespace(rag_spaces_enabled=flag)),
            patch.object(asked_documents, "DOCUMENTS_PER_CALL", self.PAGE_MAX),
            patch.object(asked_documents, "read_documents_text", self.door),
            patch.object(documents_tools, "read_window_budget", return_value=budget),
        ):
            return await documents_tools.read_user_document_tool.coroutine(
                document_ids=asked, runtime=_runtime_ok(), offset=offset
            )

    @staticmethod
    def _minutes(text, *, document_id=_DOCUMENT_ID, filename="PV AG 2017.docx"):
        from src.domains.rag_spaces.document_text import DocumentText

        return DocumentText(
            document_id=document_id, filename=filename, space_name="Copro", text=text
        )

    async def test_a_document_comes_whole_when_the_slot_holds_it(self):
        text = "\n".join(f"Résolution 11-{index} : adoptée." for index in range(1, 900))

        output = await self._read(self._minutes(text))

        assert output.success is True
        assert output.structured_data["content"] == text
        assert output.structured_data["next_offset"] is None
        assert output.structured_data["documents"] == [
            {
                "document_id": _DOCUMENT_ID,
                "filename": "PV AG 2017.docx",
                "space": "Copro",
                "start": 0,
                "chars": len(text),
            }
        ]
        assert "not_read" not in output.structured_data
        assert output.structured_data["truncated"] is False
        assert "the text ends here" in output.message

    async def test_several_documents_are_one_text_each_announced_by_its_name(self):
        first, second = str(uuid4()), str(uuid4())
        sheets = [
            self._minutes("Note de nage libre : 14,50", document_id=first, filename="Fiche_T1.txt"),
            self._minutes("Note de brasse : 11,25", document_id=second, filename="Fiche_T2.txt"),
        ]

        output = await self._read(*sheets, document_ids=[first, second])

        data = output.structured_data
        content = data["content"]
        # Each document is announced by a line naming it, then its own text, untouched.
        assert [(d["document_id"], d["filename"], d["chars"]) for d in data["documents"]] == [
            (first, "Fiche_T1.txt", 26),
            (second, "Fiche_T2.txt", 22),
        ]
        for document, sheet in zip(data["documents"], sheets, strict=True):
            section = content[document["start"] :]
            announce, _, rest = section.partition("\n")
            assert sheet.filename in announce and sheet.document_id in announce
            assert rest.startswith(sheet.text)
        assert data["total_chars"] == len(content) and data["next_offset"] is None
        assert output.message.startswith("2 documents")
        # The door is asked once, for the documents in the order given.
        (owner, asked), _ = self.door.await_args
        assert [str(identity) for identity in asked] == [first, second]

    async def test_a_window_over_several_documents_says_how_to_read_on(self):
        first, second = str(uuid4()), str(uuid4())
        sheets = [
            self._minutes(
                "\n".join(f"Ligne {n} de la première." for n in range(400)), document_id=first
            ),
            self._minutes(
                "\n".join(f"Ligne {n} de la seconde." for n in range(400)), document_id=second
            ),
        ]

        opening = await self._read(*sheets, document_ids=[first, second], budget=1_000)
        following = await self._read(
            *sheets,
            document_ids=[first, second],
            offset=opening.structured_data["next_offset"],
            budget=1_000,
        )

        assert "the same document_ids" in opening.message
        assert f"offset={opening.structured_data['next_offset']}" in opening.message
        assert following.structured_data["offset"] == opening.structured_data["end"]
        # Every window says where each document starts, so a window is never read as another's.
        assert opening.structured_data["documents"] == following.structured_data["documents"]
        assert opening.structured_data["documents"][1]["start"] > len(sheets[0].text)

    async def test_a_document_that_cannot_be_read_is_said_and_the_others_are_read(self):
        from src.domains.rag_spaces.document_text import DocumentTextRefusal

        kept, gone, indexing = str(uuid4()), str(uuid4()), str(uuid4())

        output = await self._read(
            self._minutes("Texte gardé.", document_id=kept),
            DocumentTextRefusal.NOT_FOUND,
            DocumentTextRefusal.NOT_READY,
            document_ids=[kept, gone, indexing, "PV AG 2017"],
        )

        assert output.success is True
        assert output.structured_data["content"] == "Texte gardé."
        assert output.structured_data["not_read"] == [
            {"document_id": gone, "reason": "not_found"},
            {"document_id": indexing, "reason": "not_ready"},
            # What is no id names no document: it is never looked up.
            {"document_id": "PV AG 2017", "reason": "not_found"},
        ]
        assert "3 of the 4 documents asked could not be read" in output.message
        (_owner, asked), _ = self.door.await_args
        assert [str(identity) for identity in asked] == [kept, gone, indexing]

    async def test_the_same_document_asked_twice_is_read_once(self):
        # The same document in three spellings, and a blank: one document asked.
        output = await self._read(
            self._minutes("Texte."),
            document_ids=[_DOCUMENT_ID, f" {_DOCUMENT_ID} ", _DOCUMENT_ID.replace("-", ""), " "],
        )

        assert len(output.structured_data["documents"]) == 1
        assert "not_read" not in output.structured_data
        (_owner, asked), _ = self.door.await_args
        assert [str(identity) for identity in asked] == [_DOCUMENT_ID]

    async def test_more_documents_than_one_call_takes_are_refused_with_the_bound(self):
        output = await self._read(document_ids=[str(uuid4()) for _ in range(self.PAGE_MAX + 1)])

        assert output.success is False
        assert output.error_code == "INVALID_INPUT"
        assert f"at most {self.PAGE_MAX}" in output.message and "5 given" in output.message
        self.door.assert_not_awaited()

    async def test_no_document_named_is_refused(self):
        output = await self._read(document_ids=[" ", ""])

        assert output.success is False
        assert output.error_code == "INVALID_INPUT"
        self.door.assert_not_awaited()

    async def test_a_long_document_says_where_to_read_on(self):
        text = "\n".join(f"Résolution 11-{index} : adoptée." for index in range(1, 900))

        first = await self._read(self._minutes(text), budget=1_000)
        following = await self._read(
            self._minutes(text), offset=first.structured_data["next_offset"], budget=1_000
        )

        assert f"offset={first.structured_data['next_offset']}" in first.message
        # A window the text goes on after says so in the marker a request for everything
        # reads (ADR-336), until the window that ends it.
        assert first.structured_data["truncated"] is True
        assert following.structured_data["truncated"] is (
            following.structured_data["next_offset"] is not None
        )
        assert following.structured_data["offset"] == first.structured_data["end"]
        assert text.startswith(
            first.structured_data["content"] + following.structured_data["content"]
        )

    @pytest.mark.parametrize(
        ("refusals", "said", "unsaid"),
        [
            (["not_found"], "1 of the ids given name(s) no document", "being indexed"),
            (["not_ready"], "1 document(s) asked are still being indexed", "no document of"),
            (["not_ready", "not_ready"], "2 document(s) asked are still being indexed", "ids"),
            # Each refusal is counted for what it is: an id that names nothing is never
            # told as a document still being indexed, nor the reverse.
            (
                ["not_found", "not_ready", "not_found"],
                "2 of the ids given name(s) no document of the user's spaces (take the "
                "document_id values a list_user_documents_tool listing or a "
                "search_user_documents_tool excerpt returned); 1 document(s) asked are "
                "still being indexed and cannot be read yet.",
                "3 ",
            ),
        ],
    )
    async def test_when_no_document_is_read_the_call_fails_and_says_why(
        self, refusals, said, unsaid
    ):
        from src.domains.rag_spaces.document_text import DocumentTextRefusal

        output = await self._read(
            *(DocumentTextRefusal(refusal) for refusal in refusals),
            document_ids=[str(uuid4()) for _ in refusals],
        )

        assert output.success is False
        assert output.error_code == "NOT_FOUND"
        assert output.message.startswith("No document was read: ")
        assert said in output.message and unsaid not in output.message

    async def test_an_id_that_is_no_id_is_a_document_not_found(self):
        output = await self._read(document_ids=["PV AG 2017"])

        assert output.success is False
        assert output.error_code == "NOT_FOUND"
        self.door.assert_not_awaited()

    async def test_flag_off_returns_friendly_failure(self):
        output = await self._read(self._minutes("x"), flag=False)

        assert output.error_code == "documents_not_configured"


def _listed(name, *, space="Club de natation", parts=3, relevance=None, opening=None):
    return ListedDocument(
        document_id=uuid4(),
        filename=name,
        space_name=space,
        parts=parts,
        opening=opening or f"Fiche d'évaluation — {name}",
        relevance=relevance,
    )


@pytest.mark.unit
class TestListUserDocumentsTool:
    """Which documents a request about a set is about: an exact list, or a ranking."""

    PAGE_MAX = 4

    async def _call(self, page, *, flag=True, **arguments):
        from src.domains.agents.tools import documents_tools

        config = SimpleNamespace(user_id=str(uuid4()))
        self.owner = config.user_id
        self.listed = AsyncMock(return_value=page)
        self.ranked = AsyncMock(return_value=page)
        runtime = _runtime_ok()
        runtime.config = {"metadata": {"run_id": "run-of-the-turn"}}
        with (
            patch.object(documents_tools, "validate_runtime_config", return_value=config),
            patch.object(documents_tools, "settings", SimpleNamespace(rag_spaces_enabled=flag)),
            patch.object(documents_tools, "DOCUMENTS_PER_CALL", self.PAGE_MAX),
            patch.object(documents_tools, "list_documents", self.listed),
            patch.object(documents_tools, "rank_documents", self.ranked),
        ):
            return await documents_tools.list_user_documents_tool.coroutine(
                runtime=runtime, **arguments
            )

    async def test_a_space_s_documents_are_listed_with_what_tells_them_apart(self):
        first, second = _listed("Fiche_T1.txt"), _listed("Fiche_T1 (1).txt", parts=1)
        page = DocumentPage(documents=(first, second), total=2, offset=0, next_offset=None)

        output = await self._call(page, space="natation")

        self.ranked.assert_not_awaited()
        (owner, narrowed), bounds = self.listed.await_args
        assert str(owner) == self.owner
        assert narrowed == DocumentFilter(space="natation", name_contains=None)
        assert bounds == {"limit": self.PAGE_MAX, "offset": 0}
        data = output.structured_data
        assert data["documents"] == [
            {
                "document_id": str(first.document_id),
                "filename": "Fiche_T1.txt",
                "space": "Club de natation",
                "parts": 3,
                "opening": "Fiche d'évaluation — Fiche_T1.txt",
            },
            {
                "document_id": str(second.document_id),
                "filename": "Fiche_T1 (1).txt",
                "space": "Club de natation",
                "parts": 1,
                "opening": "Fiche d'évaluation — Fiche_T1 (1).txt",
            },
        ]
        # The page's identifiers as one list: what a whole read of the page takes.
        assert data["document_ids"] == [str(first.document_id), str(second.document_id)]
        assert (data["returned"], data["total"], data["next_offset"]) == (2, 2, None)
        assert data["truncated"] is False
        assert "active_spaces" not in data
        assert output.message == "2 document(s) listed out of 2: the exact list."

    async def test_a_subject_ranks_every_document_and_says_it_selects_none(self):
        page = DocumentPage(
            documents=(_listed("near.txt", relevance=0.91), _listed("far.txt", relevance=0.12)),
            total=37,
            offset=0,
            next_offset=2,
        )

        output = await self._call(page, subject="fiches d'évaluation de Camille", limit=2)

        self.listed.assert_not_awaited()
        (owner, subject, narrowed), named = self.ranked.await_args
        assert (str(owner), subject) == (self.owner, "fiches d'évaluation de Camille")
        assert narrowed == DocumentFilter()
        assert named == {"limit": 2, "offset": 0, "run_id": "run-of-the-turn"}
        data = output.structured_data
        assert [d["relevance"] for d in data["documents"]] == [0.91, 0.12]
        assert (data["returned"], data["total"], data["next_offset"]) == (2, 37, 2)
        assert data["truncated"] is True
        assert output.message == (
            "2 document(s) listed out of 37, most relevant to the subject first: a ranking, "
            "never a selection. The next page starts at offset=2."
        )

    @pytest.mark.parametrize(
        ("asked", "served"),
        [({}, (4, 0)), ({"limit": 0}, (1, 0)), ({"limit": 99, "offset": -3}, (4, 0))],
    )
    async def test_a_page_is_held_to_the_bound_the_tool_publishes(self, asked, served):
        await self._call(DocumentPage(), **asked)

        bounds = self.listed.await_args.kwargs
        assert (bounds["limit"], bounds["offset"]) == served

    async def test_blank_words_narrow_nothing(self):
        await self._call(DocumentPage(), subject="  ", space="", name_contains=" ")

        self.ranked.assert_not_awaited()
        (_owner, narrowed), _ = self.listed.await_args
        assert narrowed == DocumentFilter()

    async def test_a_space_nobody_has_says_so_beside_the_spaces_there_are(self):
        page = DocumentPage(unknown_space=True, active_spaces=("Club de natation", "Comptes"))

        output = await self._call(page, space="Voyages")

        assert output.success is True
        data = output.structured_data
        assert (data["documents"], data["total"]) == ([], 0)
        assert data["active_spaces"] == ["Club de natation", "Comptes"]
        assert output.message == (
            "No active space of the account has these words in its name: its 2 active "
            "space(s) are named in active_spaces."
        )

    async def test_no_document_listed_is_an_answer(self):
        output = await self._call(DocumentPage(active_spaces=("Club de natation",)))

        assert output.success is True
        assert output.structured_data["documents"] == []
        assert output.message == "0 document(s) listed out of 0: the exact list."

    async def test_flag_off_returns_friendly_failure(self):
        output = await self._call(DocumentPage(), flag=False)

        assert output.success is False
        assert output.error_code == "documents_not_configured"
        self.listed.assert_not_awaited()


async def _a_listing(more: bool):
    page = DocumentPage(
        documents=(_listed("Fiche_T1.txt"),),
        total=3 if more else 1,
        next_offset=1 if more else None,
    )
    return "list_user_documents_tool", await TestListUserDocumentsTool()._call(page)


async def _a_read(more: bool):
    reader = TestReadUserDocumentTool()
    text = "\n".join(f"Résolution 11-{index} : adoptée." for index in range(1, 900))
    return "read_user_document_tool", await reader._read(
        reader._minutes(text), budget=1_000 if more else 20_000
    )


@pytest.mark.unit
@pytest.mark.parametrize(
    "result", [_a_listing, _a_read], ids=["a listing's page", "a read's window"]
)
@pytest.mark.parametrize(("more", "status"), [(True, "partial"), (False, "unknown")])
async def test_what_goes_on_is_partial_for_a_request_that_asked_for_everything(
    result, more, status
):
    # ADR-336: a request anchored on « all » is not satisfied by a page of a listing with
    # documents left, nor by a window the text goes on after; the last page, or the text
    # read to its end, still proves no completeness of the answer.
    from src.core.context import request_tool_manifests_ctx
    from src.domains.agents.analysis.requested_outcomes import GoalRequirement
    from src.domains.agents.registry.semantic_inventory import collect_static_manifests
    from src.domains.agents.services.outcome_evidence import (
        observe_requested_outcome,
        requested_outcome_coverage,
    )

    tool, output = await result(more)
    goal = GoalRequirement(
        domain="document",
        label="every figure of every sheet",
        source_quote="toutes les fiches",
        collection_key="documents",
        requires_complete=True,
    )

    token = request_tool_manifests_ctx.set(collect_static_manifests())
    try:
        evidence = observe_requested_outcome(
            tool, {}, {"success": True, "structured_data": output.structured_data}
        )
    finally:
        request_tool_manifests_ctx.reset(token)

    assert evidence is not None
    assert requested_outcome_coverage([goal], [evidence], timezone="UTC")[0].status == status
