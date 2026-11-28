"""Deployment ceilings for the private writing workspace."""

from decimal import Decimal

from pydantic import Field
from pydantic_settings import BaseSettings

from src.core.constants import (
    WRITING_ASSIST_DAY_REQUESTS,
    WRITING_ASSIST_FRAMING_TOKENS,
    WRITING_ASSIST_INPUT_TOKENS,
    WRITING_ASSIST_INSTANCE_ACTIVE,
    WRITING_ASSIST_INSTANCE_EUR_MICROS,
    WRITING_ASSIST_OUTPUT_TOKENS,
    WRITING_ASSIST_USER_EUR_MICROS,
    WRITING_IMAGE_MAX_PIXELS,
    WRITING_MAX_DOCUMENTS,
    WRITING_MAX_EXPORTS,
    WRITING_MAX_IMAGE_BYTES,
    WRITING_MAX_IMPORT_BYTES,
    WRITING_MAX_PROPOSALS,
    WRITING_MAX_RECEIPTS,
    WRITING_MAX_REVIEW_NOTE_CHARS,
    WRITING_MAX_STORAGE_BYTES,
    WRITING_MAX_TABLE_CELLS,
    WRITING_MAX_TEXT_CHARS,
    WRITING_MICROS_PER_EUR,
    WRITING_SOURCE_REQUESTS_PER_MINUTE,
)


class WritingSettings(BaseSettings):
    """Allow the operator to open authoring without affecting retained documents."""

    writing_enabled: bool = Field(default=False, description="Allow document authoring in LIA")
    writing_docx_enabled: bool = Field(default=False, description="Allow bounded OOXML authoring")
    writing_max_image_bytes: int = Field(
        default=WRITING_MAX_IMAGE_BYTES,
        ge=0,
        description="Bytes per embedded or inserted raster. Zero disables this limit.",
    )
    writing_image_max_pixels: int = Field(
        default=WRITING_IMAGE_MAX_PIXELS,
        ge=0,
        description="Pixels per raster. Zero leaves the shared decoder safety envelope alone.",
    )
    writing_max_table_cells: int = Field(
        default=WRITING_MAX_TABLE_CELLS,
        ge=0,
        description="Cells per inserted table. Zero disables this limit.",
    )
    writing_max_text_chars: int = Field(
        default=WRITING_MAX_TEXT_CHARS,
        ge=0,
        description="Maximum document and synthesis characters. Zero is unlimited.",
    )
    writing_max_review_note_chars: int = Field(
        default=WRITING_MAX_REVIEW_NOTE_CHARS,
        ge=0,
        description="Maximum characters in a model's review comment. Zero is unlimited.",
    )
    writing_assist_input_tokens: int = Field(
        default=WRITING_ASSIST_INPUT_TOKENS, gt=0, description="Default Writing input token ceiling"
    )
    writing_assist_output_tokens: int = Field(
        default=WRITING_ASSIST_OUTPUT_TOKENS,
        gt=0,
        description="Default Writing output token ceiling",
    )
    writing_assist_framing_tokens: int = Field(
        default=WRITING_ASSIST_FRAMING_TOKENS,
        gt=0,
        description="Default Writing token framing margin",
    )
    writing_assist_day_requests: int = Field(
        default=WRITING_ASSIST_DAY_REQUESTS,
        ge=0,
        description="Admitted Writing requests per account and UTC day. Zero disables this limit.",
    )
    writing_assist_user_daily_budget_eur: Decimal = Field(
        default=Decimal(WRITING_ASSIST_USER_EUR_MICROS) / WRITING_MICROS_PER_EUR,
        ge=0,
        decimal_places=6,
        description="Reserved EUR per account and UTC day. Zero disables this Writing limit.",
    )
    writing_assist_instance_daily_budget_eur: Decimal = Field(
        default=Decimal(WRITING_ASSIST_INSTANCE_EUR_MICROS) / WRITING_MICROS_PER_EUR,
        ge=0,
        decimal_places=6,
        description="Reserved EUR across the instance per UTC day. Zero disables this Writing limit.",
    )
    writing_assist_instance_active: int = Field(
        default=WRITING_ASSIST_INSTANCE_ACTIVE,
        ge=0,
        description="Concurrent Writing requests across the instance. Zero disables this limit.",
    )
    writing_source_requests_per_minute: int = Field(
        default=WRITING_SOURCE_REQUESTS_PER_MINUTE,
        ge=0,
        description="Writing creations and imports per account and minute. Zero disables this limit.",
    )
    writing_max_import_bytes: int = Field(
        default=WRITING_MAX_IMPORT_BYTES,
        ge=0,
        description="Bytes per Writing import. Zero uses the shared upload envelope alone.",
    )
    writing_max_documents: int = Field(
        default=WRITING_MAX_DOCUMENTS, ge=0, description="Documents per account. Zero is unlimited."
    )
    writing_max_storage_bytes: int = Field(
        default=WRITING_MAX_STORAGE_BYTES,
        ge=0,
        description="Total stored Writing bytes per account. Zero is unlimited.",
    )
    writing_max_proposals: int = Field(
        default=WRITING_MAX_PROPOSALS,
        ge=0,
        description="Proposals awaiting a decision per document. Zero is unlimited.",
    )
    writing_max_exports: int = Field(
        default=WRITING_MAX_EXPORTS,
        ge=0,
        description="Retained copy jobs per account. Zero is unlimited.",
    )
    writing_max_receipts: int = Field(
        default=WRITING_MAX_RECEIPTS,
        ge=0,
        description="Unexpired command receipts per account. Zero is unlimited.",
    )
