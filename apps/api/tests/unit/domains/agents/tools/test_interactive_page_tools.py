"""generate_interactive_page: guards, honest failures, what reaches the model (ADR-370).

Invocation mirrors ``test_document_generation_tools.py``: ``tool.coroutine(...)``,
module-level settings patch, in-memory tracker reset between tests.
"""

import uuid
from collections.abc import Iterator
from dataclasses import replace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID

import pytest

from src.core.config import settings
from src.core.field_names import FIELD_REGISTRY_ID
from src.domains.agents.data_registry.message_widgets import _json_size
from src.domains.agents.data_registry.models import RegistryItemType
from src.domains.agents.documents.dataset_manifest import DOCUMENT_DATASET_ID
from src.domains.agents.interactive_page.catalogue_manifests import (
    PAGE_SOURCE_DATA_DESCRIPTION,
    PAGE_SOURCE_DATASET_DESCRIPTION,
    PAGE_TOOL_DESCRIPTION,
    generate_interactive_page_catalogue_manifest,
)
from src.domains.agents.interactive_page.page_data import PageBuiltOn
from src.domains.agents.tools import interactive_page_tools as mod
from src.domains.agents.tools.common import ToolErrorCode
from src.domains.agents.tools.dataset_reading import ReadDataset, built_on, built_on_said
from src.domains.agents.tools.source_material import handed_said, source_text
from src.domains.agents.utils.rate_limiting import _rate_limit_tracker
from src.domains.document_generation.service import StoredDocument
from src.domains.feature_switches.registry import PlatformCapability
from src.domains.interactive_pages.document import PageRefusal, kept_bytes
from src.domains.interactive_pages.schemas import PageMode, PageSource
from src.domains.interactive_pages.service import (
    PageData,
    PageOutputTruncatedError,
    PageRefusedError,
    PageSourceNotFoundError,
    ProducedPage,
)
from src.domains.interactive_pages.verdict import NotRun, PageDefect, PageVerdict
from tests.helpers.runtime_context import make_tool_runtime

pytestmark = pytest.mark.unit

SETTINGS_PATCH_PATH = "src.core.config.get_settings"
_USER_ID = "11111111-1111-1111-1111-111111111111"
_SOURCE = "<html><head><title>Morpion</title></head><body><p>UNIQUE_PAGE_BODY</p></body></html>"
_STORED = StoredDocument(
    attachment_id=str(uuid.uuid4()),
    url="/api/v1/attachments/x",
    filename="morpion.html",
    size_bytes=1200,
    expires_at_iso=None,
)


@pytest.fixture(autouse=True)
def isolated() -> Iterator[AsyncMock]:
    """A clean rate tracker, the capability on, no settings store read."""
    _rate_limit_tracker.clear()
    wrapper = MagicMock()
    wrapper.rate_limit_enabled = True
    with (
        patch.object(mod, "is_capability_enabled", AsyncMock(return_value=True)) as gate,
        patch(SETTINGS_PATCH_PATH, return_value=wrapper),
    ):
        yield gate
    _rate_limit_tracker.clear()


def _runtime(language: str = "fr") -> Any:
    return make_tool_runtime(
        user_id=UUID(_USER_ID),
        thread_id="sub-agent-thread",
        conversation_id="conversation-1",
        language=language,
    )


def _produced(stored: StoredDocument | None = _STORED, **overrides: Any) -> ProducedPage:
    return ProducedPage(title="Morpion", source=_SOURCE, stored=stored, **overrides)


async def _call(service: AsyncMock | None = None, **kwargs: Any) -> Any:
    produce = service or AsyncMock(return_value=_produced())
    with (
        patch.object(mod, "produce_page", produce),
        patch.object(mod, "resolve_page_base", AsyncMock(return_value=None)),
    ):
        arguments: dict[str, Any] = {"instructions": "un morpion", "runtime": _runtime()}
        return await mod.generate_interactive_page.coroutine(**{**arguments, **kwargs})


