"""Compose SMS source routes and approved native workflows without a reverse domain edge."""

from fastapi import APIRouter

from src.domains.agents.application.sms_management_router import router as management_router
from src.domains.feature_switches.guard import capability_dependencies
from src.domains.feature_switches.registry import PlatformCapability
from src.domains.shared.relation_sms import register_relation_sms_reader
from src.domains.sms.ingest_router import router as ingest_router
from src.domains.sms.relation_reader import SmsRelationReader
from src.domains.sms.router import router as archive_router
from src.domains.sms.sending_router import router as sending_router

register_relation_sms_reader(SmsRelationReader)
router = APIRouter()
router.include_router(ingest_router)
router.include_router(
    management_router,
    prefix="/sms",
    tags=["SMS"],
    dependencies=capability_dependencies(PlatformCapability.SMS),
)
# Before the archive: its ``/sms/{message_id}`` would read « sending » as a message id.
router.include_router(sending_router)
router.include_router(archive_router)
