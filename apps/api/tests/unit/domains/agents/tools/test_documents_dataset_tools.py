"""The tool that transcribes documents into a dataset: what it hands back, and what it says.

The transcription itself is the service's (its own tests hold it); here the service, the
reading of the documents asked and the store are doubles, and the tool is held to what it
does with them: the dataset it keeps, the view it returns, the documents it left and why,
the time it allows, and every refusal.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from contextlib import ExitStack
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID, uuid4

import pytest

from src.core.config import settings
from src.core.constants import DOCUMENT_EXTRACTION_LLM_TYPE, LLM_RUN_BOUND_MARGIN_SECONDS
from src.core.exceptions import UsageLimitExceededError
from src.core.llm_config_helper import llm_call_timeout_seconds
from src.domains.agents.documents.dataset_manifest import (
    EXTRACT_DOCUMENTS_DESCRIPTION,
    extract_documents_data_catalogue_manifest,
)
from src.domains.agents.orchestration.step_timeouts import compute_step_timeout
from src.domains.agents.tools import asked_documents
from src.domains.agents.tools import documents_dataset_tools as tools
from src.domains.agents.tools.asked_documents import AskedDocuments
from src.domains.agents.tools.common import ToolErrorCode
from src.domains.agents.tools.dataset_reading import (
    OF_THE_ASKED,
    carried_bytes,
    left_by_the_check,
)
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.rag_spaces.datasets.control import Check, Remark, Transcript
from src.domains.rag_spaces.datasets.dataset import Dataset, document_data
from src.domains.rag_spaces.datasets.material import artefact_data
from src.domains.rag_spaces.datasets.record_type import FieldSpec, RecordType, UnusableRecordType
from src.domains.rag_spaces.datasets.transcription import Source, Transcription, Untranscribed
from src.domains.rag_spaces.document_text import DocumentText, DocumentTextRefusal
from src.infrastructure.llm.structured_output import StructuredOutputError

pytestmark = pytest.mark.unit

SHEET_TYPE = RecordType(
    record_is="one discipline of one evaluation sheet",
    document_fields=[FieldSpec(name="member", meaning="whom the sheet is about")],
    record_fields=[
        FieldSpec(name="discipline", meaning="the discipline"),
        FieldSpec(name="score", meaning="the score, as written"),
    ],
)
PURPOSE = "Every score of every sheet"
REFERENCE = "ds_0123456789ab"


def _text(member: str) -> DocumentText:
    return DocumentText(
        document_id=str(uuid4()),
        filename=f"{member}.pdf",
        space_name="Club",
        text=f"Fiche {member}",
    )


def _transcribed(
    source: Source,
    scores: Sequence[str],
    *,
    kept: tuple[str, ...] = (),
    unwritten: tuple[str, ...] = (),
) -> Transcription:
    return Transcription(
        source,
        transcript=Transcript(
            document={"member": source.filename.removesuffix(".pdf")},
            records=[{"discipline": "Nage libre", "score": score} for score in scores],
            remarks=[Remark(about="the committee", text="Bon trimestre.")],
        ),
        check=Check(
            checked=len(scores) + len(kept),
            figure_lines=len(scores) + len(kept),
            figure_lines_held=len(scores),
            missing=tuple(range(len(kept))),
            unwritten=unwritten,
        ),
        kept=kept,
    )


class _Bench:
    """The tool with its doors doubled: what it was asked, what it kept."""

    def __init__(self) -> None:
        self.user_id = uuid4()
        self.kept: dict[tuple[UUID, str], Dataset] = {}
        self.asked = AsyncMock()
        self.decide = AsyncMock(return_value=SHEET_TYPE)
        self.transcribe = AsyncMock()
        self.runtime = MagicMock()

    def documents(self, *read: DocumentText, refused: dict[str, Any] | None = None) -> None:
        self.asked.return_value = AskedDocuments(
            user_id=str(self.user_id), read=list(read), refused=refused or {}
        )

    def transcribes(self, *scores: Sequence[str] | Untranscribed) -> None:
        """Each document, in order: its scores, or why it was left."""

        async def answer(sources: Sequence[Source], *_: Any, **__: Any) -> list[Transcription]:
            return [
                (
                    Transcription(source, left=given)
                    if isinstance(given, Untranscribed)
                    else _transcribed(source, given)
                )
                for source, given in zip(sources, scores, strict=True)
            ]

        self.transcribe.side_effect = answer

    async def keep(self, user_id: UUID, dataset: Dataset) -> None:
        self.kept[(user_id, dataset.reference)] = dataset

    async def read(self, user_id: UUID, reference: str) -> Dataset | None:
        return self.kept.get((user_id, reference))

    async def call(self, **arguments: Any) -> UnifiedToolOutput:
        given = {"document_ids": ["a"], "purpose": PURPOSE, **arguments}
        with ExitStack() as stack:
            for name, double in (
                ("asked_documents", self.asked),
                ("decide_record_type", self.decide),
                ("transcribe_documents", self.transcribe),
                ("keep_dataset", self.keep),
                ("read_dataset", self.read),
            ):
                stack.enter_context(patch.object(tools, name, double))
            stack.enter_context(patch.object(tools, "new_reference", return_value=REFERENCE))
            return await tools.extract_documents_data_tool.coroutine(runtime=self.runtime, **given)


@pytest.fixture
def bench() -> _Bench:
    return _Bench()


async def test_a_small_set_comes_back_whole_and_is_kept_under_its_reference(bench: _Bench) -> None:
    camille, noe = _text("Camille"), _text("Noé")
    bench.documents(camille, noe)
    bench.transcribes(["16,28", "14,72"], ["12,5"])

    output = await bench.call(document_ids=[camille.document_id, noe.document_id])

    assert output.success
    data = output.structured_data
    assert data["dataset"] == REFERENCE and data["shown"] == "all"
    assert data["record_is"] == SHEET_TYPE.record_is
    assert [field["name"] for field in data["record_fields"]] == ["discipline", "score"]
    assert [field["name"] for field in data["document_fields"]] == ["member"]
    first, second = data["documents"]
    assert (first["document_id"], first["filename"], first["space"]) == (
        camille.document_id,
        "Camille.pdf",
        "Club",
    )
    assert first["document"] == {"member": "Camille"}
    assert [record["score"] for record in first["records"]] == ["16,28", "14,72"]
    assert first["remarks"] == [{"about": "the committee", "text": "Bon trimestre."}]
    assert (first["record_count"], second["record_count"]) == (2, 1)
    assert (data["document_count"], data["record_count"], data["remark_count"]) == (2, 3, 2)
    assert data["truncated"] is False and "not_transcribed" not in data
    # What an artefact will read is the whole dataset, under the account that asked.
    kept = bench.kept[(bench.user_id, REFERENCE)]
    assert kept.purpose == PURPOSE and kept.record_type == SHEET_TYPE
    assert [document.filename for document in kept.documents] == ["Camille.pdf", "Noé.pdf"]
    assert "2 document(s)" in output.message


async def test_a_large_set_comes_back_as_counts_and_a_sample_and_is_kept_whole(
    bench: _Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    camille, noe = _text("Camille"), _text("Noé")
    bench.documents(camille, noe)
    scores = [f"{number},5" for number in range(40)]
    bench.transcribes(scores, scores)
    monkeypatch.setattr(settings, "rag_dataset_inline_chars", 300)

    output = await bench.call()

    data = output.structured_data
    assert data["shown"] == "sample"
    # Every document is still named with its counts; its records are not in the result.
    assert [document["record_count"] for document in data["documents"]] == [40, 40]
    assert all("records" not in document for document in data["documents"])
    assert data["sample"]["filename"] == "Camille.pdf"
    assert 0 < len(data["sample"]["records"]) < 40
    assert data["sample"]["records"][0] == {"discipline": "Nage libre", "score": "0,5"}
    # The view is a view: the result is a fraction of the dataset, which is kept whole.
    kept = bench.kept[(bench.user_id, REFERENCE)]
    assert kept.record_count == 80
    assert len(json.dumps(data)) < len(json.dumps(kept.payload())) / 2
    assert data["truncated"] is False


async def test_the_result_says_what_the_data_weighs_where_a_page_carries_it(bench: _Bench) -> None:
    bench.documents(_text("Camille"), _text("Noé"))
    bench.transcribes(["16,28", "<15"], ["12,5"])

    output = await bench.call()

    # The bound of a page's data is published to whoever asks for the page: the figure it
    # is compared with is published here, by the same count.
    carried = artefact_data(bench.kept[(bench.user_id, REFERENCE)])
    assert output.structured_data["data_bytes"] == carried_bytes(carried)


async def test_small_is_one_notion_for_the_result_and_for_the_writer_of_an_artefact(
    bench: _Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    bench.documents(_text("Camille"))
    bench.transcribes(["16,28", "14,72"])
    await bench.call()
    size = len(
        json.dumps(artefact_data(bench.kept[(bench.user_id, REFERENCE)]), ensure_ascii=False)
    )

    monkeypatch.setattr(settings, "rag_dataset_inline_chars", size)
    whole = await bench.call()
    monkeypatch.setattr(settings, "rag_dataset_inline_chars", size - 1)
    sampled = await bench.call()

    assert (whole.structured_data["shown"], sampled.structured_data["shown"]) == ("all", "sample")


async def test_the_manifest_declares_every_field_a_result_returns(
    bench: _Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    declared = {output.path for output in extract_documents_data_catalogue_manifest.outputs}
    camille, gone = _text("Camille"), str(uuid4())
    bench.documents(camille, refused={gone: DocumentTextRefusal.NOT_FOUND})

    async def answer(sources: Sequence[Source], *_: Any, **__: Any) -> list[Transcription]:
        lacking = {"kept": ("Dos | 14,72",), "unwritten": ("12,4",)}
        return [_transcribed(sources[0], ["16,28", "14,72"], **lacking)]

    bench.transcribe.side_effect = answer

    whole = await bench.call(document_ids=[camille.document_id, gone])
    monkeypatch.setattr(settings, "rag_dataset_inline_chars", 10)
    sampled = await bench.call(document_ids=[camille.document_id, gone])

    for result in (whole, sampled):
        data = result.structured_data
        assert set(data) <= declared, sorted(set(data) - declared)
        for document in data["documents"]:
            fields = {f"documents[].{name}" for name in document}
            assert fields <= declared, sorted(fields - declared)
        for listed in ("not_transcribed", "unresolved_in", "unwritten_in"):
            (left,) = data[listed]
            assert {f"{listed}[].{name}" for name in left} <= declared, listed
    # A planner reads the manifest, the loop the schema: what a result returns is told to both.
    assert {"sample", "data_bytes", "dataset"} <= declared


def test_the_tool_says_what_its_dataset_is_for() -> None:
    # A dataset nobody reads would have a model copy its figures by hand again.
    assert "source_dataset" in EXTRACT_DOCUMENTS_DESCRIPTION
    assert "generate_interactive_page" in EXTRACT_DOCUMENTS_DESCRIPTION
    assert "generate_document" in EXTRACT_DOCUMENTS_DESCRIPTION


async def test_documents_left_are_named_with_why_and_how_to_go_on(bench: _Bench) -> None:
    camille, noe, lou = _text("Camille"), _text("Noé"), _text("Lou")
    gone = str(uuid4())
    bench.documents(camille, noe, lou, refused={gone: DocumentTextRefusal.NOT_FOUND})
    bench.transcribes(["16,28"], Untranscribed.OUT_OF_TIME, Untranscribed.REFUSED)

    output = await bench.call()

    data = output.structured_data
    assert output.success and data["truncated"] is True
    assert [document["filename"] for document in data["documents"]] == ["Camille.pdf"]
    assert data["not_transcribed"] == [
        {"document_id": gone, "reason": "not_found"},
        {"document_id": noe.document_id, "reason": "out_of_time"},
        {"document_id": lou.document_id, "reason": "refused"},
    ]
    # The dataset kept holds what was transcribed; the message says how to add the rest.
    assert len(bench.kept[(bench.user_id, REFERENCE)].documents) == 1
    assert "their document_ids and this dataset" in output.message


async def test_the_reference_is_data_and_never_a_word_of_the_result(bench: _Bench) -> None:
    # Said in the tool's words, a real answer (2026-12-25) gave it to the person:
    # « la page s'appuie sur le jeu de données ds_… », which means nothing to them.
    bench.documents(_text("Camille"), _text("Noé"))
    bench.transcribes(["16,28"], Untranscribed.OUT_OF_TIME)

    output = await bench.call()

    assert output.structured_data["dataset"] == REFERENCE
    assert REFERENCE not in output.message


async def test_a_line_no_record_holds_is_kept_quoted_and_said_of_its_document(
    bench: _Bench,
) -> None:
    bench.documents(_text("Camille"), _text("Noé"))

    async def answer(sources: Sequence[Source], *_: Any, **__: Any) -> list[Transcription]:
        return [
            _transcribed(sources[0], ["16,28"], kept=("Dos | 14,72", "Brasse | 9,1")),
            _transcribed(sources[1], ["14,5"]),
        ]

    bench.transcribe.side_effect = answer

    output = await bench.call()

    lacking, whole = output.structured_data["documents"]
    assert (lacking["lines_checked"], lacking["lines_held"], lacking["unresolved"]) == (3, 1, 2)
    assert (whole["unresolved"], whole["unwritten"]) == (0, 0)
    data = output.structured_data
    assert (data["unresolved_lines"], data["unresolved_documents"]) == (2, 1)
    # Counted alone, three such lines (2026-12-25) sent a turn reading twelve whole
    # documents again to find which, in vain, and its answer owned to not knowing.
    assert data["unresolved_in"] == [
        {"file": "Camille.pdf", "lines": 2, "quoted": ["Dos | 14,72", "Brasse | 9,1"]}
    ]
    # Only the list that says something is pointed at.
    assert "unresolved_in (lines not transcribed whole" in output.message
    assert "unwritten_in" not in output.message
    assert OF_THE_ASKED in output.message
    # The data has them, as the document writes them: nothing of it is lost.
    assert lacking["remarks"][-2:] == [
        {"about": "", "text": "Dos | 14,72"},
        {"about": "", "text": "Brasse | 9,1"},
    ]
    assert (lacking["remark_count"], data["remark_count"]) == (3, 4)


async def test_a_dataset_with_no_gap_speaks_of_none(bench: _Bench) -> None:
    bench.documents(_text("Camille"))
    bench.transcribes(["16,28"])

    output = await bench.call()

    assert output.success and output.structured_data["unresolved_lines"] == 0
    assert OF_THE_ASKED not in output.message
    assert "unresolved_in" not in output.message
    assert "unwritten_in" not in output.message


@pytest.mark.parametrize("kept", [(), ("Dos | 14,72",)])
async def test_what_the_check_left_of_a_set_is_told_by_document_never_as_a_total(
    bench: _Bench, kept: tuple[str, ...]
) -> None:
    """A set holds documents the request is not about, and a total names none of them.

    Told of « 4 line(s) of 2 of them », an answer about three statements said the four
    lines were the statements': two invoices had left them (a real turn, 2026-12-25).
    """
    bench.documents(_text("Camille"), _text("Noé"))

    async def answer(sources: Sequence[Source], *_: Any, **__: Any) -> list[Transcription]:
        return [
            _transcribed(sources[0], ["16,28"], kept=kept),
            _transcribed(sources[1], ["14,5"], unwritten=("12,4",)),
        ]

    bench.transcribe.side_effect = answer

    output = await bench.call()

    assert ("unresolved_in" in output.message) is bool(kept)
    assert "unwritten_in (values the document does not write as transcribed)" in (output.message)
    assert "line(s)" not in output.message and "value(s)" not in output.message
    # One rule for the two findings, after both.
    assert output.message.count(OF_THE_ASKED) == 1
    assert output.message.index("unwritten_in") < output.message.index(OF_THE_ASKED)
    # The facts are those an artefact built on it will give, by the same function.
    left = left_by_the_check(bench.kept[(bench.user_id, REFERENCE)].documents)
    assert left.items() <= output.structured_data.items()


@pytest.mark.parametrize(
    ("left", "code"),
    [
        (Untranscribed.USAGE_LIMIT, ToolErrorCode.RATE_LIMIT_EXCEEDED),
        (Untranscribed.OUT_OF_TIME, ToolErrorCode.TIMEOUT),
        (Untranscribed.FAILED, ToolErrorCode.EXTERNAL_API_ERROR),
        (Untranscribed.REFUSED, ToolErrorCode.EXTERNAL_API_ERROR),
        (Untranscribed.EMPTY, ToolErrorCode.EMPTY_RESULT),
        (Untranscribed.TOO_LONG, ToolErrorCode.CONSTRAINT_VIOLATION),
    ],
)
async def test_a_call_that_transcribed_nothing_fails_by_why(
    bench: _Bench, left: Untranscribed, code: ToolErrorCode
) -> None:
    bench.documents(_text("Camille"), _text("Noé"))
    bench.transcribes(left, left)

    output = await bench.call()

    assert not output.success and output.error_code == code.value
    assert bench.kept == {}


def test_every_reason_a_document_is_left_for_has_its_code_and_its_words() -> None:
    assert set(tools._NOTHING_CODES) == set(Untranscribed) == set(tools._NOTHING_SAID)


async def test_a_call_left_for_several_reasons_fails_on_the_one_that_decides_what_to_do(
    bench: _Bench,
) -> None:
    bench.documents(_text("Camille"), _text("Noé"), _text("Lou"))
    bench.transcribes(Untranscribed.FAILED, Untranscribed.USAGE_LIMIT, Untranscribed.FAILED)

    output = await bench.call()

    # A spending ceiling is why a new call would fail too: it is the code, and each
    # reason is said with its count.
    assert output.error_code == ToolErrorCode.RATE_LIMIT_EXCEEDED.value
    assert "1 document(s): a spending ceiling" in output.message
    assert "2 document(s): the model call failed" in output.message


async def test_no_document_read_is_said_in_the_tool_s_own_word(bench: _Bench) -> None:
    config = SimpleNamespace(user_id=str(bench.user_id))
    refused = AsyncMock(return_value=[DocumentTextRefusal.NOT_READY])
    with (
        patch.object(asked_documents, "validate_runtime_config", return_value=config),
        patch.object(asked_documents, "read_documents_text", refused),
    ):
        output = await tools.extract_documents_data_tool.coroutine(
            document_ids=[str(uuid4())], purpose=PURPOSE, runtime=bench.runtime
        )

    assert not output.success and output.error_code == ToolErrorCode.NOT_FOUND.value
    assert output.message.startswith("No document was transcribed: 1 document(s) asked")


async def test_documents_are_added_to_a_dataset_in_its_own_record_type(bench: _Bench) -> None:
    camille, noe = _text("Camille"), _text("Noé")
    earlier = Dataset(
        reference=REFERENCE,
        purpose="The purpose the dataset was made for",
        record_type=SHEET_TYPE,
        documents=(
            document_data(
                _transcribed(Source(camille.document_id, "Camille.pdf", "Club", ""), ["16,28"])
            ),
        ),
    )
    bench.kept[(bench.user_id, REFERENCE)] = earlier
    bench.documents(noe)
    bench.transcribes(["12,5"])

    output = await bench.call(dataset=f" {REFERENCE} ", purpose="another purpose")

    # No second record type: the dataset's own, and the purpose it was made for.
    bench.decide.assert_not_awaited()
    _, record_type, purpose = bench.transcribe.await_args.args
    assert (record_type, purpose) == (SHEET_TYPE, earlier.purpose)
    data = output.structured_data
    assert data["dataset"] == REFERENCE
    assert [document["filename"] for document in data["documents"]] == ["Camille.pdf", "Noé.pdf"]
    assert len(bench.kept[(bench.user_id, REFERENCE)].documents) == 2


async def test_a_reference_that_names_no_dataset_is_refused_before_any_model_is_asked(
    bench: _Bench,
) -> None:
    bench.documents(_text("Camille"))

    output = await bench.call(dataset="ds_ffffffffffff")

    assert not output.success and output.error_code == ToolErrorCode.NOT_FOUND.value
    bench.decide.assert_not_awaited()
    bench.transcribe.assert_not_awaited()
    assert bench.kept == {}


async def test_a_purpose_is_required(bench: _Bench) -> None:
    output = await bench.call(purpose="  ")

    assert not output.success
    assert output.error_code == ToolErrorCode.MISSING_REQUIRED_PARAM.value
    bench.asked.assert_not_awaited()


async def test_documents_with_no_text_are_said_empty_and_no_model_is_asked(bench: _Bench) -> None:
    blank = DocumentText(
        document_id=str(uuid4()), filename="scan.pdf", space_name="Club", text=" \n"
    )
    bench.documents(blank, blank)

    output = await bench.call()

    # No record type is decided on documents that say nothing.
    assert not output.success and output.error_code == ToolErrorCode.EMPTY_RESULT.value
    bench.decide.assert_not_awaited()
    bench.transcribe.assert_not_awaited()


async def test_a_document_too_long_is_named_with_what_to_do_instead(bench: _Bench) -> None:
    camille, register = _text("Camille"), _text("Registre")
    bench.documents(camille, register)
    bench.transcribes(["16,28"], Untranscribed.TOO_LONG)

    output = await bench.call()

    assert output.structured_data["not_transcribed"] == [
        {"document_id": register.document_id, "reason": "too_long"}
    ]
    # Calling again would not transcribe it: the message says how such a document is read.
    assert "read_user_document_tool" in output.message


async def test_what_the_reading_of_the_documents_refuses_is_returned_as_it_is(
    bench: _Bench,
) -> None:
    refusal = UnifiedToolOutput.failure(message="No document was transcribed: …", error_code="X")
    bench.asked.return_value = refusal

    assert await bench.call() is refusal
    assert bench.asked.await_args.kwargs == {"done": "transcribed"}
    bench.decide.assert_not_awaited()


@pytest.mark.parametrize(
    ("failure", "code"),
    [
        (
            UsageLimitExceededError(limit_name="tokens", reason="over"),
            ToolErrorCode.RATE_LIMIT_EXCEEDED,
        ),
        (UnusableRecordType("no record field"), ToolErrorCode.INVALID_RESPONSE_FORMAT),
        (
            StructuredOutputError("cut", provider="p", schema_name="RecordType"),
            ToolErrorCode.EXTERNAL_API_ERROR,
        ),
    ],
)
async def test_a_record_type_that_could_not_be_decided_transcribes_nothing(
    bench: _Bench, failure: Exception, code: ToolErrorCode
) -> None:
    bench.documents(_text("Camille"))
    bench.decide.side_effect = failure

    output = await bench.call()

    assert not output.success and output.error_code == code.value
    bench.transcribe.assert_not_awaited()
    assert bench.kept == {}


async def test_the_transcription_is_given_the_account_the_turn_s_config_and_its_time(
    bench: _Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    camille = _text("Camille")
    bench.documents(camille)
    bench.transcribes(["16,28"])
    monkeypatch.setattr(tools.time, "monotonic", lambda: 1_000.0)

    await bench.call()

    (sources, _, purpose), given = bench.transcribe.await_args
    assert [(s.document_id, s.filename, s.space_name, s.text) for s in sources] == [
        (camille.document_id, "Camille.pdf", "Club", "Fiche Camille")
    ]
    assert purpose == PURPOSE
    assert given["user_id"] == bench.user_id and given["config"] is bench.runtime.config
    # No call is started that could not end before the step's bound: one whole call of
    # the slot, and the margin of the work around it, are kept in hand.
    bound = compute_step_timeout(tools.TOOL_NAME, None)
    call = llm_call_timeout_seconds(DOCUMENT_EXTRACTION_LLM_TYPE)
    assert given["launch_until"] == 1_000.0 + bound - LLM_RUN_BOUND_MARGIN_SECONDS - call
    assert given["launch_until"] > 1_000.0
    # The record type was decided on the documents read, for the same account.
    assert bench.decide.await_args.args == (PURPOSE, ["Fiche Camille"])
    assert bench.decide.await_args.kwargs["user_id"] == bench.user_id


def test_the_step_of_the_tool_waits_two_calls_of_its_slot_or_its_own_budget(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lifted = 2 * llm_call_timeout_seconds(DOCUMENT_EXTRACTION_LLM_TYPE)
    lifted += LLM_RUN_BOUND_MARGIN_SECONDS

    # A budget below what the slot's two calls may take yields to them: the record type,
    # then a transcription, each whole.
    monkeypatch.setattr(settings, "rag_dataset_tool_timeout_seconds", lifted / 2)
    assert compute_step_timeout(tools.TOOL_NAME, None) == lifted

    # A budget above them is what the step waits; the planner neither shortens it nor
    # lengthens it.
    monkeypatch.setattr(settings, "rag_dataset_tool_timeout_seconds", lifted * 3)
    assert compute_step_timeout(tools.TOOL_NAME, None) == lifted * 3
    assert compute_step_timeout(tools.TOOL_NAME, 5.0) == lifted * 3
    assert compute_step_timeout(tools.TOOL_NAME, lifted * 30) == lifted * 3