class TestGuards:
    async def test_refuses_a_call_with_no_identity(self) -> None:
        runtime = MagicMock()
        runtime.context = None
        out = await _call(runtime=runtime)
        assert out.success is False
        assert out.error_code == "AUTH_ERROR"

    async def test_refuses_when_the_operator_switched_it_off(self, isolated: AsyncMock) -> None:
        isolated.return_value = False
        service = AsyncMock()
        out = await _call(service=service)
        assert out.success is False
        assert out.error_code == ToolErrorCode.CONFIGURATION_ERROR.value
        isolated.assert_awaited_once_with(PlatformCapability.INTERACTIVE_PAGES)
        service.assert_not_awaited()

    async def test_refuses_an_unknown_mode_and_publishes_the_accepted_ones(self) -> None:
        service = AsyncMock()
        out = await _call(service=service, mode="draw")
        assert out.success is False
        assert out.error_code == ToolErrorCode.INVALID_INPUT.value
        for mode in PageMode:
            assert mode.value in out.message
        service.assert_not_awaited()

    def test_a_mode_is_repaired_when_only_its_spelling_differs(self) -> None:
        assert mod._parsed_mode(" Revise ") is PageMode.REVISE

    @pytest.mark.parametrize("mode", ["create", "revise"])
    async def test_a_writer_needs_instructions(self, mode: str) -> None:
        service = AsyncMock()
        out = await _call(service=service, mode=mode, instructions="   ")
        assert out.success is False
        assert out.error_code == ToolErrorCode.MISSING_REQUIRED_PARAM.value
        service.assert_not_awaited()

    @pytest.mark.parametrize("mode", ["show", "code"])
    async def test_showing_needs_none(self, mode: str) -> None:
        out = await _call(mode=mode, instructions="")
        assert out.success is True


class TestSuccess:
    async def test_the_page_travels_in_the_registry_under_its_policy(self) -> None:
        out = await _call()
        assert out.success is True
        ((registry_id, item),) = out.registry_updates.items()
        assert item.type is RegistryItemType.PAGE_APP
        payload = item.payload
        assert payload[FIELD_REGISTRY_ID] == registry_id
        assert payload["title"] == "Morpion"
        assert payload["initial_view"] == "page"
        assert payload["html_content"].startswith('<!DOCTYPE html><meta charset="utf-8">')
        assert payload["html_content"][payload["source_offset"] :] == _SOURCE

    async def test_the_model_never_reads_the_page(self) -> None:
        """Its code would be retyped into the answer, and paid for twice."""
        out = await _call()
        assert "UNIQUE_PAGE_BODY" not in out.message
        assert "UNIQUE_PAGE_BODY" not in str(out.structured_data)
        assert out.structured_data, "an empty block would fall back on the registry payload"

    async def test_the_message_forbids_repeating_the_code(self) -> None:
        out = await _call()
        assert "Do NOT repeat its code" in out.message
        assert "Code button" in out.message

    async def test_the_file_is_named_to_the_model(self) -> None:
        out = await _call()
        (entry,) = out.structured_data["page_apps"]
        assert entry["filename"] == "morpion.html"

    async def test_a_source_request_opens_on_the_code_and_files_nothing(self) -> None:
        out = await _call(
            service=AsyncMock(return_value=_produced(stored=None)), mode="code", instructions=""
        )
        (item,) = out.registry_updates.values()
        assert item.payload["initial_view"] == "code"
        (entry,) = out.structured_data["page_apps"]
        assert entry["filename"] is None
        assert "Do NOT retype it" in out.message

    async def test_a_cut_source_is_stated_to_the_model(self) -> None:
        out = await _call(service=AsyncMock(return_value=_produced(truncated_source=True)))
        assert "truncated" in out.message

    async def test_the_service_receives_the_conversation_and_the_language(self) -> None:
        service = AsyncMock(return_value=_produced())
        await _call(service=service, runtime=_runtime(language="de"), filename="jeu")
        request = service.await_args.args[0] if service.await_args else None
        assert request is not None
        assert request.conversation_id == "conversation-1"
        assert request.language == "de"
        assert request.user_id == UUID(_USER_ID)
        assert request.requested_filename == "jeu"
        assert request.mode is PageMode.CREATE

    async def test_the_base_reaches_the_service(self) -> None:
        service = AsyncMock(return_value=_produced())
        base = PageSource(html="<p>x</p>", title="X")
        resolver = AsyncMock(return_value=base)
        runtime = replace(_runtime(), config={"metadata": {"run_id": "run-of-the-turn"}})
        with (
            patch.object(mod, "produce_page", service),
            patch.object(mod, "resolve_page_base", resolver),
        ):
            await mod.generate_interactive_page.coroutine(
                instructions="fond violet", mode="revise", runtime=runtime
            )
        resolver.assert_awaited_once_with(
            PageMode.REVISE,
            "",
            "conversation-1",
            user_id=UUID(_USER_ID),
            run_id="run-of-the-turn",
        )
        assert service.await_args is not None
        assert service.await_args.args[0].base == base


