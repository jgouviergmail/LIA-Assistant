"""The Operations screen over HTTP (ADR-408): administrators only.

Every route authenticates on a session it closes before the handler runs
(``get_current_active_session_for_stream``): several of them wait for a host,
and a request session would stay open — a pooled connection, a transaction —
for as long as the host takes (ADR-304).

A request body here may carry a credential: the router is a private-input one,
so a refusal never quotes what was sent, and no answer is cached.
"""

from __future__ import annotations

from typing import Final
from uuid import UUID

import structlog
from fastapi import APIRouter, Depends, Query, Request

from src.core.client_ip import resolve_client_ip
from src.core.config import settings
from src.core.constants import (
    DEVOPS_ADMIN_WAIT_SECONDS,
    DEVOPS_CREDENTIAL_MAX_CHARS,
    DEVOPS_CREDENTIAL_MIN_CHARS,
    DEVOPS_CREDENTIAL_PATTERN,
)
from src.core.exceptions import ResourceNotFoundError, raise_unprocessable_entity
from src.core.i18n_devops import get_failure_reason, get_refusal_reason
from src.core.pagination_helpers import (
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    calculate_total_pages,
)
from src.core.private_input_route import PrivateApplicationInputRoute
from src.core.security.authorization import require_superuser
from src.core.session_dependencies import get_current_active_session_for_stream
from src.domains.devops.admin_service import (
    Actor,
    DevOpsAdminService,
    HostReading,
    UnknownServer,
)
from src.domains.devops.credentials import CredentialState, is_carried_by_the_kit
from src.domains.devops.host_info import SelfTestRecord
from src.domains.devops.journal import RunDetail, RunLine
from src.domains.devops.schemas import (
    CliUpdateRequest,
    CliUpdateResponse,
    CommandResponse,
    CredentialResponse,
    CredentialRuleResponse,
    CredentialUpdate,
    DeclaredServerResponse,
    DeniedCommandResponse,
    HardRuleResponse,
    HostResponse,
    OverviewResponse,
    RunCloseResponse,
    RunDetailResponse,
    RunLineResponse,
    RunPageResponse,
    SelfTestRecordResponse,
    SelfTestResponse,
    WaitingResponse,
)
from src.domains.devops.verdict import RunContent, read_content
from src.domains.users.models import User

logger = structlog.get_logger(__name__)

router = APIRouter(
    prefix="/admin/devops",
    tags=["admin", "devops"],
    route_class=PrivateApplicationInputRoute,
)

#: What an ordinary account is refused. The check is CALLED in every endpoint, never
#: wired as a dependency of this router alone: the guard that proves no admin route
#: is served unprotected reads that call (``test_admin_routes_are_guarded``, ADR-263).
_ACTION: Final = "administer operations"


def _actor(request: Request, user: User) -> Actor:
    """The administrator as the audit log names them."""
    return Actor(
        user_id=user.id,
        ip_address=resolve_client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )


def admin_service() -> DevOpsAdminService:
    """The service the routes ask."""
    return DevOpsAdminService()


def _reason(code: str | None) -> str | None:
    """A failure code's sentence in the reader's language; None for no failure."""
    return get_failure_reason(code, None) if code else None


def _credential(state: CredentialState) -> CredentialResponse:
    return CredentialResponse(
        configured=state.configured,
        kind=state.kind,
        source=state.source,
        usable=state.usable,
        updated_at=state.updated_at,
    )


def _self_test_record(record: SelfTestRecord | None) -> SelfTestRecordResponse | None:
    if record is None:
        return None
    return SelfTestRecordResponse(
        passed=record.passed,
        checks=record.checks,
        not_attempted=list(record.not_attempted),
        cli_version=record.cli_version,
        error_code=record.error_code,
        reason=_reason(record.error_code),
        at=record.at,
    )


def _host(reading: HostReading) -> HostResponse:
    return HostResponse(
        server=reading.server,
        error_code=reading.error_code,
        reason=_reason(reading.error_code),
        kit=reading.kit,
        cli_version=reading.cli_version,
        pinned_cli_version=reading.pinned_cli_version,
        ready=reading.ready,
        busy=reading.busy,
        selftest=_self_test_record(reading.selftest),
        read_rules=list(reading.read_rules),
        hard_rules=[
            HardRuleResponse(
                rule=rule.id, reason=get_refusal_reason(rule.id, None, stated=rule.why)
            )
            for rule in reading.hard_rules
        ],
    )


def _line_fields(line: RunLine) -> dict[str, object]:
    return {
        "id": line.id,
        "server": line.server,
        "kind": line.kind,
        "status": line.status,
        "error_code": line.error_code,
        "reason": _reason(line.error_code),
        "commands_count": line.commands_count,
        "denied_count": line.denied_count,
        "duration_ms": line.duration_ms,
        "created_at": line.created_at,
        "ended_at": line.ended_at,
        "followed": line.followed,
        "told": line.told,
    }


