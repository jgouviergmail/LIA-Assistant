"""The assistant reads and changes the person's weather alerts through the settings' service.

Nothing here calls a provider or a model: a read returns the settings' overview,
an act prepares an exact before/after draft and writes only once the person
approved it. Execution locks the row it changes, compares it with the approved
snapshot, and refuses (a conflict) whatever changed in between — including a
rule count that reached its ceiling.
"""

from datetime import UTC, datetime
from uuid import UUID, uuid4

from pydantic import JsonValue
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.exceptions import ResourceConflictError, ResourceNotFoundError
from src.domains.agents.application.action_preparation import build_action_content
from src.domains.agents.application.authorization import load_actor
from src.domains.agents.application.availability import require_application_tools
from src.domains.agents.application.command_service import CommandRejected
from src.domains.agents.application.draft_models import ApplicationActionDraftContent
from src.domains.agents.application.weather_alert_schemas import (
    PREFERENCE_FIELDS,
    WeatherAlertPreferencesPatch,
    WeatherAlertRuleConfiguration,
    WeatherAlertRuleCreatePatch,
    WeatherAlertRuleCreation,
    WeatherAlertRuleDeletePatch,
    WeatherAlertRuleDeleteRequest,
    WeatherAlertRuleSnapshot,
    WeatherAlertRuleUpdatePatch,
    WeatherAlertRuleUpdateRequest,
)
from src.domains.agents.application.weather_alert_spec import (
    WEATHER_ALERT_PREFERENCES_UPDATE_OPERATION,
    WEATHER_ALERT_RULE_CREATE_OPERATION,
    WEATHER_ALERT_RULE_DELETE_OPERATION,
    WEATHER_ALERT_RULE_UPDATE_OPERATION,
)
from src.domains.feature_switches.guard import require_capability_fresh
from src.domains.feature_switches.registry import PlatformCapability
from src.domains.users.models import User
from src.domains.users.preference_cas import PreferenceWriteReceipt
from src.domains.weather_alerts.models import WeatherAlertPreferences, WeatherAlertRule
from src.domains.weather_alerts.schemas import (
    WeatherAlertPreferencesUpdate,
    WeatherAlertRuleCreate,
    WeatherAlertRuleUpdate,
    WeatherAlertsOverviewResponse,
)
from src.domains.weather_alerts.service import WeatherAlertService

_RULE = "weather_alert_rule"
_PREFERENCES = "weather_alert_preferences"


def _stale(resource: str) -> ResourceConflictError:
    return ResourceConflictError(resource, detail={"error_code": "STALE_STATE"})


async def _require_weather_alerts(db: AsyncSession, actor_id: UUID) -> User:
    """The assistant's tools, the operator's capability and the person, read fresh."""
    await require_application_tools(db)
    await require_capability_fresh(db, PlatformCapability.WEATHER_ALERTS)
    return await load_actor(db, actor_id)


async def _commit(
    db: AsyncSession,
    actor_id: UUID,
    draft: ApplicationActionDraftContent,
    receipt: PreferenceWriteReceipt,
) -> None:
    """The last fence (authority, capability, expiry), then the one commit."""
    await _require_weather_alerts(db, actor_id)
    if datetime.now(UTC) >= draft.expires_at:
        raise CommandRejected("EXPIRED")
    try:
        await db.commit()
    except SQLAlchemyError as exc:
        raise CommandRejected("COMPLETION_UNKNOWN") from exc
    receipt.committed = True


async def read_weather_alerts(db: AsyncSession, actor_id: UUID) -> WeatherAlertsOverviewResponse:
    """The settings' overview: preferences, rules, bounds, presets and places."""
    actor = await _require_weather_alerts(db, actor_id)
    overview = await WeatherAlertService(db).overview(actor)
    await _require_weather_alerts(db, actor_id)
    return overview


async def _locked_rule(db: AsyncSession, actor_id: UUID, rule_id: UUID) -> WeatherAlertRule | None:
    """Use the same locked refresh as the settings' partial updates."""
    return await WeatherAlertService(db).rules.get_owned(actor_id, rule_id, lock=True)


async def _owned_snapshot(
    db: AsyncSession, actor_id: UUID, rule_id: UUID
) -> WeatherAlertRuleSnapshot:
    row = await WeatherAlertService(db).rules.get_owned(actor_id, rule_id)
    if row is None:
        raise ResourceNotFoundError(_RULE, rule_id)
    return WeatherAlertRuleSnapshot.of(row)