class TestPageBuiltOnADataset:
    """The call names a dataset; the host reads it, and the result says what the page holds."""

    _FACTS = {
        "documents": 13,
        "records": 390,
        "remarks": 109,
        "unresolved_lines": 2,
        "unresolved_documents": 1,
        "unresolved_in": [
            {"file": "fiche.pdf", "lines": 2, "quoted": ["Dos | 14,72", "Brasse | 9,1"]}
        ],
        "unwritten_values": 0,
        "unwritten_documents": 0,
        "unwritten_in": [],
        "data_bytes": 96000,
    }

    def _built_on(self) -> PageBuiltOn:
        return PageBuiltOn(
            data=PageData(text="[]", told="the form"),
            read=ReadDataset(dataset=None, data=[], facts=dict(self._FACTS)),
        )

    def _of_two(self) -> PageBuiltOn:
        """A page built on two documents: the one asked for, and one a plan took along."""
        data = [
            {"file": f"{name}.pdf", "document": {}, "records": [{"score": "16,28"}], "remarks": []}
            for name in ("asked", "other")
        ]
        read = ReadDataset(dataset=None, data=data, facts=built_on(data, None))
        return PageBuiltOn(data=PageData(text="[]", told="the form"), read=read)

    async def _shown(self, built: PageBuiltOn, run: PageVerdict | None) -> Any:
        with patch.object(mod, "page_built_on", AsyncMock(return_value=built)):
            return await _call(
                service=AsyncMock(return_value=_produced(run=run)),
                source_dataset="ds_0123456789ab",
            )

    async def test_the_data_of_the_dataset_reaches_the_writer_s_service(self) -> None:
        service = AsyncMock(return_value=_produced())
        reader = AsyncMock(return_value=self._built_on())
        with patch.object(mod, "page_built_on", reader):
            await _call(service=service, source_dataset="  ds_0123456789ab ")

        reader.assert_awaited_once_with(UUID(_USER_ID), "ds_0123456789ab", PageMode.CREATE, None)
        assert service.await_args is not None
        assert service.await_args.args[0].data == PageData(text="[]", told="the form")

    async def test_the_result_says_what_the_page_was_built_on(self) -> None:
        with patch.object(mod, "page_built_on", AsyncMock(return_value=self._built_on())):
            out = await _call(source_dataset="ds_0123456789ab")

        assert out.success is True
        assert out.message.endswith(built_on_said(self._FACTS))
        assert "2 line(s) of 1 of them were not transcribed whole" in out.message
        # What a document says is data, and so is a reference: neither is a word of
        # the tool, which an answer may repeat to the person.
        assert "Dos | 14,72" not in out.message and "ds_" not in out.message
        (entry,) = out.structured_data["page_apps"]
        assert entry["data"] == self._FACTS

    @pytest.mark.parametrize("settled", [True, False])
    async def test_a_page_that_chose_among_its_documents_is_told_by_those_found_in_it(
        self, settled: bool
    ) -> None:
        # Told of the fifty documents a plan had transcribed, an answer listed them all as
        # what a page of three statements rests on, with the gaps of the forty-seven others.
        found = PageVerdict(
            ran=True, settled=settled, shows="part", chosen=True, documents=2, documents_whole=(0,)
        )

        out = await self._shown(self._of_two(), found)

        (entry,) = out.structured_data["page_apps"]
        assert (entry["data"]["files"], entry["data"]["documents_in_data"]) == (["asked.pdf"], 2)
        assert built_on_said(entry["data"]) in out.message
        assert "1 of the 2 document(s)" in out.message

    @pytest.mark.parametrize(
        "run",
        [
            None,
            PageVerdict.not_run(NotRun.DISABLED),
            # Held to every document, it lacks one: that is a fault, told as one.
            PageVerdict(
                ran=True, settled=True, shows="everything", documents=2, documents_whole=(0,)
            ),
            # Figures its code computed: no document can be told in them.
            PageVerdict(ran=True, settled=True, shows="part", chosen=True, documents=2),
        ],
    )
    async def test_any_other_page_is_told_by_all_it_was_built_on(
        self, run: PageVerdict | None
    ) -> None:
        built = self._of_two()

        out = await self._shown(built, run)

        (entry,) = out.structured_data["page_apps"]
        assert entry["data"] == built.read.facts
        assert built_on_said(built.read.facts) in out.message

    async def test_a_dataset_that_cannot_be_used_pays_no_writer(self) -> None:
        service = AsyncMock()
        refusal = mod.UnifiedToolOutput.failure(message="too much data", error_code="X")
        with patch.object(mod, "page_built_on", AsyncMock(return_value=refusal)):
            out = await _call(service=service, source_dataset="ds_0123456789ab")

        assert out is refusal
        service.assert_not_awaited()

    async def test_a_page_built_on_no_dataset_carries_no_data_of_one(self) -> None:
        service = AsyncMock(return_value=_produced())
        out = await _call(service=service)

        assert service.await_args is not None
        assert service.await_args.args[0].data is None
        (entry,) = out.structured_data["page_apps"]
        assert "data" not in entry
        assert "Built on" not in out.message

    async def test_a_page_built_on_a_dataset_says_the_dataset_alone(self) -> None:
        with patch.object(mod, "page_built_on", AsyncMock(return_value=self._built_on())):
            out = await _call(source_dataset="ds_0123456789ab", source_data="des notes")

        assert "had no source" not in out.message
        assert "character(s) of source data" not in out.message

    async def test_the_weight_a_page_is_refused_on_is_never_under_what_the_archive_counts(
        self,
    ) -> None:
        # ``kept_bytes`` decides before any file is written; the archive counts afterwards,
        # on the serialized item. An estimate under the real weight would let through a
        # page the archive then drops.
        source = (
            '<body><p title="a « quoted » title">Ligne\n\tde page, "guillemets" et \\ barre</p>'
            + _SOURCE * 40
            + "</body>"
        )
        page = ProducedPage(title='Fiches "T1"\n2025', source=source, stored=None)

        out = mod._page_output(page, PageMode.CREATE, self._built_on(), "")

        (item,) = out.registry_updates.values()
        archived = _json_size(item.model_dump(mode="json"))
        assert archived <= kept_bytes(page.source, page.title) < archived + 2048


