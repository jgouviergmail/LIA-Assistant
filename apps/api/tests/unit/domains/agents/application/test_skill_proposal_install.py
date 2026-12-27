"""A skill proposed in the chat, installed on the person's confirmation (ADR-327, 2026-12-24).

The proposal's own card installs it at a click. Where no card is drawn the same
install is an application action: prepared from the pending proposal, confirmed
like any other, bound to the package the confirmation described. These tests
pin that contract on doubles of the cache and of the import pipeline — the
proposal's own door (``proposal_service.install``) is the real one; the real
PostgreSQL, Redis, files and effect gate are in
``tests/integration/domains/skills/test_proposal_install_from_chat.py``.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID

import pytest
from prometheus_client import REGISTRY
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.exceptions import AuthorizationError, BaseAPIException
from src.core.i18n import Language, language_scope
from src.core.i18n_application_cards import APPLICATION_CARD_TITLES
from src.core.i18n_draft_refusals import WORDED_REFUSAL_CODES
from src.domains.agents.application import skill_proposal_install_editing, skill_proposal_read
from src.domains.agents.application.availability import application_access_error_code
from src.domains.agents.application.command_service import CommandRejected
from src.domains.agents.application.confirmation_policy import requires_confirmation
from src.domains.agents.application.draft_models import ApplicationActionDraftContent
from src.domains.agents.application.management_editors import MANAGEMENT_EDITORS
from src.domains.agents.application.management_rendering import MANAGEMENT_CANONICAL
from src.domains.agents.application.operation_spec import OperationKind
from src.domains.agents.application.outcomes import (
    ApplicationExecutionOutcome,
    ApplicationPhase,
)
from src.domains.agents.application.prompts import build_application_edit_prompt
from src.domains.agents.application.registry import APPLICATION_OPERATIONS
from src.domains.agents.application.skill_proposal_install import (
    ALREADY_INSTALLED,
    PROPOSAL_COMMAND_CODES,
    execute_skill_proposal_install,
    install_draft,
    prepare_skill_proposal_install,
)
from src.domains.agents.application.skill_proposal_install_editing import (
    rebuild_skill_proposal_install,
)
from src.domains.agents.application.skill_proposal_install_manifest import (
    SKILL_PROPOSAL_INSTALL_MANIFEST,
)
from src.domains.agents.application.skill_proposal_install_schemas import (
    SkillProposalInstallInput,
    SkillProposalInstallPatch,
    SkillProposalInstallSnapshot,
    canonical_skill_proposal_install,
)
from src.domains.agents.application.skill_proposal_install_spec import (
    SKILL_PROPOSAL_INSTALL_OPERATION,
)
from src.domains.agents.application.state_changes import changed_resources
from src.domains.agents.display.icons import Icons
from src.domains.agents.drafts.card_spec import Row
from src.domains.agents.drafts.models import DraftAction
from src.domains.agents.drafts.result_renderer import ResultSpec, describe_execution_result
from src.domains.agents.services.draft_execution_result import DraftExecutionResult
from src.domains.agents.tools.application_skill_tools import install_lia_skill_proposal_tool
from src.domains.feature_switches.registry import PlatformCapability
from src.domains.shared import action_sink
from src.domains.skills import proposal_service
from src.domains.skills.import_commit import SkillImportCompletionUnknown
from src.domains.skills.proposal_errors import (
    BUSY,
    COMPLETION_UNKNOWN,
    DISABLED,
    INVALID,
    NAME_TAKEN,
    NOT_FOUND,
    QUOTA_REACHED,
    STALE,
    STATUSES,
    UNAVAILABLE,
)
from src.domains.skills.proposals import (
    ProposalChanges,
    ProposalStore,
    SkillProposal,
    package_fingerprint,
    proposal_key,
)
from src.domains.users.preference_cas import PreferenceWriteReceipt
from tests.unit.domains.agents.application.cards.drafts import prepared
from tests.unit.domains.agents.application.cards.reading import (
    LANGUAGES,
    card,
    facts,
    head,
    html,
    speaks_its_language,
    warned,
)
from tests.unit.domains.skills.test_proposal_listing import _proposal
from tests.unit.domains.skills.test_proposal_service import (
    FakeRecorder,
    FakeRedis,
    _Db,
    _installed_skill,
)

pytestmark = pytest.mark.unit

OWNER = UUID("11111111-1111-1111-1111-111111111111")
STRANGER = UUID("22222222-2222-2222-2222-222222222222")
SKILL_ID = UUID("44444444-4444-4444-4444-444444444444")
PROPOSAL_ID = "a" * 32
MANIFEST = "---\nname: notes\n---\nsecret"
FILES = {"references/r.md": "é", "SKILL.md": MANIFEST}
OPERATION = "skill_proposal.install"
PUZZLE = "\N{JIGSAW PUZZLE PIECE}"
REPLACED_WHOLE = "Elle est remplacée entièrement, ressources comprises."
FILES_ON_ITS_CARD = (
    "Le contenu de ses fichiers se lit sur sa carte de proposition, dans le chat de l’application."
)


class RecordingRedis(FakeRedis):
    """The proposal's cache, saying when it is asked."""

    def __init__(self, events: list[str]) -> None:
        super().__init__()
        self.events = events

    async def get(self, key: str) -> str | None:
        self.events.append("cache")
        return await super().get(key)