# --- preferences --------------------------------------------------------------------------


async def _preference_values(db: AsyncSession, actor_id: UUID) -> dict[str, JsonValue]:
    """The current preferences under the draft's field names (defaults when never changed)."""
    current = await WeatherAlertService(db).get_preferences(actor_id)
    values: dict[str, JsonValue] = current.model_dump(mode="json")
    return {name: values[field] for name, field in PREFERENCE_FIELDS.items()}


async def prepare_weather_alert_preferences(
    db: AsyncSession,
    actor_id: UUID,
    patch: WeatherAlertPreferencesPatch,
    *,
    command_id: UUID | None = None,
) -> ApplicationActionDraftContent:
    """A draft changing only the named preferences, with their current values beside."""
    validated = WeatherAlertPreferencesPatch.model_validate(patch.model_dump(exclude_unset=True))
    await _require_weather_alerts(db, actor_id)
    current = await _preference_values(db, actor_id)
    requested = validated.model_dump(mode="json", exclude_unset=True)
    return build_action_content(
        actor_id,
        WEATHER_ALERT_PREFERENCES_UPDATE_OPERATION,
        validated,
        {name: current[name] for name in requested},
        requested,
        command_id=command_id,
    )


async def execute_weather_alert_preferences(
    db: AsyncSession,
    actor_id: UUID,
    draft: ApplicationActionDraftContent,
    receipt: PreferenceWriteReceipt,
) -> None:
    """Write the approved preferences if those the person saw are still current."""
    patch = WeatherAlertPreferencesPatch.model_validate(draft.intent)
    requested = patch.model_dump(mode="json", exclude_unset=True)
    if draft.after != requested or draft.before.keys() != requested.keys():
        raise ValueError("Preferences require the exact confirmed selection")
    actor = await _require_weather_alerts(db, actor_id)
    # The person's row serialises two changes of preferences never stored yet;
    # the preferences' own row, once it exists, against the settings' writes.
    await db.scalar(select(User.id).where(User.id == actor.id).with_for_update())
    await db.scalar(
        select(WeatherAlertPreferences)
        .where(WeatherAlertPreferences.user_id == actor_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    current = await _preference_values(db, actor_id)
    if {name: current[name] for name in requested} != draft.before:
        raise _stale(_PREFERENCES)
    await WeatherAlertService(db).update_preferences(
        actor_id, WeatherAlertPreferencesUpdate.model_validate(patch.service_changes())
    )
    await _commit(db, actor_id, draft, receipt)


# --- rules --------------------------------------------------------------------------------


async def prepare_weather_alert_rule_creation(
    db: AsyncSession,
    actor_id: UUID,
    request: WeatherAlertRuleConfiguration,
    *,
    command_id: UUID | None = None,
) -> ApplicationActionDraftContent:
    """A draft creating one rule under the command's identity, within the rule count."""
    configuration = WeatherAlertRuleConfiguration.model_validate(request.model_dump(mode="json"))
    await _require_weather_alerts(db, actor_id)
    if await WeatherAlertService(db).rules.count_for_user(actor_id) >= (
        settings.weather_alerts_max_rules
    ):
        raise _stale(_RULE)
    identity = command_id or uuid4()
    patch = WeatherAlertRuleCreatePatch(
        weather_alert_rule_to_create=WeatherAlertRuleCreation(
            id=identity, configuration=configuration
        )
    )
    return build_action_content(
        actor_id,
        WEATHER_ALERT_RULE_CREATE_OPERATION,
        patch,
        {"weather_alert_rule_to_create": None},
        patch.model_dump(mode="json", exclude_unset=True),
        command_id=identity,
    )


async def execute_weather_alert_rule_creation(
    db: AsyncSession,
    actor_id: UUID,
    draft: ApplicationActionDraftContent,
    receipt: PreferenceWriteReceipt,
) -> None:
    """Create the approved rule under its confirmed identity, within the rule count."""
    proposal = WeatherAlertRuleCreatePatch.model_validate(draft.intent).weather_alert_rule_to_create
    if proposal.id != draft.command_id or draft.before != {"weather_alert_rule_to_create": None}:
        raise ValueError("Creation must retain its confirmed identity")
    actor = await _require_weather_alerts(db, actor_id)
    # The person's row serialises two creations racing for the last place.
    await db.scalar(select(User.id).where(User.id == actor.id).with_for_update())
    service = WeatherAlertService(db)
    if await service.rules.count_for_user(actor_id) >= settings.weather_alerts_max_rules:
        raise _stale(_RULE)
    await service.create_rule(
        actor_id,
        WeatherAlertRuleCreate.model_validate(proposal.configuration.model_dump(mode="json")),
        rule_id=proposal.id,
    )
    await _commit(db, actor_id, draft, receipt)


async def prepare_weather_alert_rule_update(
    db: AsyncSession,
    actor_id: UUID,
    request: WeatherAlertRuleUpdateRequest,
    *,
    command_id: UUID | None = None,
) -> ApplicationActionDraftContent:
    """A draft showing the rule as it reads now and as it will read."""
    validated = WeatherAlertRuleUpdateRequest.model_validate(
        request.model_dump(mode="json", exclude_unset=True)
    )
    await _require_weather_alerts(db, actor_id)
    current = await _owned_snapshot(db, actor_id, validated.rule_id)
    merged = WeatherAlertRuleSnapshot.model_validate(
        {
            **current.model_dump(mode="json"),
            **validated.changes.model_dump(mode="json", exclude_unset=True),
        }
    )
    if merged == current:
        raise ValueError("The change changes nothing")
    patch = WeatherAlertRuleUpdatePatch(weather_alert_rule=merged)
    return build_action_content(
        actor_id,
        WEATHER_ALERT_RULE_UPDATE_OPERATION,
        patch,
        {"weather_alert_rule": current.model_dump(mode="json")},
        patch.model_dump(mode="json"),
        command_id=command_id,
    )


async def execute_weather_alert_rule_update(
    db: AsyncSession,
    actor_id: UUID,
    draft: ApplicationActionDraftContent,
    receipt: PreferenceWriteReceipt,
) -> None:
    """Write the approved rule if the rule the person saw is still the stored one."""
    after = WeatherAlertRuleUpdatePatch.model_validate(draft.intent).weather_alert_rule
    before = WeatherAlertRuleUpdatePatch.model_validate(
        {"weather_alert_rule": draft.before.get("weather_alert_rule")}
    ).weather_alert_rule
    if after.id != before.id or draft.after != draft.intent:
        raise ValueError("An update must retain the confirmed rule")
    await _require_weather_alerts(db, actor_id)
    row = await _locked_rule(db, actor_id, before.id)
    if row is None or WeatherAlertRuleSnapshot.of(row) != before:
        raise _stale(_RULE)
    await WeatherAlertService(db).update_rule(
        actor_id,
        before.id,
        WeatherAlertRuleUpdate.model_validate(after.configuration.model_dump(mode="json")),
    )
    await _commit(db, actor_id, draft, receipt)


async def prepare_weather_alert_rule_removal(
    db: AsyncSession,
    actor_id: UUID,
    request: WeatherAlertRuleDeleteRequest,
    *,
    command_id: UUID | None = None,
) -> ApplicationActionDraftContent:
    """A draft deleting one owned rule as it reads now."""
    validated = WeatherAlertRuleDeleteRequest.model_validate(request.model_dump(mode="json"))
    await _require_weather_alerts(db, actor_id)
    patch = WeatherAlertRuleDeletePatch(
        weather_alert_rule_to_delete=await _owned_snapshot(db, actor_id, validated.rule_id)
    )
    return build_action_content(
        actor_id,
        WEATHER_ALERT_RULE_DELETE_OPERATION,
        patch,
        patch.model_dump(mode="json"),
        {"weather_alert_rule_to_delete": None},
        command_id=command_id,
    )


async def execute_weather_alert_rule_removal(
    db: AsyncSession,
    actor_id: UUID,
    draft: ApplicationActionDraftContent,
    receipt: PreferenceWriteReceipt,
) -> None:
    """Delete the approved rule if it is still the one the person saw."""
    proposal = WeatherAlertRuleDeletePatch.model_validate(draft.intent)
    if proposal.model_dump(mode="json") != draft.before or draft.after != {
        "weather_alert_rule_to_delete": None
    }:
        raise ValueError("Deletion must retain the confirmed selection")
    expected = proposal.weather_alert_rule_to_delete
    await _require_weather_alerts(db, actor_id)
    row = await _locked_rule(db, actor_id, expected.id)
    if row is None or WeatherAlertRuleSnapshot.of(row) != expected:
        raise _stale(_RULE)
    await WeatherAlertService(db).delete_rule(actor_id, expected.id)
    await _commit(db, actor_id, draft, receipt)