def _detail(detail: RunDetail) -> RunDetailResponse:
    read = read_content(detail.content)
    content = read if read is not None else RunContent()
    return RunDetailResponse.model_validate(
        {
            **_line_fields(detail.line),
            "task": detail.task,
            "session_id": detail.session_id,
            "cli_version": detail.cli_version,
            "model": detail.model,
            "content_unreadable": read is None,
            "report": content.report,
            "commands": [
                CommandResponse(
                    command=entry.command, description=entry.description, outcome=entry.outcome
                )
                for entry in content.commands
            ],
            "denied": [
                DeniedCommandResponse(
                    command=entry.command,
                    description=entry.description,
                    approvable=entry.approvable,
                    rule=entry.rule,
                    reason=(
                        None
                        if entry.approvable
                        else get_refusal_reason(entry.rule, None, stated=entry.why or "")
                    ),
                )
                for entry in content.denied
            ],
            "refused_tools": list(content.refused_tools),
            "stderr_tail": content.stderr_tail,
            "selftest_checks": content.selftest.checks if content.selftest is not None else None,
        }
    )


@router.get(
    "",
    response_model=OverviewResponse,
    summary="What is declared and set for operations",
    description=(
        "The declared hosts (named, never located), a defect of their declaration, the "
        "state of the CLI's credential and what waits in the journal. No host is asked. "
        "Admin only."
    ),
)
async def read_overview(
    current_user: User = Depends(get_current_active_session_for_stream),
    service: DevOpsAdminService = Depends(admin_service),
) -> OverviewResponse:
    """What is declared and set, with no host asked."""
    require_superuser(current_user, _ACTION)
    overview = await service.overview()
    return OverviewResponse(
        servers=[
            DeclaredServerResponse(
                name=server.name, description=server.description, transport=server.transport
            )
            for server in overview.servers
        ],
        declaration_defect=overview.defect,
        defect_fields=list(overview.defect_fields),
        credential=_credential(overview.credential),
        credential_rule=CredentialRuleResponse(
            min_chars=DEVOPS_CREDENTIAL_MIN_CHARS,
            max_chars=DEVOPS_CREDENTIAL_MAX_CHARS,
            pattern=DEVOPS_CREDENTIAL_PATTERN,
        ),
        waiting=WaitingResponse(
            open=overview.waiting.open,
            oldest_open_seconds=overview.waiting.oldest_open_seconds,
            untold=overview.waiting.untold,
        ),
        # The host is read first (the gate's own wait), then asked to act.
        host_act_wait_seconds=DEVOPS_ADMIN_WAIT_SECONDS + settings.devops_gate_timeout_seconds,
    )


@router.get(
    "/servers/{name}",
    response_model=HostResponse,
    summary="What a host's kit says of itself",
    description=(
        "The kit installed on the host, its CLI, its last self-test, whether it is ready "
        "or busy, and the policy it enforces. A host that cannot be read is an answer "
        "with a code and its sentence. Admin only."
    ),
)
async def read_host(
    name: str,
    current_user: User = Depends(get_current_active_session_for_stream),
    service: DevOpsAdminService = Depends(admin_service),
) -> HostResponse:
    """What a host's kit says of itself, or why it could not be read."""
    require_superuser(current_user, _ACTION)
    try:
        return _host(await service.host(name))
    except UnknownServer as unknown:
        raise ResourceNotFoundError(resource_type="server") from unknown


@router.put(
    "/credential",
    response_model=CredentialResponse,
    summary="Set what the Claude CLI authenticates with",
    description=(
        "Stores the credential encrypted; it overrides the deployment's environment and is "
        "never returned. A value a host's kit could not carry is refused. Admin only."
    ),
)
async def set_credential(
    update: CredentialUpdate,
    request: Request,
    current_user: User = Depends(get_current_active_session_for_stream),
    service: DevOpsAdminService = Depends(admin_service),
) -> CredentialResponse:
    """Set the credential; its value is never echoed, in an answer or in a refusal."""
    require_superuser(current_user, _ACTION)
    value = update.value.get_secret_value().strip()
    if not is_carried_by_the_kit(value):
        raise_unprocessable_entity("This is not a credential a host's kit can carry.")
    actor = _actor(request, current_user)
    return _credential(await service.set_credential(actor, kind=update.kind, value=value))


@router.delete(
    "/credential",
    response_model=CredentialResponse,
    summary="Remove the administrator's credential",
    description=(
        "Removes the credential set here: the deployment's environment, if it holds one, "
        "is used again. Admin only."
    ),
)
async def clear_credential(
    request: Request,
    current_user: User = Depends(get_current_active_session_for_stream),
    service: DevOpsAdminService = Depends(admin_service),
) -> CredentialResponse:
    """Remove the administrator's credential and say what is used now."""
    require_superuser(current_user, _ACTION)
    return _credential(await service.clear_credential(_actor(request, current_user)))


