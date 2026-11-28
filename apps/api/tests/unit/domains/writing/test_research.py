"""Writing uses the account's active spaces and asks before public search."""

from types import SimpleNamespace
from typing import Any, get_args
from uuid import UUID, uuid4

import pytest

from src.core.constants import BRAVE_SEARCH_MAX_QUERY_WORDS
from src.domains.shared.consultation_surfaces import CONSULTATION_SURFACES
from src.domains.tool_assists import selection_research
from src.domains.tool_assists.selection_research import ResearchProvider
from src.domains.writing.assist_schemas import AssistCommand
from src.domains.writing.research import collect_writing_sources

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("passage", "document_text"), [("Transport public", "Brouillon"), ("", "Transport public")]
)
async def test_default_reuses_the_chat_knowledge_scope_without_public_search(
    monkeypatch: pytest.MonkeyPatch,
    passage: str,
    document_text: str,
) -> None:
    owner = uuid4()
    looked_up: list[str] = []

    async def unexpected(*args: object, **kwargs: object) -> None:
        pytest.fail("Public search needs explicit authorization")

    async def empty(user_id: UUID | None, query: str, **kwargs: object) -> None:
        looked_up.append(query)
        assert user_id == owner
        assert kwargs.get("only_space_ids") is None
        assert kwargs["run_id"] == "writer-test"

    async def enabled(_capability: object) -> bool:
        return True

    monkeypatch.setattr("src.domains.writing.research.search_explicit_query", unexpected)
    monkeypatch.setattr("src.domains.writing.research.retrieve_rag_context", empty)
    monkeypatch.setattr("src.domains.writing.research.is_capability_enabled", enabled)
    result = await collect_writing_sources(
        owner,
        "writer-test",
        "fr",
        AssistCommand(command_id=uuid4(), expected_revision=1, operation="rewrite"),
        passage=passage,
        document_text=document_text,
    )
    assert looked_up == ["Transport public"]
    assert result.evidence == ()
    assert result.status.web == "not_requested"
    assert result.status.knowledge == "empty"
    # The retrieval answers None for an account with no active space: nothing was searched,
    # so the consultation register is told of no read (ADR-263).
    assert result.opened == () and result.failed == ()


def _command(**fields: object) -> AssistCommand:
    return AssistCommand(command_id=uuid4(), expected_revision=1, operation="rewrite", **fields)


async def _enabled(_capability: object) -> bool:
    return True