class FakeImporter:
    """The import pipeline as the proposal's door drives it: its checks, its hooks, its commit."""

    def __init__(self) -> None:
        #: The caller's session the pipeline runs on; the door ends it on a refused attempt.
        self.db = MagicMock(spec=AsyncSession)
        self.attempts = 0
        self.imported: list[dict[str, str]] = []
        #: Raised by the checks, before anything is attempted.
        self.refused: BaseException | None = None
        #: Raised once the swap is allowed, in place of the commit.
        self.failure: BaseException | None = None
        #: Raised once the commit has been said to the caller.
        self.after_commit: BaseException | None = None
        #: What happens while the package is staged, between the two last checks.
        self.meanwhile: Callable[[], None] | None = None

    async def validate_files(self, files: dict[str, str], *, owner_id: UUID) -> dict[str, Any]:
        if self.refused is not None:
            raise self.refused
        return {"name": "notes", "description": "What notes does."}

    async def import_files(
        self,
        files: dict[str, str],
        *,
        owner_id: UUID,
        before_swap: Callable[[AsyncSession], Awaitable[None]],
        before_commit: Callable[[AsyncSession], Awaitable[None]],
        after_commit: Callable[[Any], None],
    ) -> dict[str, Any]:
        self.attempts += 1
        await before_swap(MagicMock(spec=AsyncSession))
        if self.failure is not None:
            raise self.failure
        if self.meanwhile is not None:
            self.meanwhile()
        await before_commit(MagicMock(spec=AsyncSession))
        self.imported.append(dict(files))
        after_commit(SimpleNamespace(id=SKILL_ID, name="notes"))
        if self.after_commit is not None:
            raise self.after_commit
        return {"name": "notes"}


def _session(events: list[str]) -> AsyncSession:
    """A session recording when a transaction ends."""
    session = MagicMock(spec=AsyncSession)
    session.commit = AsyncMock(side_effect=lambda: events.append("commit"))
    return session


def _stored(redis: FakeRedis, proposal: SkillProposal) -> None:
    redis.keys[proposal_key(proposal.owner_id, proposal.id)] = proposal.to_json()


def _installs(outcome: str) -> float:
    value = REGISTRY.get_sample_value(
        "skill_proposals_total", {"operation": "install", "outcome": outcome}
    )
    return value or 0.0


