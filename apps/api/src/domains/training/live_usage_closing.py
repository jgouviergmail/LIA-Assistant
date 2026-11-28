"""Recover personal provider figures after native closure and cache release."""

from src.domains.live.connector_service import LiveConnectorService
from src.domains.live.schemas import LiveVendorBill
from src.domains.live.vendor_bill import fetch_provider_bill
from src.domains.training.live_schemas import TrainingLiveStatus
from src.domains.training.live_usage import apply_vendor_bill, owned_usage, usage_view
from src.domains.users.models import User
from src.infrastructure.database.session import get_db_context


async def with_personal_usage(user: User, status: TrainingLiveStatus) -> TrainingLiveStatus:
    """Return durable observations; retry a missing vendor bill using read-only provider I/O."""
    async with get_db_context() as db:
        row = await owned_usage(db, user.id, status.session_id)
        if row is None:
            return status
        provider, model, conversation = row.provider, row.model, row.provider_conversation_id
        status.personal_usage = usage_view(row)
        status.vendor_bill = (
            LiveVendorBill.model_validate(row.vendor_bill) if row.vendor_bill else None
        )
    if status.phase.value != "closed" or status.vendor_bill is not None or not conversation:
        return status
    async with get_db_context() as db:
        bill = await fetch_provider_bill(
            LiveConnectorService(db),
            user,
            provider,
            [conversation],
            expected_model=model,
        )
    if bill is not None:
        async with get_db_context() as db:
            current = await owned_usage(db, user.id, status.session_id, lock=True)
            if current is not None:
                apply_vendor_bill(current, bill)
                status.vendor_bill = bill
                status.personal_usage = usage_view(current)
    return status