class TestWhatANewPageWasWrittenFrom:
    """A new page built on no dataset says what its writer had (``handed_said``)."""

    async def test_a_page_written_from_its_instructions_alone_says_so(self) -> None:
        out = await _call(instructions="tous les mouvements du compte, filtrables")

        assert out.success is True
        assert (
            handed_said("", instructions="tous les mouvements du compte, filtrables") in out.message
        )

    async def test_a_page_written_from_a_text_says_how_much_it_was_handed(self) -> None:
        out = await _call(source_data="12/01 ; LIBRAIRIE ; -23,40")

        assert handed_said("12/01 ; LIBRAIRIE ; -23,40", instructions="un morpion") in out.message
        assert "had no source" not in out.message

    async def test_a_result_chained_into_the_material_is_counted_as_the_writer_reads_it(
        self,
    ) -> None:
        chained = [{"title": "Résultats du club", "score": "16,28"}]

        out = await _call(source_data=chained)

        assert f"{len(source_text(chained))} character(s) of source data" in out.message

    @pytest.mark.parametrize("mode", ["revise", "show", "code"])
    async def test_a_page_that_is_not_new_says_nothing_of_a_source(self, mode: str) -> None:
        # A revision works on its page and a showing writes nothing: neither was « handed
        # nothing », and saying so would deny the data their page already holds.
        out = await _call(mode=mode, instructions="fond violet")

        assert out.success is True
        assert "had no source" not in out.message
        assert "character(s) of source data" not in out.message

    async def test_what_the_page_was_written_from_comes_before_what_its_run_found(self) -> None:
        clean = PageVerdict(ran=True, controls=2, pressed=9, settled=True)

        out = await _call(service=AsyncMock(return_value=_produced(run=clean)))

        assert out.message.index("had no source") < out.message.index("no fault")


