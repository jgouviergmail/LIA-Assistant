"""One page, written, checked and kept (ADR-370).

Boundaries are faked where the service meets them: the structured door, the
attachments repository, the session. What is asserted is what leaves: the file,
the card, the refusals. A failure leaves no card behind, and a mode that needs no
writer calls none.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, Mock, patch

import pytest
from prometheus_client import REGISTRY

from src.core.config import settings as app_settings
from src.core.constants import DYNAMIC_CONTEXT_MARKER, INTERACTIVE_PAGE_BYTES_PER_OUTPUT_TOKEN
from src.core.map_tile_providers import MAP_TILE_PROVIDERS
from src.domains.attachments.models import AttachmentOrigin
from src.domains.document_generation import document_store
from src.domains.document_generation import service as document_service
from src.domains.interactive_pages import service as svc
from src.domains.interactive_pages.data_slot import DATA_ELEMENT, DATA_PLACEHOLDER, encoded
from src.domains.interactive_pages.document import PageRefusal, page_frame
from src.domains.interactive_pages.schemas import PageContent, PageMode, PageSource
from src.domains.interactive_pages.verdict import NotRun, PageDefect, PageVerdict
from src.infrastructure.llm.structured_output import StructuredOutputTruncatedError
from tests.helpers.attachment_publication import CapturingAttachmentRepository as _FakeRepo
from tests.helpers.attachment_publication import publication_session as _fake_db_context
from tests.helpers.run_authority import unit_run_authority

pytestmark = pytest.mark.unit

_OWNER = uuid.UUID("00000000-0000-0000-0000-000000000001")
_CONVERSATION = "00000000-0000-0000-0000-00000000c001"
_RUNTIME = "00000000-0000-0000-0000-00000000c002"
PAGE = '<!doctype html><html lang="fr"><head><title>Morpion</title></head><body><p>🎃</p></body></html>'


CLEAN_RUN = PageVerdict(ran=True, settled=True)


def _counted(metric: str, **labels: str) -> float:
    return REGISTRY.get_sample_value(metric, labels) or 0.0


class FakeRuns:
    """The run of a page, scripted: each call answers the next verdict, a clean one after."""

    def __init__(self) -> None:
        self.verdicts: list[PageVerdict] = []
        self.calls: list[tuple[str, Any]] = []

    async def __call__(self, source: str, data: Any) -> PageVerdict:
        self.calls.append((source, data))
        return self.verdicts.pop(0) if self.verdicts else CLEAN_RUN


@pytest.fixture(autouse=True)
def runs(monkeypatch: pytest.MonkeyPatch) -> FakeRuns:
    """No test of the service starts a browser: the run is the boundary, faked here."""
    fake = FakeRuns()
    monkeypatch.setattr(svc, "run_page", fake)
    return fake


@pytest.fixture(autouse=True)
def storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    monkeypatch.setattr(app_settings, "attachments_storage_path", str(tmp_path))
    _FakeRepo.snapshot = {}
    document_store.get_and_clear_pending_documents(_RUNTIME)
    with (
        unit_run_authority(_OWNER, uuid.UUID(_CONVERSATION), uuid.UUID(_RUNTIME)),
        patch("src.domains.attachments.file_publication.AttachmentFileRepository", _FakeRepo),
        patch.object(document_service, "get_db_context", _fake_db_context),
    ):
        yield tmp_path
    document_store.get_and_clear_pending_documents(_RUNTIME)


def _request(mode: PageMode, **overrides: Any) -> svc.PageRequest:
    values: dict[str, Any] = {
        "mode": mode,
        "user_id": _OWNER,
        "conversation_id": _CONVERSATION,
        "delivery_runtime_id": _RUNTIME,
        "instructions": "un morpion d'Halloween",
        "source_data": "",
        "base": None,
        "requested_filename": "",
        "language": "fr",
        "config": None,
    }
    return svc.PageRequest(**{**values, **overrides})


def _written(html: str = PAGE, stem: str = "morpion-halloween") -> PageContent:
    return PageContent(filename_stem=stem, title="Morpion d'Halloween", html=html)


async def test_a_new_page_is_written_stored_and_carded(storage: Path) -> None:
    writer = AsyncMock(return_value=_written())
    with patch.object(svc, "_call_page_llm", writer):
        page = await svc.produce_page(_request(PageMode.CREATE))

    writer.assert_awaited_once()
    assert page.title == "Morpion d'Halloween"
    assert page.source == PAGE
    assert page.stored is not None
    assert page.stored.filename == "morpion-halloween.html"

    row = _FakeRepo.snapshot
    assert row["mime_type"] == "text/html"
    assert row["origin"] == AttachmentOrigin.GENERATED_DOCUMENT.value
    assert row["title"] == "morpion-halloween.html"
    assert row["expires_at"] > datetime.now(UTC)

    data = (storage / row["file_path"]).read_bytes()
    assert data.startswith(b'<!DOCTYPE html><meta charset="utf-8">')
    assert data.endswith(PAGE.encode())
    assert row["file_size"] == len(data)

    assert row["conversation_id"] == uuid.UUID(_CONVERSATION)
    assert document_store.peek_pending_documents(_CONVERSATION) == []
    (card,) = document_store.peek_pending_documents(_RUNTIME)
    assert card.doc_type == "html"
    assert card.filename == "morpion-halloween.html"


async def test_a_requested_filename_wins_and_is_sanitized() -> None:
    with patch.object(svc, "_call_page_llm", AsyncMock(return_value=_written())):
        page = await svc.produce_page(_request(PageMode.CREATE, requested_filename="../mon/jeu"))
    assert page.stored is not None
    assert page.stored.filename == ".._mon_jeu.html".lstrip(".")


async def test_a_page_with_no_usable_name_still_gets_a_filename() -> None:
    with patch.object(svc, "_call_page_llm", AsyncMock(return_value=_written(stem="///"))):
        page = await svc.produce_page(_request(PageMode.CREATE))
    assert page.stored is not None
    assert page.stored.filename == "_.html"


async def test_a_revision_hands_the_current_page_to_the_writer() -> None:
    writer = AsyncMock(return_value=_written())
    base = PageSource(html="<p>avant</p>", title="Avant")
    with patch.object(svc, "_call_page_llm", writer):
        await svc.produce_page(_request(PageMode.REVISE, base=base, instructions="fond violet"))
    assert writer.await_args is not None
    assert writer.await_args.args[0].base == base


@pytest.mark.parametrize("mode", [PageMode.SHOW, PageMode.CODE])
async def test_showing_what_exists_calls_no_writer(mode: PageMode) -> None:
    writer = AsyncMock()
    base = PageSource(html=PAGE, title="Morpion")
    with patch.object(svc, "_call_page_llm", writer):
        page = await svc.produce_page(_request(mode, base=base, instructions=""))
    writer.assert_not_awaited()
    assert page.source == PAGE
    assert page.title == "Morpion"


@pytest.mark.parametrize("mode", [PageMode.REVISE, PageMode.SHOW, PageMode.CODE])
async def test_a_mode_with_nothing_to_work_from_says_so_and_pays_no_writer(mode: PageMode) -> None:
    writer = AsyncMock()
    with (
        patch.object(svc, "_call_page_llm", writer),
        pytest.raises(svc.PageSourceNotFoundError),
    ):
        await svc.produce_page(_request(mode, base=None))
    writer.assert_not_awaited()


async def test_show_files_the_page_and_code_files_nothing() -> None:
    base = PageSource(html=PAGE, title="Morpion")
    shown = await svc.produce_page(_request(PageMode.SHOW, base=base))
    assert shown.stored is not None
    assert shown.stored.filename == "Morpion.html"
    _FakeRepo.snapshot = {}
    document_store.get_and_clear_pending_documents(_CONVERSATION)

    code = await svc.produce_page(_request(PageMode.CODE, base=base))
    assert code.stored is None
    assert _FakeRepo.snapshot == {}
    assert document_store.peek_pending_documents(_CONVERSATION) == []


async def test_a_page_cut_at_the_budget_is_refused_and_names_it() -> None:
    cut = AsyncMock(
        side_effect=StructuredOutputTruncatedError(
            "cut", provider="anthropic", schema_name="PageContent"
        )
    )
    with (
        patch.object(svc, "_call_page_llm", cut),
        pytest.raises(svc.PageOutputTruncatedError) as err,
    ):
        await svc.produce_page(_request(PageMode.CREATE))
    assert err.value.budget_tokens > 0
    assert _FakeRepo.snapshot == {}
    assert document_store.peek_pending_documents(_CONVERSATION) == []


@pytest.mark.parametrize(
    ("html", "refusal"),
    [
        ("<body><script>var a=1;", PageRefusal.UNCLOSED_SCRIPT),
        (
            '<body><script src="https://cdn.example/x.js"></script></body>',
            PageRefusal.EXTERNAL_SCRIPT,
        ),
        ("rien", PageRefusal.EMPTY),
        (
            '<body><iframe src="https://maps.example/maps?q=x&output=embed"></iframe></body>',
            PageRefusal.EMBEDDED_DOCUMENT,
        ),
    ],
)
async def test_a_page_that_cannot_work_is_refused_before_any_file(
    html: str, refusal: PageRefusal
) -> None:
    with (
        patch.object(svc, "_call_page_llm", AsyncMock(return_value=_written(html))),
        pytest.raises(svc.PageRefusedError) as err,
    ):
        await svc.produce_page(_request(PageMode.CREATE))
    assert err.value.refusal is refusal
    assert _FakeRepo.snapshot == {}
    assert document_store.peek_pending_documents(_CONVERSATION) == []


async def test_a_page_over_its_budget_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(app_settings, "interactive_page_max_bytes", 1024)
    html = f"<p>{'x' * 2000}</p>"
    with (
        patch.object(svc, "_call_page_llm", AsyncMock(return_value=_written(html))),
        pytest.raises(svc.PageRefusedError) as err,
    ):
        await svc.produce_page(_request(PageMode.CREATE))
    assert err.value.refusal is PageRefusal.TOO_LARGE


async def test_what_jsonb_refuses_never_reaches_the_message() -> None:
    with patch.object(svc, "_call_page_llm", AsyncMock(return_value=_written("<p>a\x00b</p>"))):
        page = await svc.produce_page(_request(PageMode.CREATE))
    assert page.source == "<p>ab</p>"


async def test_a_page_with_no_title_is_still_named() -> None:
    base = PageSource(html=PAGE, title="")
    page = await svc.produce_page(_request(PageMode.SHOW, base=base))
    assert page.stored is not None
    assert page.stored.filename == "page.html"


async def test_a_cut_source_is_stated(monkeypatch: pytest.MonkeyPatch) -> None:
    """A cut is said: the writer read less than the caller handed over."""
    monkeypatch.setattr(app_settings, "document_generation_max_source_chars", 1000)
    with patch.object(svc, "_call_page_llm", AsyncMock(return_value=_written())):
        cut = await svc.produce_page(_request(PageMode.CREATE, source_data="x" * 1001))
        whole = await svc.produce_page(_request(PageMode.CREATE, source_data="x" * 1000))
    assert cut.truncated_source is True
    assert whole.truncated_source is False


async def test_showing_a_long_page_cuts_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(app_settings, "document_generation_max_source_chars", 1000)
    base = PageSource(html=f"<p>{'x' * 5000}</p>", title="Long")
    page = await svc.produce_page(_request(PageMode.SHOW, base=base, source_data=base.html))
    assert page.source == base.html
    assert page.truncated_source is False


async def test_a_storage_failure_queues_no_card() -> None:
    failing = Mock(side_effect=OSError("disk full"))
    with (
        patch.object(svc, "_call_page_llm", AsyncMock(return_value=_written())),
        patch("src.domains.attachments.generated_publication._write_bytes", failing),
        pytest.raises(OSError),
    ):
        await svc.produce_page(_request(PageMode.CREATE))
    failing.assert_called_once()
    assert document_store.peek_pending_documents(_RUNTIME) == []


DATA_PAGE = (
    '<!doctype html><html lang="fr"><head><title>Fiches</title></head><body><main></main>'
    f"{DATA_ELEMENT}<script>(function(){{render();}})();</script></body></html>"
)
PAGE_DATA = svc.PageData(
    text=encoded([{"file": "camille.pdf", "records": [{"score": "16,28"}]}]),
    told="The record type of the data: one score of one sheet",
)


class TestPageBuiltOnData:
    """The writer writes the element, the host fills it: no figure is typed by a model."""

    async def test_the_host_puts_the_data_in_the_page_and_in_its_file(self, storage: Path) -> None:
        with patch.object(svc, "_call_page_llm", AsyncMock(return_value=_written(DATA_PAGE))):
            page = await svc.produce_page(_request(PageMode.CREATE, data=PAGE_DATA))

        assert page.source == DATA_PAGE.replace(DATA_PLACEHOLDER, PAGE_DATA.text)
        stored = (storage / _FakeRepo.snapshot["file_path"]).read_bytes()
        assert stored.endswith(page.source.encode())
        assert b"16,28" in stored

    async def test_a_page_that_reads_no_data_element_is_refused_before_any_file(self) -> None:
        # Its script could show nothing of the data: a page that says nothing is never shown.
        with (
            patch.object(svc, "_call_page_llm", AsyncMock(return_value=_written(PAGE))),
            pytest.raises(svc.PageRefusedError) as err,
        ):
            await svc.produce_page(_request(PageMode.CREATE, data=PAGE_DATA))

        assert err.value.refusal is PageRefusal.NO_DATA_ELEMENT
        assert _FakeRepo.snapshot == {}
        assert document_store.peek_pending_documents(_RUNTIME) == []

    def test_the_writer_is_told_the_element_and_the_data_only_when_there_is_data(self) -> None:
        with_data_values = svc.prompt_values(_request(PageMode.CREATE, data=PAGE_DATA))
        told = str(with_data_values["data"])

        assert DATA_ELEMENT in told
        assert PAGE_DATA.told in told
        # The writer is never handed the data itself: the element is the host's to fill.
        assert "16,28" not in svc.load_page_prompt().format(**with_data_values)
        assert svc.prompt_values(_request(PageMode.CREATE))["data"] == ""

    async def test_a_revision_reads_the_page_without_its_data_and_keeps_the_data(self) -> None:
        filled = DATA_PAGE.replace(DATA_PLACEHOLDER, PAGE_DATA.text)
        base = PageSource(html=filled, title="Fiches")
        request = _request(PageMode.REVISE, base=base, data=PAGE_DATA, instructions="fond clair")
        revised = DATA_PAGE.replace("<main></main>", "<main class='clair'></main>")

        assert svc.prompt_values(request)["current_page"] == DATA_PAGE
        with patch.object(svc, "_call_page_llm", AsyncMock(return_value=_written(revised))):
            page = await svc.produce_page(request)

        assert page.source == revised.replace(DATA_PLACEHOLDER, PAGE_DATA.text)

    def test_a_page_whose_data_the_host_cannot_put_back_is_handed_whole_to_the_writer(self) -> None:
        # The element holds something the call has no data for (a page somebody pasted,
        # its own settings in the element): taken out, it would be gone from the revision.
        own = DATA_PAGE.replace(DATA_PLACEHOLDER, '{"theme": "sombre"}')
        request = _request(PageMode.REVISE, base=PageSource(html=own, title="Fiches"))

        assert svc.prompt_values(request)["current_page"] == own

    async def test_the_ceiling_of_a_page_weighs_its_code_never_its_data(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(app_settings, "interactive_page_max_bytes", len(DATA_PAGE) + 100)
        heavy = svc.PageData(text=encoded([{"text": "x" * 5000}]), told="")

        with patch.object(svc, "_call_page_llm", AsyncMock(return_value=_written(DATA_PAGE))):
            page = await svc.produce_page(_request(PageMode.CREATE, data=heavy))

        assert len(page.source) > app_settings.interactive_page_max_bytes

    async def test_showing_a_page_that_carries_data_keeps_it_whole(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(app_settings, "interactive_page_max_bytes", len(DATA_PAGE) + 100)
        filled = DATA_PAGE.replace(DATA_PLACEHOLDER, encoded([{"text": "x" * 5000}]))
        base = PageSource(html=filled, title="Fiches")

        page = await svc.produce_page(_request(PageMode.SHOW, base=base))

        assert page.source == filled

    async def test_a_mode_that_writes_nothing_puts_no_data_in_the_page(self) -> None:
        # Shown as it is means as it is: data handed with such a call changes nothing.
        base = PageSource(html=DATA_PAGE, title="Fiches")

        page = await svc.produce_page(_request(PageMode.SHOW, base=base, data=PAGE_DATA))

        assert page.source == DATA_PAGE

    async def test_a_page_too_heavy_to_be_kept_with_its_message_is_refused(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # A page travels with its message: one the archive would drop is refused, with
        # no file, rather than shown once and lost at the next reload.
        monkeypatch.setattr(app_settings, "widget_persist_max_bytes", 4096)
        heavy = svc.PageData(text=encoded([{"text": "x" * 5000}]), told="")

        with (
            patch.object(svc, "_call_page_llm", AsyncMock(return_value=_written(DATA_PAGE))),
            pytest.raises(svc.PageRefusedError) as err,
        ):
            await svc.produce_page(_request(PageMode.CREATE, data=heavy))

        assert err.value.refusal is PageRefusal.TOO_HEAVY
        assert _FakeRepo.snapshot == {}


SHEETS = [
    {
        "file": "camille-t1.pdf",
        "document": {"period": "Trimestre 1"},
        "records": [{"discipline": "Nage libre", "score": "16,28"}],
        "remarks": [],
    }
]
SHEETS_DATA = svc.PageData(text=encoded(SHEETS), told="The record type: one score of a sheet")
AT_FAULT = PageVerdict(
    ran=True, defects=(PageDefect.PRESS_FAULT,), faults_pressing=3, controls=2, settled=True
)
LESS_AT_FAULT = PageVerdict(ran=True, defects=(PageDefect.OVERFLOW,), settled=True)
CORRECTED_PAGE = DATA_PAGE.replace("render();", "render(state);")


class TestAPageIsRunBeforeItIsShown:
    """A written page is run; found at fault, it goes back to its writer once."""

    async def test_a_clean_page_is_shown_as_written_with_its_verdict(self, runs: FakeRuns) -> None:
        writer = AsyncMock(return_value=_written(DATA_PAGE))
        with patch.object(svc, "_call_page_llm", writer):
            page = await svc.produce_page(_request(PageMode.CREATE, data=SHEETS_DATA))

        writer.assert_awaited_once()
        filled = DATA_PAGE.replace(DATA_PLACEHOLDER, SHEETS_DATA.text)
        # The page is run as it will be shown, its data in it, and held to that data.
        assert runs.calls == [(filled, SHEETS)]
        assert page.run is CLEAN_RUN
        assert (page.corrected, page.found_first) == (False, None)

    async def test_a_page_at_fault_goes_back_to_its_writer_with_the_facts_of_its_run(
        self, runs: FakeRuns
    ) -> None:
        runs.verdicts = [AT_FAULT, CLEAN_RUN]
        writer = AsyncMock(side_effect=[_written(DATA_PAGE), _written(CORRECTED_PAGE, stem="v2")])
        with patch.object(svc, "_call_page_llm", writer):
            page = await svc.produce_page(_request(PageMode.CREATE, data=SHEETS_DATA))

        assert writer.await_count == 2
        again: svc.PageRequest = writer.await_args_list[1].args[0]
        assert again.mode is PageMode.REVISE
        # The writer reads the page it wrote, without the data the host put in it.
        assert svc.prompt_values(again)["current_page"] == DATA_PAGE
        assert again.instructions.startswith("un morpion d'Halloween\n\nCHECK OF THE CURRENT PAGE")
        assert "- 3 script failure(s) while its 2 control(s) were pressed." in again.instructions
        assert again.data is SHEETS_DATA
        # The corrected page is the one shown: run again, its data in it, and filed.
        corrected = CORRECTED_PAGE.replace(DATA_PLACEHOLDER, SHEETS_DATA.text)
        assert [source for source, _ in runs.calls][1] == corrected
        assert page.source == corrected
        assert page.stored is not None and page.stored.filename == "v2.html"
        assert page.run is CLEAN_RUN
        assert (page.corrected, page.found_first) == (True, AT_FAULT)

    async def test_a_correction_that_is_still_at_fault_but_less_is_kept(
        self, runs: FakeRuns
    ) -> None:
        runs.verdicts = [AT_FAULT, LESS_AT_FAULT]
        writer = AsyncMock(side_effect=[_written(DATA_PAGE), _written(CORRECTED_PAGE)])
        with patch.object(svc, "_call_page_llm", writer):
            page = await svc.produce_page(_request(PageMode.CREATE, data=SHEETS_DATA))

        assert page.run is LESS_AT_FAULT
        assert page.corrected is True
        assert writer.await_count == 2, "a page goes back to its writer once"

    async def test_a_correction_that_gains_nothing_is_not_kept(self, runs: FakeRuns) -> None:
        runs.verdicts = [AT_FAULT, AT_FAULT]
        writer = AsyncMock(side_effect=[_written(DATA_PAGE), _written(CORRECTED_PAGE)])
        with patch.object(svc, "_call_page_llm", writer):
            page = await svc.produce_page(_request(PageMode.CREATE, data=SHEETS_DATA))

        assert page.source == DATA_PAGE.replace(DATA_PLACEHOLDER, SHEETS_DATA.text)
        assert page.run is AT_FAULT
        assert (page.corrected, page.found_first) == (False, AT_FAULT)

    @pytest.mark.parametrize(
        "failure",
        [StructuredOutputTruncatedError("cut", provider="p", schema_name="PageContent"), OSError()],
    )
    async def test_a_correction_that_fails_leaves_the_first_page_shown(
        self, runs: FakeRuns, failure: Exception
    ) -> None:
        runs.verdicts = [AT_FAULT]
        writer = AsyncMock(side_effect=[_written(DATA_PAGE), failure])
        with patch.object(svc, "_call_page_llm", writer):
            page = await svc.produce_page(_request(PageMode.CREATE, data=SHEETS_DATA))

        assert page.source == DATA_PAGE.replace(DATA_PLACEHOLDER, SHEETS_DATA.text)
        assert len(runs.calls) == 1, "nothing is run that was not written"
        assert (page.run, page.corrected, page.found_first) == (AT_FAULT, False, AT_FAULT)

    async def test_a_correction_that_cannot_be_shown_leaves_the_first_page_shown(
        self, runs: FakeRuns
    ) -> None:
        # The rewrite lost its data element: nothing of it would read the data.
        runs.verdicts = [AT_FAULT]
        writer = AsyncMock(side_effect=[_written(DATA_PAGE), _written(PAGE)])
        with patch.object(svc, "_call_page_llm", writer):
            page = await svc.produce_page(_request(PageMode.CREATE, data=SHEETS_DATA))

        assert page.source == DATA_PAGE.replace(DATA_PLACEHOLDER, SHEETS_DATA.text)
        assert len(runs.calls) == 1
        assert (page.corrected, page.found_first) == (False, AT_FAULT)

    async def test_a_page_whose_run_did_not_happen_is_shown_as_written(
        self, runs: FakeRuns
    ) -> None:
        away = PageVerdict.not_run(NotRun.UNAVAILABLE)
        runs.verdicts = [away]
        writer = AsyncMock(return_value=_written())
        with patch.object(svc, "_call_page_llm", writer):
            page = await svc.produce_page(_request(PageMode.CREATE))

        writer.assert_awaited_once()
        assert page.source == PAGE
        assert page.run is away

    async def test_a_page_built_on_no_data_is_run_and_corrected_all_the_same(
        self, runs: FakeRuns
    ) -> None:
        runs.verdicts = [AT_FAULT, CLEAN_RUN]
        fixed = PAGE.replace("🎃", "🎃🎃")
        writer = AsyncMock(side_effect=[_written(), _written(fixed)])
        with patch.object(svc, "_call_page_llm", writer):
            page = await svc.produce_page(_request(PageMode.CREATE))

        assert runs.calls == [(PAGE, None), (fixed, None)]
        again: svc.PageRequest = writer.await_args_list[1].args[0]
        assert svc.prompt_values(again)["current_page"] == PAGE
        assert page.source == fixed

    async def test_data_that_is_no_dataset_holds_the_page_to_nothing(self, runs: FakeRuns) -> None:
        # A page somebody pasted keeps its own things in its data element: it is run, and
        # held to work.
        with patch.object(svc, "_call_page_llm", AsyncMock(return_value=_written(DATA_PAGE))):
            await svc.produce_page(_request(PageMode.CREATE, data=PAGE_DATA))

        assert [data for _, data in runs.calls] == [None]

    @pytest.mark.parametrize(
        ("verdicts", "outcome"),
        [
            ([CLEAN_RUN], "clean"),
            ([AT_FAULT, CLEAN_RUN], "corrected"),
            ([AT_FAULT, LESS_AT_FAULT], "improved"),
            ([AT_FAULT, AT_FAULT], "kept_first"),
            ([PageVerdict.not_run(NotRun.DISABLED)], "not_run"),
        ],
    )
    async def test_what_became_of_a_written_page_is_counted(
        self, runs: FakeRuns, verdicts: list[PageVerdict], outcome: str
    ) -> None:
        runs.verdicts = list(verdicts)
        before = _counted("interactive_page_runs_total", outcome=outcome)
        faults = _counted("interactive_page_run_defects_total", defect="press_fault")
        writer = AsyncMock(side_effect=[_written(DATA_PAGE), _written(CORRECTED_PAGE)])
        with patch.object(svc, "_call_page_llm", writer):
            await svc.produce_page(_request(PageMode.CREATE, data=SHEETS_DATA))

        assert _counted("interactive_page_runs_total", outcome=outcome) == before + 1
        # A fault is counted where the first run finds it, once, whatever comes after.
        found = 1 if verdicts[0] is AT_FAULT else 0
        assert (
            _counted("interactive_page_run_defects_total", defect="press_fault") == faults + found
        )

    def test_every_outcome_a_page_may_have_is_one_the_counter_names(self) -> None:
        assert {outcome.value for outcome in svc.PageOutcome} == {
            "clean",
            "corrected",
            "improved",
            "kept_first",
            "not_run",
        }

    @pytest.mark.parametrize("mode", [PageMode.SHOW, PageMode.CODE])
    async def test_a_page_nobody_wrote_just_now_is_not_run(
        self, runs: FakeRuns, mode: PageMode
    ) -> None:
        page = await svc.produce_page(_request(mode, base=PageSource(html=PAGE, title="Morpion")))

        assert runs.calls == []
        assert page.run is None


class TestWriterCall:
    async def test_the_door_receives_the_owner_the_slot_and_the_node(self) -> None:
        door = AsyncMock(return_value=_written())
        request = _request(PageMode.CREATE)
        with (
            patch.object(svc, "get_structured_output_with_retry", door),
            patch.object(svc, "get_llm", return_value=object()) as get_llm,
        ):
            await svc._call_page_llm(request)
        get_llm.assert_called_once_with("interactive_page")
        kwargs = door.await_args.kwargs if door.await_args else {}
        assert kwargs["user_id"] == request.user_id
        assert kwargs["schema"] is PageContent
        assert kwargs["node_name"] == "interactive_page"

    def test_a_page_reads_its_own_slot_never_a_document_s(self) -> None:
        """Tuning one must not move the other: that is why the slot exists."""
        rows = {
            "interactive_page": {"max_tokens": 1000},
            "document_generation": {"max_tokens": 9000},
        }
        with patch(
            "src.domains.llm_config.cache.LLMConfigOverrideCache.get_override",
            side_effect=rows.get,
        ):
            assert svc._slot_budget_bytes() == int(1000 * INTERACTIVE_PAGE_BYTES_PER_OUTPUT_TOKEN)

    async def test_the_static_part_is_the_system_message(self) -> None:
        door = AsyncMock(return_value=_written())
        with (
            patch.object(svc, "get_structured_output_with_retry", door),
            patch.object(svc, "get_llm", return_value=object()),
        ):
            await svc._call_page_llm(_request(PageMode.CREATE, instructions="UNIQUE_REQUEST"))
        system, human = door.await_args.kwargs["messages"] if door.await_args else ([], [])
        assert "UNIQUE_REQUEST" not in system.content
        assert "UNIQUE_REQUEST" in human.content


class TestPromptValues:
    def _rendered(self, request: svc.PageRequest) -> str:
        return svc.load_page_prompt().format(**svc.prompt_values(request))

    def test_every_placeholder_is_produced_and_the_marker_is_there(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(app_settings, "interactive_page_map_providers", [])
        rendered = self._rendered(_request(PageMode.CREATE))
        assert DYNAMIC_CONTEXT_MARKER in rendered
        static = rendered.split(DYNAMIC_CONTEXT_MARKER)[0]
        # The three tile tokens are told to the writer as they are written in a pattern.
        assert set(re.findall(r"\{[^}]*\}", static)) <= {"{z}", "{x}", "{y}"}

    def test_the_writer_reads_the_sources_the_policy_allows(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """What the frame's policy ENFORCES, the prompt PUBLISHES, from one setting."""
        first, second = list(MAP_TILE_PROVIDERS)[:2]
        monkeypatch.setattr(app_settings, "interactive_page_map_providers", [first, second])
        sources = str(svc.prompt_values(_request(PageMode.CREATE))["map_tile_sources"])
        lines = sources.splitlines()
        assert len(lines) == 2
        for line, key in zip(lines, (first, second), strict=True):
            provider = MAP_TILE_PROVIDERS[key]
            assert provider.label in line
            assert provider.url_template in line
            assert provider.credit in line
            assert str(provider.max_zoom) in line
        prefix = page_frame("").document
        for key in (first, second):
            assert MAP_TILE_PROVIDERS[key].origin in prefix

    def test_a_deployment_that_allows_no_source_says_so_to_the_writer(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A writer told nothing would write tiles nobody loads."""
        monkeypatch.setattr(app_settings, "interactive_page_map_providers", [])
        sources = str(svc.prompt_values(_request(PageMode.CREATE))["map_tile_sources"])
        assert "http" not in sources
        assert "none" in sources

    def test_the_map_rules_sit_in_the_static_part(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Invariant for a deployment: they belong before the marker, beside the frame's rules."""
        (first,) = list(MAP_TILE_PROVIDERS)[:1]
        monkeypatch.setattr(app_settings, "interactive_page_map_providers", [first])
        static = self._rendered(_request(PageMode.CREATE)).split(DYNAMIC_CONTEXT_MARKER)[0]
        assert MAP_TILE_PROVIDERS[first].url_template in static
        assert "iframe" in static

    def test_writes_in_the_language_of_the_person(self) -> None:
        assert "French" in self._rendered(_request(PageMode.CREATE, language="fr"))

    def test_a_revision_shows_the_current_page_and_a_new_page_shows_none(self) -> None:
        base = PageSource(html="<p>CURRENT_PAGE_BODY</p>", title="")
        assert "CURRENT_PAGE_BODY" in self._rendered(_request(PageMode.REVISE, base=base))
        assert svc.prompt_values(_request(PageMode.CREATE))["current_page"] == ""

    def test_braces_of_a_page_survive_the_rendering(self) -> None:
        base = PageSource(html="<style>a{color:red}</style>", title="")
        assert "a{color:red}" in self._rendered(_request(PageMode.REVISE, base=base))

    def test_the_source_data_is_bounded(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(app_settings, "document_generation_max_source_chars", 1000)
        values = svc.prompt_values(_request(PageMode.CREATE, source_data="x" * 5000))
        assert len(str(values["source_data"])) == 1000

    def test_the_published_ceiling_is_the_setting_when_the_slot_allows_more(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(app_settings, "interactive_page_max_bytes", 100 * 1024)
        with patch.object(svc, "_slot_budget_bytes", return_value=10**9):
            assert svc.prompt_values(_request(PageMode.CREATE))["max_page_kb"] == 100

    def test_the_published_ceiling_follows_a_small_slot(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(app_settings, "interactive_page_max_bytes", 100 * 1024)
        with patch.object(svc, "_slot_budget_bytes", return_value=20 * 1024):
            assert svc.prompt_values(_request(PageMode.CREATE))["max_page_kb"] == 20