@pytest.fixture
def events(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The order of what an operation does; the account's authority is granted."""
    seen: list[str] = []

    async def access(db: Any, actor_id: UUID) -> None:
        seen.append("access")

    monkeypatch.setattr(skill_proposal_read, "require_skill_access", access)
    monkeypatch.setattr(proposal_service, "require_skill_access", AsyncMock())
    monkeypatch.setattr(proposal_service, "get_db_context", lambda: _Db())
    monkeypatch.setattr(settings, "skills_chat_import_enabled", True)
    return seen


@pytest.fixture
def redis(events: list[str], monkeypatch: pytest.MonkeyPatch) -> RecordingRedis:
    cache = RecordingRedis(events)
    monkeypatch.setattr(proposal_service, "get_redis_cache", AsyncMock(return_value=cache))
    return cache


@pytest.fixture
def importer(monkeypatch: pytest.MonkeyPatch) -> FakeImporter:
    fake = FakeImporter()
    monkeypatch.setattr(proposal_service, "SkillImportService", lambda db: fake)
    return fake


@pytest.fixture
def recorder(monkeypatch: pytest.MonkeyPatch) -> FakeRecorder:
    """The register's side of the action seam: what the proposal's door files of its own."""
    fake = FakeRecorder()
    monkeypatch.setattr(action_sink, "_recorder", fake)
    return fake


@pytest.fixture
def installed(monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[[dict[str, str] | None], None]]:
    """Say which skill of that name the person already has on disk (none by default)."""
    current: dict[str, dict[str, str] | None] = {"entry": None}
    monkeypatch.setattr(
        "src.domains.skills.cache.SkillsCache.get_exact",
        lambda name, owner_id: current["entry"],
    )

    def have(entry: dict[str, str] | None) -> None:
        current["entry"] = entry

    yield have


async def _prepare(
    events: list[str], *, proposal_id: str = PROPOSAL_ID, actor: UUID = OWNER
) -> ApplicationActionDraftContent:
    return await prepare_skill_proposal_install(
        _session(events), actor, SkillProposalInstallInput(proposal_id=proposal_id)
    )


async def _confirm(
    events: list[str], draft: ApplicationActionDraftContent, *, actor: UUID = OWNER
) -> PreferenceWriteReceipt:
    receipt = PreferenceWriteReceipt()
    await execute_skill_proposal_install(_session(events), actor, draft, receipt)
    return receipt


def _replacement() -> SkillProposal:
    """A proposal that replaces the person's own « notes »: adds, changes and drops a file."""
    return _proposal(
        OWNER,
        "notes",
        PROPOSAL_ID,
        files=FILES,
        replaces=package_fingerprint({"SKILL.md": "v1", "old.md": "o"}),
        changes=ProposalChanges(
            added=("references/r.md",), modified=("SKILL.md",), removed=("old.md",)
        ),
    )


def _draft_of(proposal: SkillProposal) -> dict[str, object]:
    """The confirmation of one proposal, as production writes it for a reader."""
    return prepared(install_draft(OWNER, SkillProposalInstallSnapshot.of(proposal)))


class TestTheRequest:
    @pytest.mark.parametrize(
        "request_",
        [
            {},
            {"proposal_id": "a" * 31},
            {"proposal_id": "A" * 32},
            {"proposal_id": "g" * 32},
            {"proposal_id": PROPOSAL_ID, "name": "notes"},
            {"proposal_id": PROPOSAL_ID, "owner_id": str(STRANGER)},
            {"proposal_id": PROPOSAL_ID, "files": {"SKILL.md": "x"}},
        ],
    )
    def test_the_request_names_one_proposal_by_its_id_and_nothing_else(
        self, request_: dict[str, object]
    ) -> None:
        with pytest.raises(ValidationError):
            SkillProposalInstallInput.model_validate(request_)

    def test_the_operation_is_an_action_of_the_skills_section_under_the_skills_capability(
        self,
    ) -> None:
        spec = APPLICATION_OPERATIONS.get(OPERATION)

        assert spec is SKILL_PROPOSAL_INSTALL_OPERATION
        assert spec.tool_name == "install_lia_skill_proposal_tool"
        assert spec.kind is OperationKind.ACTION and spec.sections == ("skills",)
        assert spec.required_capabilities == (PlatformCapability.SKILLS,)
        assert spec.input_model is SkillProposalInstallPatch

    def test_the_model_reads_the_request_schema_it_is_held_to(self) -> None:
        assert (
            SKILL_PROPOSAL_INSTALL_MANIFEST.parameters[0].schema
            == SkillProposalInstallInput.model_json_schema()
        )
        assert SKILL_PROPOSAL_INSTALL_MANIFEST.mutation_policy == "draft"
        assert not SKILL_PROPOSAL_INSTALL_MANIFEST.initiative_eligible
        bound = install_lia_skill_proposal_tool.tool_call_schema.model_json_schema()
        assert set(bound["properties"]) == {"request"}


class TestThePreparation:
    async def test_the_draft_describes_the_package_and_seals_its_fingerprint(
        self, events: list[str], redis: RecordingRedis
    ) -> None:
        _stored(redis, _proposal(OWNER, "notes", PROPOSAL_ID, files=FILES))

        draft = await _prepare(events)

        assert draft.operation_id == OPERATION and draft.actor_id == OWNER
        assert draft.before == {"skill_proposal_install": None}
        # The manifest first, then by path; sizes in UTF-8 bytes (« é » is two).
        assert draft.after == {
            "skill_proposal_install": {
                "request": {"proposal_id": PROPOSAL_ID},
                "name": "notes",
                "description": "What notes does.",
                "files": [
                    {"path": "SKILL.md", "size_bytes": 26},
                    {"path": "references/r.md", "size_bytes": 2},
                ],
                "replaces": None,
                "changes": None,
            }
        }
        sealed = SkillProposalInstallPatch.model_validate(draft.intent).skill_proposal_install
        assert sealed.package_digest == package_fingerprint(FILES)
        assert "secret" not in draft.model_dump_json(), "no file's text enters the draft"
        assert canonical_skill_proposal_install(draft)
        assert requires_confirmation(OPERATION, draft.intent), "an install always asks"
        assert changed_resources(draft) == ["skills"]

    async def test_a_replacement_names_the_skill_it_replaces_and_what_changes(
        self, events: list[str], redis: RecordingRedis
    ) -> None:
        _stored(redis, _replacement())

        draft = await _prepare(events)

        described = draft.after["skill_proposal_install"]
        assert isinstance(described, dict)
        assert described["replaces"] == "notes"
        assert described["changes"] == {
            "added": ["references/r.md"],
            "modified": ["SKILL.md"],
            "removed": ["old.md"],
        }

    async def test_the_transaction_ends_before_the_cache_is_asked(
        self, events: list[str], redis: RecordingRedis
    ) -> None:
        """No session across a wait (ADR-304), and the authority is read again after it."""
        _stored(redis, _proposal(OWNER, "notes", PROPOSAL_ID, files=FILES))

        await _prepare(events)

        assert events == ["access", "commit", "cache", "access"]

    @pytest.mark.parametrize(
        ("status", "code", "reason"),
        [
            ("installed", "STALE_STATE", ALREADY_INSTALLED),
            ("installing", "COMPLETION_UNKNOWN", COMPLETION_UNKNOWN),
            ("unknown", "COMPLETION_UNKNOWN", COMPLETION_UNKNOWN),
        ],
    )
    async def test_a_proposal_that_no_longer_waits_is_refused_by_what_its_state_says(
        self, events: list[str], redis: RecordingRedis, status: Any, code: str, reason: str
    ) -> None:
        _stored(redis, _proposal(OWNER, "notes", PROPOSAL_ID, files=FILES, status=status))

        with pytest.raises(CommandRejected) as refused:
            await _prepare(events)

        assert refused.value.code == code
        # The assistant is told why, by the door's own bounded reason (ADR-303).
        assert reason in refused.value.model_message

    async def test_a_proposal_that_expired_or_never_was_this_accounts_is_not_found(
        self, events: list[str], redis: RecordingRedis
    ) -> None:
        _stored(redis, _proposal(OWNER, "notes", PROPOSAL_ID, files=FILES))

        with pytest.raises(CommandRejected) as stranger:
            await _prepare(events, actor=STRANGER)
        with pytest.raises(CommandRejected) as expired:
            await _prepare(events, proposal_id="b" * 32)

        assert stranger.value.code == expired.value.code == "NOT_FOUND_OR_UNAUTHORIZED"

    async def test_a_cache_that_does_not_answer_prepares_nothing(
        self, events: list[str], redis: RecordingRedis
    ) -> None:
        _stored(redis, _proposal(OWNER, "notes", PROPOSAL_ID, files=FILES))
        redis.fail = True

        with pytest.raises(CommandRejected) as refused:
            await _prepare(events)

        assert refused.value.code == "DEPENDENCY_ERROR"

    async def test_switched_off_chat_skills_prepare_nothing(
        self, events: list[str], redis: RecordingRedis, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _stored(redis, _proposal(OWNER, "notes", PROPOSAL_ID, files=FILES))
        monkeypatch.setattr(settings, "skills_chat_import_enabled", False)

        with pytest.raises(AuthorizationError) as refused:
            await _prepare(events)

        assert application_access_error_code(refused.value) == "CAPABILITY_DISABLED"
        assert "cache" not in events

    async def test_a_package_too_large_to_describe_on_a_card_is_refused(
        self, events: list[str], redis: RecordingRedis
    ) -> None:
        files = {f"references/{'x' * 80}-{index:03d}.md": "text" for index in range(700)}
        files["SKILL.md"] = MANIFEST
        _stored(redis, _proposal(OWNER, "notes", PROPOSAL_ID, files=files))

        with pytest.raises(CommandRejected) as refused:
            await _prepare(events)

        assert refused.value.code == "INVALID_INPUT"


class TestTheCard:
    def test_the_card_describes_the_package_it_will_install(self) -> None:
        spec = card(_draft_of(_proposal(OWNER, "notes", PROPOSAL_ID, files=FILES)))

        assert head(spec) == ("Installer une compétence proposée", PUZZLE, Icons.EXTENSION)
        assert facts(spec) == [
            ("Compétence", "notes"),
            ("Description", "What notes does."),
            ("Fichiers", "SKILL.md (26B)\nreferences/r.md (2B)"),
        ]
        assert warned(spec) == [FILES_ON_ITS_CARD]

    def test_a_single_file_is_said_on_one_row(self) -> None:
        spec = card(_draft_of(_proposal(OWNER, "notes", PROPOSAL_ID, files={"SKILL.md": MANIFEST})))

        assert dict(facts(spec))["Fichiers"] == "SKILL.md (26B)"

    def test_a_replacement_says_what_it_replaces_and_what_changes(self) -> None:
        spec = card(_draft_of(_replacement()))

        assert facts(spec) == [
            ("Compétence", "notes"),
            ("Description", "What notes does."),
            ("Remplace", "notes"),
            ("Fichiers", "SKILL.md (26B)\nreferences/r.md (2B)"),
            ("Ajoutés", "references/r.md"),
            ("Modifiés", "SKILL.md"),
            ("Retirés", "old.md"),
        ]
        assert warned(spec) == [REPLACED_WHOLE, FILES_ON_ITS_CARD]

    @pytest.mark.parametrize("language", LANGUAGES)
    @pytest.mark.parametrize("replacing", [False, True])
    def test_every_language_draws_the_card_in_its_own_words(
        self, language: Language, replacing: bool
    ) -> None:
        proposal = (
            _replacement() if replacing else _proposal(OWNER, "notes", PROPOSAL_ID, files=FILES)
        )

        spec = card(_draft_of(proposal), language)

        assert spec.title == APPLICATION_CARD_TITLES[language][OPERATION]
        assert len(spec.lines) >= 2 and speaks_its_language(spec)

    def test_neither_the_card_nor_the_editor_shows_the_fingerprint_or_a_file_s_text(self) -> None:
        proposal = _proposal(OWNER, "<script>literal</script>", PROPOSAL_ID, files=FILES)
        draft = _draft_of(proposal)
        digest = package_fingerprint(FILES)

        drawn = html(card(draft))
        prompt = str(build_application_edit_prompt(draft, "Same proposal"))

        assert "<script>" not in drawn and "&lt;script&gt;" in drawn
        assert digest not in drawn and digest not in prompt
        assert "secret" not in drawn and "secret" not in prompt
        assert PROPOSAL_ID not in drawn, "an identifier is not for the person"

    def test_a_draft_that_says_another_after_is_not_canonical(self) -> None:
        draft = install_draft(
            OWNER, SkillProposalInstallSnapshot.of(_proposal(OWNER, "notes", PROPOSAL_ID))
        )
        tampered = draft.model_copy(
            update={"after": {"skill_proposal_install": {"name": "another"}}}
        )

        assert not canonical_skill_proposal_install(tampered)


class TestTheConfirmation:
    async def test_a_confirmed_proposal_is_installed_once_and_the_command_is_its_only_claim(
        self,
        events: list[str],
        redis: RecordingRedis,
        importer: FakeImporter,
        recorder: FakeRecorder,
        installed: Callable[[dict[str, str] | None], None],
    ) -> None:
        _stored(redis, _proposal(OWNER, "notes", PROPOSAL_ID, files=FILES))
        draft = await _prepare(events)
        before = _installs("ok")

        receipt = await _confirm(events, draft)

        assert receipt.committed and not receipt.no_op
        assert importer.imported == [FILES], "exactly the proposed package, once"
        assert receipt.values == {
            "skill_proposal_install": {"skill_id": str(SKILL_ID), "name": "notes"},
            "cache_refresh_pending": False,
        }
        # One install, one effect row: the confirmed command is the claim, so the
        # door files no act of the person's own beside it.
        assert recorder.claims == []
        kept = await ProposalStore(redis).load(str(OWNER), PROPOSAL_ID)
        assert kept is not None and kept.status == "installed" and kept.files == {}
        assert _installs("ok") == before + 1

    async def test_a_proposal_that_changed_since_the_card_asks_again(
        self,
        events: list[str],
        redis: RecordingRedis,
        importer: FakeImporter,
        installed: Callable[[dict[str, str] | None], None],
    ) -> None:
        _stored(redis, _proposal(OWNER, "notes", PROPOSAL_ID, files=FILES))
        draft = await _prepare(events)
        _stored(
            redis,
            _proposal(
                OWNER, "notes", PROPOSAL_ID, files={"SKILL.md": "---\nname: notes\n---\nautre"}
            ),
        )
        before = _installs(STALE)

        with pytest.raises(CommandRejected) as refused:
            await _confirm(events, draft)

        assert refused.value.code == "STALE_STATE"
        assert importer.attempts == 0 and importer.imported == []
        assert _installs(STALE) == before + 1

    async def test_an_expired_proposal_is_refused_and_nothing_is_installed(
        self,
        events: list[str],
        redis: RecordingRedis,
        importer: FakeImporter,
        installed: Callable[[dict[str, str] | None], None],
    ) -> None:
        _stored(redis, _proposal(OWNER, "notes", PROPOSAL_ID, files=FILES))
        draft = await _prepare(events)
        del redis.keys[proposal_key(str(OWNER), PROPOSAL_ID)]

        with pytest.raises(CommandRejected) as refused:
            await _confirm(events, draft)

        assert refused.value.code == "NOT_FOUND_OR_UNAUTHORIZED"
        assert importer.attempts == 0

    async def test_the_button_then_the_chat_install_once(
        self,
        events: list[str],
        redis: RecordingRedis,
        importer: FakeImporter,
        recorder: FakeRecorder,
        installed: Callable[[dict[str, str] | None], None],
    ) -> None:
        _stored(redis, _proposal(OWNER, "notes", PROPOSAL_ID, files=FILES))
        draft = await _prepare(events)
        # The card's button, in the application, while the confirmation waits elsewhere.
        await proposal_service.install(_session(events), OWNER, PROPOSAL_ID)

        receipt = await _confirm(events, draft)

        assert receipt.committed and receipt.no_op, "already installed: said, nothing replayed"
        assert receipt.values == {
            "skill_proposal_install": {"name": "notes", "already_installed": True}
        }
        assert importer.attempts == 1
        assert [claim["capability"] for claim in recorder.claims] == ["skill_proposal_install"]

    async def test_an_unknown_completion_is_said_and_never_replayed(
        self,
        events: list[str],
        redis: RecordingRedis,
        importer: FakeImporter,
        recorder: FakeRecorder,
        installed: Callable[[dict[str, str] | None], None],
    ) -> None:
        _stored(redis, _proposal(OWNER, "notes", PROPOSAL_ID, files=FILES))
        draft = await _prepare(events)
        importer.failure = SkillImportCompletionUnknown()

        for _ in range(2):
            receipt = PreferenceWriteReceipt()
            with pytest.raises(CommandRejected) as refused:
                await execute_skill_proposal_install(_session(events), OWNER, draft, receipt)
            assert refused.value.code == "COMPLETION_UNKNOWN"
            assert not receipt.committed

        assert importer.attempts == 1, "the second confirmation attempted nothing"
        kept = await ProposalStore(redis).load(str(OWNER), PROPOSAL_ID)
        assert kept is not None and kept.status == "unknown"
        assert recorder.claims == []

    @pytest.mark.parametrize("status", ["installing", "unknown"])
    async def test_an_install_another_attempt_left_uncertain_is_never_replayed(
        self,
        events: list[str],
        redis: RecordingRedis,
        importer: FakeImporter,
        installed: Callable[[dict[str, str] | None], None],
        status: Any,
    ) -> None:
        proposal = _proposal(OWNER, "notes", PROPOSAL_ID, files=FILES)
        _stored(redis, proposal)
        draft = await _prepare(events)
        _stored(redis, _proposal(OWNER, "notes", PROPOSAL_ID, files=FILES, status=status))

        with pytest.raises(CommandRejected) as refused:
            await _confirm(events, draft)

        assert refused.value.code == "COMPLETION_UNKNOWN"
        assert importer.attempts == 0

    async def test_the_skill_it_replaces_changed_since_the_proposal(
        self,
        events: list[str],
        redis: RecordingRedis,
        importer: FakeImporter,
        installed: Callable[[dict[str, str] | None], None],
        tmp_path: Path,
    ) -> None:
        """Refused as the button refuses it: the card never described this version."""
        _stored(redis, _replacement())
        draft = await _prepare(events)
        installed(_installed_skill(tmp_path, {"SKILL.md": "v2", "old.md": "o"}))

        with pytest.raises(CommandRejected) as refused:
            await _confirm(events, draft)

        assert refused.value.code == "STALE_STATE"
        assert importer.attempts == 0

    async def test_the_version_the_card_described_is_replaced(
        self,
        events: list[str],
        redis: RecordingRedis,
        importer: FakeImporter,
        installed: Callable[[dict[str, str] | None], None],
        tmp_path: Path,
    ) -> None:
        _stored(redis, _replacement())
        draft = await _prepare(events)
        installed(_installed_skill(tmp_path, {"SKILL.md": "v1", "old.md": "o"}))

        receipt = await _confirm(events, draft)

        assert receipt.committed and not receipt.no_op
        assert importer.imported == [FILES]

    async def test_an_install_in_flight_elsewhere_is_busy(
        self,
        events: list[str],
        redis: RecordingRedis,
        importer: FakeImporter,
        installed: Callable[[dict[str, str] | None], None],
    ) -> None:
        _stored(redis, _proposal(OWNER, "notes", PROPOSAL_ID, files=FILES))
        draft = await _prepare(events)
        claim = f"skill_proposal_claim:{OWNER}:{PROPOSAL_ID}"
        redis.keys[claim] = "someone-else"

        with pytest.raises(CommandRejected) as refused:
            await _confirm(events, draft)

        assert refused.value.code == "BUSY"
        assert importer.attempts == 0
        assert redis.keys[claim] == "someone-else", "the other holder's claim is never released"

    async def test_an_expired_command_asks_the_cache_nothing(
        self, events: list[str], redis: RecordingRedis, importer: FakeImporter
    ) -> None:
        _stored(redis, _proposal(OWNER, "notes", PROPOSAL_ID, files=FILES))
        draft = await _prepare(events)
        draft.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        events.clear()

        with pytest.raises(CommandRejected) as refused:
            await _confirm(events, draft)

        assert refused.value.code == "EXPIRED"
        assert "cache" not in events and importer.attempts == 0

    async def test_a_draft_of_another_account_or_another_operation_is_refused(
        self, events: list[str], redis: RecordingRedis, importer: FakeImporter
    ) -> None:
        _stored(redis, _proposal(OWNER, "notes", PROPOSAL_ID, files=FILES))
        draft = await _prepare(events)
        elsewhere = draft.model_copy(update={"operation_id": "skill_settings.delete"})
        reworded = draft.model_copy(update={"after": {"skill_proposal_install": None}})

        with pytest.raises(CommandRejected) as stranger:
            await _confirm(events, draft, actor=STRANGER)
        with pytest.raises(CommandRejected) as other_operation:
            await _confirm(events, elsewhere)
        with pytest.raises(CommandRejected) as not_canonical:
            await _confirm(events, reworded)

        assert stranger.value.code == other_operation.value.code == "FORBIDDEN"
        assert not_canonical.value.code == "INVALID_INPUT"
        assert importer.attempts == 0

    async def test_switched_off_between_the_card_and_the_confirmation_installs_nothing(
        self,
        events: list[str],
        redis: RecordingRedis,
        importer: FakeImporter,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _stored(redis, _proposal(OWNER, "notes", PROPOSAL_ID, files=FILES))
        draft = await _prepare(events)
        monkeypatch.setattr(settings, "skills_chat_import_enabled", False)
        before = _installs("skill_proposal_disabled")

        with pytest.raises(CommandRejected) as refused:
            await _confirm(events, draft)

        # The proposal's door refuses, as at the card's button — and it is counted as there.
        assert refused.value.code == "CAPABILITY_DISABLED"
        assert importer.attempts == 0
        assert _installs("skill_proposal_disabled") == before + 1

    async def test_an_approval_that_expires_while_the_package_is_staged_installs_nothing(
        self,
        events: list[str],
        redis: RecordingRedis,
        importer: FakeImporter,
        recorder: FakeRecorder,
        installed: Callable[[dict[str, str] | None], None],
    ) -> None:
        """An approval holds until its expiry, checked again at the commit (as a library import)."""
        _stored(redis, _proposal(OWNER, "notes", PROPOSAL_ID, files=FILES))
        draft = await _prepare(events)

        def expire() -> None:
            draft.expires_at = datetime.now(UTC) - timedelta(seconds=1)

        importer.meanwhile = expire

        with pytest.raises(CommandRejected) as refused:
            await _confirm(events, draft)

        assert refused.value.code == "EXPIRED"
        assert importer.attempts == 1 and importer.imported == [], "staged, never committed"
        kept = await ProposalStore(redis).load(str(OWNER), PROPOSAL_ID)
        assert kept is not None and kept.status == "pending", "still there to be asked again"
        assert recorder.claims == []

    async def test_a_commit_said_then_a_cancellation_is_still_a_committed_install(
        self,
        events: list[str],
        redis: RecordingRedis,
        importer: FakeImporter,
        installed: Callable[[dict[str, str] | None], None],
    ) -> None:
        """Past its commit the skill IS installed: the outcome says so, the refresh is pending."""
        _stored(redis, _proposal(OWNER, "notes", PROPOSAL_ID, files=FILES))
        draft = await _prepare(events)
        importer.after_commit = asyncio.CancelledError()

        receipt = await _confirm(events, draft)

        assert receipt.committed and not receipt.no_op
        assert receipt.values == {
            "skill_proposal_install": {"skill_id": str(SKILL_ID), "name": "notes"},
            "cache_refresh_pending": True,
        }

    async def test_a_cancellation_before_the_commit_travels_on_and_commits_nothing(
        self,
        events: list[str],
        redis: RecordingRedis,
        importer: FakeImporter,
        installed: Callable[[dict[str, str] | None], None],
    ) -> None:
        _stored(redis, _proposal(OWNER, "notes", PROPOSAL_ID, files=FILES))
        draft = await _prepare(events)
        importer.failure = asyncio.CancelledError()
        receipt = PreferenceWriteReceipt()

        with pytest.raises(asyncio.CancelledError):
            await execute_skill_proposal_install(_session(events), OWNER, draft, receipt)

        assert not receipt.committed
        kept = await ProposalStore(redis).load(str(OWNER), PROPOSAL_ID)
        assert kept is not None and kept.status == "pending", "it can be confirmed again"

    async def test_a_write_lost_to_a_concurrent_change_commits_nothing(
        self,
        events: list[str],
        redis: RecordingRedis,
        importer: FakeImporter,
        installed: Callable[[dict[str, str] | None], None],
    ) -> None:
        _stored(redis, _proposal(OWNER, "notes", PROPOSAL_ID, files=FILES))
        draft = await _prepare(events)
        importer.failure = BaseAPIException(status_code=409, detail="taken")
        receipt = PreferenceWriteReceipt()

        with pytest.raises(CommandRejected) as refused:
            await execute_skill_proposal_install(_session(events), OWNER, draft, receipt)

        assert refused.value.code == "CONSTRAINT_VIOLATION"
        assert not receipt.committed


class _OneSession:
    """``get_db_context`` for the editor: one session, recording when its transaction ends."""

    def __init__(self, events: list[str]) -> None:
        self._session = _session(events)

    async def __aenter__(self) -> AsyncSession:
        return self._session

    async def __aexit__(self, *exc: object) -> None:
        return None


class TestTheAmendment:
    """Editing a pending confirmation asks again for the SAME proposal, as it stands now."""

    @pytest.fixture
    def turn(self, events: list[str], monkeypatch: pytest.MonkeyPatch) -> AsyncMock:
        """The account's own turn; the pending command is replaced unless a test says otherwise."""
        replaced = AsyncMock(return_value=True)
        monkeypatch.setattr(
            skill_proposal_install_editing,
            "runtime_context_if_running",
            lambda: SimpleNamespace(user_id=OWNER, application_origin=None),
        )
        monkeypatch.setattr(
            skill_proposal_install_editing, "get_db_context", lambda: _OneSession(events)
        )
        monkeypatch.setattr(skill_proposal_install_editing, "replace_pending_command", replaced)
        return replaced

    def test_the_operation_has_its_editor_and_its_canonical_form(self) -> None:
        assert MANAGEMENT_EDITORS[OPERATION] is rebuild_skill_proposal_install
        assert MANAGEMENT_CANONICAL[OPERATION] is canonical_skill_proposal_install

    async def test_the_same_proposal_is_prepared_again_under_the_same_command(
        self, events: list[str], redis: RecordingRedis, turn: AsyncMock
    ) -> None:
        _stored(redis, _proposal(OWNER, "notes", PROPOSAL_ID, files=FILES))
        old = await _prepare(events)

        revised = await rebuild_skill_proposal_install(
            old, {"intent": {"proposal_id": PROPOSAL_ID}}
        )

        fresh = ApplicationActionDraftContent.model_validate(revised)
        assert fresh.command_id == old.command_id and fresh.intent == old.intent
        assert canonical_skill_proposal_install(fresh)
        turn.assert_awaited_once()

    async def test_an_amendment_never_retargets_another_proposal(
        self, events: list[str], redis: RecordingRedis, turn: AsyncMock
    ) -> None:
        """What the person was shown is one proposal: an edit cannot swap another under it."""
        other = "b" * 32
        _stored(redis, _proposal(OWNER, "notes", PROPOSAL_ID, files=FILES))
        _stored(redis, _proposal(OWNER, "autre", other, files=FILES))
        old = await _prepare(events)
        events.clear()

        with pytest.raises(CommandRejected) as retargeted:
            await rebuild_skill_proposal_install(old, {"intent": {"proposal_id": other}})
        with pytest.raises(CommandRejected) as emptied:
            await rebuild_skill_proposal_install(
                old, {"intent": {"proposal_id": PROPOSAL_ID}, "remove_fields": ["proposal_id"]}
            )

        assert retargeted.value.code == emptied.value.code == "INVALID_INPUT"
        assert events == [] and not turn.await_count, "nothing was read, nothing replaced"

    async def test_an_amendment_outside_the_account_s_own_turn_or_overtaken_is_refused(
        self,
        events: list[str],
        redis: RecordingRedis,
        turn: AsyncMock,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _stored(redis, _proposal(OWNER, "notes", PROPOSAL_ID, files=FILES))
        old = await _prepare(events)
        same = {"intent": {"proposal_id": PROPOSAL_ID}}

        turn.return_value = False
        with pytest.raises(CommandRejected) as overtaken:
            await rebuild_skill_proposal_install(old, dict(same))
        monkeypatch.setattr(
            skill_proposal_install_editing,
            "runtime_context_if_running",
            lambda: SimpleNamespace(user_id=STRANGER, application_origin=None),
        )
        with pytest.raises(CommandRejected) as stranger:
            await rebuild_skill_proposal_install(old, dict(same))
        monkeypatch.setattr(
            skill_proposal_install_editing, "runtime_context_if_running", lambda: None
        )
        with pytest.raises(CommandRejected) as outside:
            await rebuild_skill_proposal_install(old, dict(same))

        assert overtaken.value.code == "STALE_STATE"
        assert stranger.value.code == outside.value.code == "FORBIDDEN"


def _result(proposal: SkillProposal, outcome: ApplicationExecutionOutcome) -> ResultSpec:
    """The result card of one confirmed install, as the chat draws it once it ran."""
    record = DraftExecutionResult(
        True,
        "draft-1",
        "application_action",
        DraftAction.CONFIRM.value,
        result_data=outcome.model_dump(mode="json"),
        user_language="fr",
        draft_content=_draft_of(proposal),
    )
    with language_scope("fr"):
        spec = describe_execution_result(record.to_agent_result())
    assert spec is not None
    return spec


def _rows(spec: ResultSpec) -> list[tuple[str, str]]:
    return [(line.label, str(line.value)) for line in spec.lines if isinstance(line, Row)]


class TestTheResult:
    """What the person reads once the confirmation ran (ADR-410: only what the view declares)."""

    def test_a_fresh_install_is_headed_by_the_act_and_reads_nothing_it_returned(self) -> None:
        proposal = _proposal(OWNER, "notes", PROPOSAL_ID, files={"SKILL.md": MANIFEST})
        outcome = ApplicationExecutionOutcome(
            success=True,
            phase=ApplicationPhase.COMMITTED,
            committed=True,
            values={
                "skill_proposal_install": {"skill_id": str(SKILL_ID), "name": "notes"},
                "cache_refresh_pending": False,
            },
        )

        spec = _result(proposal, outcome)

        assert "Compétence proposée installée" in spec.headline
        assert _rows(spec) == [
            ("Compétence", "notes"),
            ("Description", "What notes does."),
            ("Fichiers", "SKILL.md (26B)"),
        ]
        assert str(SKILL_ID) not in str(spec), "an identifier is not for the person"

    def test_a_proposal_installed_meanwhile_is_answered_as_already_installed(self) -> None:
        """The card's button ran first: the confirmation says so, and claims no install."""
        proposal = _proposal(OWNER, "notes", PROPOSAL_ID, files={"SKILL.md": MANIFEST})
        outcome = ApplicationExecutionOutcome(
            success=True,
            phase=ApplicationPhase.COMMITTED,
            committed=True,
            no_op=True,
            values={"skill_proposal_install": {"name": "notes", "already_installed": True}},
        )

        spec = _result(proposal, outcome)

        assert "Compétence proposée installée" not in spec.headline
        assert _rows(spec)[-1] == ("Résultat", "Déjà installée, rien n’a été refait")


class TestTheRefusals:
    def test_every_refusal_of_the_door_has_its_command_code(self) -> None:
        """A code the door adds tomorrow must be put into a card's words, not guessed."""
        assert set(PROPOSAL_COMMAND_CODES) == set(STATUSES) | {ALREADY_INSTALLED}
        assert set(PROPOSAL_COMMAND_CODES.values()) <= WORDED_REFUSAL_CODES

    @pytest.mark.parametrize(
        ("reason", "code"),
        [
            (NOT_FOUND, "NOT_FOUND_OR_UNAUTHORIZED"),
            (STALE, "STALE_STATE"),
            (BUSY, "BUSY"),
            (DISABLED, "CAPABILITY_DISABLED"),
            (NAME_TAKEN, "CONSTRAINT_VIOLATION"),
            (QUOTA_REACHED, "CONSTRAINT_VIOLATION"),
            (INVALID, "CONSTRAINT_VIOLATION"),
            (UNAVAILABLE, "DEPENDENCY_ERROR"),
            (COMPLETION_UNKNOWN, "COMPLETION_UNKNOWN"),
            (ALREADY_INSTALLED, "STALE_STATE"),
        ],
    )
    def test_a_refusal_reads_as_the_card_sentence_that_is_true_of_it(
        self, reason: str, code: str
    ) -> None:
        assert PROPOSAL_COMMAND_CODES[reason] == code