class TestWhatTheRegisterIsToldOfTheKnowledge:
    """``opened`` and ``failed`` are what the runner files: only a search that ran is a read."""

    async def test_a_search_that_ran_is_a_read_whatever_it_found(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        chunk = SimpleNamespace(space_name="Notes", original_filename="a.md", content="Un extrait")
        found = iter([SimpleNamespace(chunks=[chunk]), SimpleNamespace(chunks=[])])

        async def searched(user_id: object, query: object, **kwargs: object) -> SimpleNamespace:
            return next(found)

        monkeypatch.setattr("src.domains.writing.research.retrieve_rag_context", searched)
        monkeypatch.setattr("src.domains.writing.research.is_capability_enabled", _enabled)

        used = await collect_writing_sources(uuid4(), "writer-test", "fr", _command(), passage="x")
        nothing = await collect_writing_sources(
            uuid4(), "writer-test", "fr", _command(), passage="x"
        )

        assert (used.status.knowledge, used.opened, used.failed) == ("used", ("knowledge",), ())
        assert [piece.source.key for piece in used.evidence] == ["space1"]
        assert (nothing.status.knowledge, nothing.opened, nothing.failed) == (
            "empty",
            ("knowledge",),
            (),
        )

    async def test_a_search_that_failed_is_a_failed_read(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        async def broken(user_id: object, query: object, **kwargs: object) -> None:
            raise ConnectionError("vector store down")

        monkeypatch.setattr("src.domains.writing.research.retrieve_rag_context", broken)
        monkeypatch.setattr("src.domains.writing.research.is_capability_enabled", _enabled)

        result = await collect_writing_sources(
            uuid4(), "writer-test", "fr", _command(), passage="x"
        )

        assert result.status.knowledge == "unavailable"
        assert result.opened == ("knowledge",) and result.failed == ("knowledge",)

    @pytest.mark.parametrize(
        ("fields", "passage", "status"),
        [
            # The person asked for no knowledge at all.
            ({"reference_spaces": ()}, "x", "not_requested"),
            # Nothing to search for: an empty document, no instruction.
            ({}, "", "empty"),
        ],
        ids=["not requested", "nothing to search for"],
    )
    async def test_no_search_no_read(
        self,
        monkeypatch: pytest.MonkeyPatch,
        fields: dict[str, object],
        passage: str,
        status: str,
    ) -> None:
        async def unexpected(*args: object, **kwargs: object) -> None:
            pytest.fail("Nothing was to be searched")

        monkeypatch.setattr("src.domains.writing.research.retrieve_rag_context", unexpected)
        monkeypatch.setattr("src.domains.writing.research.is_capability_enabled", _enabled)

        result = await collect_writing_sources(
            uuid4(), "writer-test", "fr", _command(**fields), passage=passage
        )

        assert result.status.knowledge == status
        assert result.opened == () and result.failed == ()


class TestWhatTheRegisterIsToldOfTheWeb:
    """The provider that searched is the section filed; one that failed is filed as failed."""

    async def test_the_provider_that_answered_is_the_read(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        source = SimpleNamespace(title="Titre", url="https://example.org/a", excerpt="Extrait")

        async def search(run: object, query: str) -> SimpleNamespace:
            assert query == "transport public"
            return SimpleNamespace(sources=[source], provider="brave")

        monkeypatch.setattr("src.domains.writing.research.search_explicit_query", search)
        monkeypatch.setattr("src.domains.writing.research.is_capability_enabled", _enabled)

        result = await collect_writing_sources(
            uuid4(),
            "writer-test",
            "fr",
            _command(use_web=True, research_query=" transport public ", reference_spaces=()),
        )

        assert result.status.web == "used"
        assert result.opened == ("brave",) and result.failed == ()

    async def test_a_provider_that_failed_is_named_and_failed(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        async def search(run: Any, query: str) -> None:
            async with run.reading("searxng"):
                raise TimeoutError

        monkeypatch.setattr("src.domains.writing.research.search_explicit_query", search)
        monkeypatch.setattr("src.domains.writing.research.is_capability_enabled", _enabled)

        result = await collect_writing_sources(
            uuid4(),
            "writer-test",
            "fr",
            _command(use_web=True, research_query="transport public", reference_spaces=()),
        )

        assert result.status.web == "unavailable"
        assert result.opened == ("searxng",) and result.failed == ("searxng",)

    @pytest.mark.parametrize(
        ("provider", "words"),
        [(None, 2), ("brave", BRAVE_SEARCH_MAX_QUERY_WORDS + 1)],
        ids=["no provider connected", "a query no provider takes"],
    )
    async def test_a_search_refused_before_any_provider_was_asked_is_no_read(
        self, monkeypatch: pytest.MonkeyPatch, provider: str | None, words: int
    ) -> None:
        """Through the Tools' real door: it refuses before a search leaves, so nothing was read."""

        async def preferred(_user_id: UUID) -> str | None:
            return provider

        async def unexpected(*args: object, **kwargs: object) -> None:
            pytest.fail("No search was to leave")

        monkeypatch.setattr(selection_research, "preferred_provider", preferred)
        monkeypatch.setattr(selection_research, "_search_at", unexpected)
        monkeypatch.setattr("src.domains.writing.research.is_capability_enabled", _enabled)

        result = await collect_writing_sources(
            uuid4(),
            "writer-test",
            "fr",
            _command(use_web=True, research_query=" ".join(["a"] * words), reference_spaces=()),
        )

        # Said to the person as it is, and filed nowhere: no provider was opened (ADR-263).
        assert result.status.web == "unavailable"
        assert result.opened == () and result.failed == ()


def test_every_section_the_research_files_is_declared_by_its_surface() -> None:
    """The register keeps only what the surface declares, and declares nothing nobody files."""
    declared = set(CONSULTATION_SURFACES["writing_assist"].domains)
    # The document itself, the knowledge spaces, and each provider a search may ask.
    assert {"document", "knowledge", *get_args(ResearchProvider)} == declared


async def test_disabled_knowledge_performs_no_lookup(monkeypatch: pytest.MonkeyPatch) -> None:
    async def disabled(_capability: object) -> bool:
        return False

    async def unexpected(*args: object, **kwargs: object) -> None:
        pytest.fail("The disabled knowledge capability must stay closed")

    monkeypatch.setattr("src.domains.writing.research.is_capability_enabled", disabled)
    monkeypatch.setattr("src.domains.writing.research.retrieve_rag_context", unexpected)
    result = await collect_writing_sources(
        uuid4(),
        "writer-test",
        "fr",
        AssistCommand(command_id=uuid4(), expected_revision=1, operation="proofread"),
        passage="Transport public",
    )
    assert result.status.knowledge == "disabled"


async def test_only_the_requested_reference_scope_goes_to_rag(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner, allowed = uuid4(), uuid4()

    async def empty(user_id: object, query: object, **kwargs: object) -> None:
        assert user_id == owner
        assert query == "Transport public"
        assert kwargs["only_space_ids"] == frozenset({allowed})

    monkeypatch.setattr("src.domains.writing.research.retrieve_rag_context", empty)

    async def enabled(_capability: object) -> bool:
        return True

    monkeypatch.setattr("src.domains.writing.research.is_capability_enabled", enabled)
    result = await collect_writing_sources(
        owner,
        "writer-test",
        "fr",
        AssistCommand(
            command_id=uuid4(),
            expected_revision=1,
            operation="verify",
            instructions="Transport public",
            reference_spaces=(allowed,),
        ),
    )
    assert result.status.knowledge == "empty"