@router.post(
    "/servers/{name}/selftest",
    response_model=SelfTestResponse,
    summary="Run a host's self-test now",
    description=(
        "Runs the kit's canaries on the host — a small run of the CLI on its own "
        "credential — and says whether its rules hold. Answers `pending` when the "
        "request stopped waiting first: the journal then says. The host holds one act "
        "at a time and refuses another while it does. Admin only."
    ),
)
async def run_self_test(
    name: str,
    request: Request,
    current_user: User = Depends(get_current_active_session_for_stream),
    service: DevOpsAdminService = Depends(admin_service),
) -> SelfTestResponse:
    """Run a host's self-test now and say what it came to."""
    require_superuser(current_user, _ACTION)
    try:
        outcome = await service.self_test(_actor(request, current_user), name)
    except UnknownServer as unknown:
        raise ResourceNotFoundError(resource_type="server") from unknown
    return SelfTestResponse(
        state=outcome.state,
        error_code=outcome.error_code,
        reason=_reason(outcome.error_code),
        run_id=outcome.run_id,
        checks=outcome.checks,
        not_attempted=list(outcome.not_attempted),
    )


@router.post(
    "/servers/{name}/cli-update",
    response_model=CliUpdateResponse,
    summary="Update the Claude CLI on a host",
    description=(
        "Installs the CLI's newest native build, or a named version. The next task then "
        "waits for a self-test on the new version. Answers `unknown` when the host had "
        "not said when the request stopped waiting. The host holds one act at a time "
        "and refuses another while it does. Admin only."
    ),
)
async def update_cli(
    name: str,
    request: Request,
    update: CliUpdateRequest | None = None,
    current_user: User = Depends(get_current_active_session_for_stream),
    service: DevOpsAdminService = Depends(admin_service),
) -> CliUpdateResponse:
    """Update the CLI on a host and say both versions."""
    require_superuser(current_user, _ACTION)
    version = update.version if update is not None else None
    try:
        done = await service.update_cli(_actor(request, current_user), name, version=version)
    except UnknownServer as unknown:
        raise ResourceNotFoundError(resource_type="server") from unknown
    return CliUpdateResponse(
        state=done.state,
        error_code=done.error_code,
        reason=_reason(done.error_code),
        before=done.before,
        after=done.after,
        detail=done.detail,
    )


@router.get(
    "/runs",
    response_model=RunPageResponse,
    summary="The runs' journal",
    description=(
        "A page of the journal, newest first, with the exact total of what it was taken "
        "from. Facts only: a run's words are read by opening it. Admin only."
    ),
)
async def list_runs(
    page: int = Query(1, ge=1, description="The page, 1-indexed."),
    page_size: int = Query(
        DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE, description="How many runs a page holds."
    ),
    open_only: bool = Query(False, description="Only the runs no verdict closed yet."),
    current_user: User = Depends(get_current_active_session_for_stream),
    service: DevOpsAdminService = Depends(admin_service),
) -> RunPageResponse:
    """A page of the journal with its exact total."""
    require_superuser(current_user, _ACTION)
    served = await service.runs(page=page, page_size=page_size, open_only=open_only)
    return RunPageResponse(
        items=[RunLineResponse.model_validate(_line_fields(line)) for line in served.lines],
        total=served.total,
        page=served.page,
        page_size=served.page_size,
        total_pages=calculate_total_pages(served.total, served.page_size),
    )


@router.get(
    "/runs/{run_id}",
    response_model=RunDetailResponse,
    summary="One run, with its words",
    description=(
        "What was asked and what the run answered: its report, every command it tried "
        "and why each refused one was refused. Admin only."
    ),
)
async def read_run(
    run_id: UUID,
    current_user: User = Depends(get_current_active_session_for_stream),
    service: DevOpsAdminService = Depends(admin_service),
) -> RunDetailResponse:
    """One run opened."""
    require_superuser(current_user, _ACTION)
    detail = await service.run(run_id)
    if detail is None:
        raise ResourceNotFoundError(resource_type="run", resource_id=run_id)
    return _detail(detail)


@router.post(
    "/runs/{run_id}/close",
    response_model=RunCloseResponse,
    summary="Close a run no pass will ever close",
    description=(
        "An administrator's decision on an open run: its host is asked when it can be, "
        "and its answer closes the run; a run nobody can speak for is closed without a "
        "result. A run still going, or held by a worker nothing attests gone, is left "
        "open. Admin only."
    ),
)
async def close_run(
    run_id: UUID,
    request: Request,
    current_user: User = Depends(get_current_active_session_for_stream),
    service: DevOpsAdminService = Depends(admin_service),
) -> RunCloseResponse:
    """Close an open run by decision, and say what the decision came to."""
    require_superuser(current_user, _ACTION)
    actor = _actor(request, current_user)
    outcome = await service.close_run(actor, run_id)
    logger.info(
        "devops_run_close_decided",
        run_id=str(run_id),
        outcome=outcome.value,
        admin_user_id=str(actor.user_id),
    )
    return RunCloseResponse(outcome=outcome)