class TestThePageWasRun:
    """The verdict of the page's run is said in the result, in every case."""

    async def test_a_clean_run_is_said_and_carried(self) -> None:
        clean = PageVerdict(ran=True, controls=3, pressed=5, settled=True)

        out = await _call(service=AsyncMock(return_value=_produced(run=clean)))

        assert out.success is True
        assert "run before being shown, its 3 control(s) pressed: no fault" in out.message
        (entry,) = out.structured_data["page_apps"]
        assert entry["run"] == clean.facts()

    async def test_a_fault_left_in_the_page_shown_is_said_and_the_page_is_still_shown(
        self,
    ) -> None:
        at_fault = PageVerdict(
            ran=True, defects=(PageDefect.PRESS_FAULT,), faults_pressing=2, settled=True
        )
        page = _produced(run=at_fault, found_first=at_fault)

        out = await _call(service=AsyncMock(return_value=page))

        assert out.success is True, "a page at fault is shown and said, never lost"
        assert len(out.registry_updates) == 1
        assert "found the page at fault: 2 script failure(s)" in out.message
        assert "did not do better" in out.message
        (entry,) = out.structured_data["page_apps"]
        assert entry["run"]["defects"] == ["press_fault"]
        assert entry["run"]["corrected"] is False

    async def test_a_run_that_did_not_happen_is_said(self) -> None:
        away = PageVerdict.not_run(NotRun.UNAVAILABLE)

        out = await _call(service=AsyncMock(return_value=_produced(run=away)))

        assert "was not run before being shown (the browser was unavailable)" in out.message
        (entry,) = out.structured_data["page_apps"]
        assert entry["run"] == {"ran": False, "why_not": "unavailable"}

    async def test_a_page_shown_as_it_exists_says_nothing_of_a_run(self) -> None:
        out = await _call(service=AsyncMock(return_value=_produced()), mode="show")

        assert "run before" not in out.message
        assert "was not run" not in out.message
        (entry,) = out.structured_data["page_apps"]
        assert "run" not in entry

    async def test_what_is_said_of_the_run_comes_before_a_cut_source_is_stated(self) -> None:
        clean = PageVerdict(ran=True, controls=1, settled=True)
        page = _produced(run=clean, truncated_source=True)

        out = await _call(service=AsyncMock(return_value=page))

        assert out.message.index("no fault") < out.message.index(mod._TRUNCATED_NOTE.strip())


class TestHonestFailures:
    async def test_nothing_to_work_from(self) -> None:
        out = await _call(service=AsyncMock(side_effect=PageSourceNotFoundError), mode="show")
        assert out.success is False
        assert out.error_code == ToolErrorCode.NOT_FOUND.value

    async def test_a_cut_page_names_the_budget(self) -> None:
        out = await _call(service=AsyncMock(side_effect=PageOutputTruncatedError(16000)))
        assert out.success is False
        assert "16000" in out.message
        assert "No page was produced" in out.message

    @pytest.mark.parametrize("refusal", list(PageRefusal))
    async def test_every_refusal_is_said_in_its_own_words(self, refusal: PageRefusal) -> None:
        out = await _call(service=AsyncMock(side_effect=PageRefusedError(refusal)))
        assert out.success is False
        assert out.message == mod._REFUSAL_MESSAGES[refusal]

    async def test_a_failure_of_the_writer_stays_a_failure(self) -> None:
        out = await _call(service=AsyncMock(side_effect=RuntimeError("provider down")))
        assert "RuntimeError" not in out.message
        assert out.success is False
        assert "No page was produced" in out.message
        assert "provider down" not in out.message


def test_the_schema_the_loop_binds_says_what_the_manifest_says() -> None:
    assert mod.generate_interactive_page.description == PAGE_TOOL_DESCRIPTION
    schema = mod.generate_interactive_page.tool_call_schema.model_json_schema()["properties"]
    manifest = generate_interactive_page_catalogue_manifest
    # The loop binds the schema, the planner reads the manifest: one wording for both,
    # parameter by parameter.
    assert {name: field.get("description") for name, field in schema.items()} == {
        parameter.name: parameter.description for parameter in manifest.parameters
    }


def test_the_bound_of_a_page_s_data_is_published_to_whoever_asks_for_the_page() -> None:
    """A dataset past the bound is refused: the caller reads the bound before it asks."""
    kilobytes = settings.interactive_page_data_max_bytes // 1024
    assert f"{kilobytes} KB" in PAGE_SOURCE_DATASET_DESCRIPTION
    assert "source_dataset" in PAGE_TOOL_DESCRIPTION
    (parameter,) = (
        p
        for p in generate_interactive_page_catalogue_manifest.parameters
        if p.name == "source_dataset"
    )
    assert parameter.semantic_type == DOCUMENT_DATASET_ID


class TestWhatTheLoopIsTold:
    """A limit the frame enforces is published to whoever asks for the page (ADR-184)."""

    def test_the_tool_says_a_page_has_no_network(self) -> None:
        """Told nothing, the loop asked for an embedded map, and the page showed a hole."""
        assert "no network" in PAGE_TOOL_DESCRIPTION
        assert "iframe" in PAGE_TOOL_DESCRIPTION

    def test_the_tool_says_what_a_map_needs(self) -> None:
        """A page cannot look a place up: its coordinates travel with the request."""
        assert "latitude" in PAGE_TOOL_DESCRIPTION
        assert "latitude" in PAGE_SOURCE_DATA_DESCRIPTION

    def test_the_refusal_of_an_embedded_document_says_what_to_ask_instead(self) -> None:
        message = mod._REFUSAL_MESSAGES[PageRefusal.EMBEDDED_DOCUMENT]
        assert "No page was produced" in message
        assert "iframe" in message
