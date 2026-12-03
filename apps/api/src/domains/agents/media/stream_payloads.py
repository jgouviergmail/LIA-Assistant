"""Dated, typed source projections shared by tools and deterministic cards."""

from src.domains.agents.data_registry.models import RegistryItem, RegistryItemMeta
from src.domains.agents.media.work_identity import WORK_VOCABULARY
from src.domains.media.stream_api import work_response
from src.domains.media.stream_detail_models import WorkDetail
from src.domains.media.stream_models import StreamWork
from src.domains.media.works import WorkRef


def work_payload(work: StreamWork, *, country: str) -> dict[str, object]:
    """Flatten identity for context references without losing source dates or access modes."""
    vocabulary = WORK_VOCABULARY[work.ref.kind]
    return {
        **work_response(work).model_dump(mode="json"),
        "id": f"{vocabulary.domain}_{work.ref.tmdb_id}",
        "tmdb_id": work.ref.tmdb_id,
        "kind": work.ref.kind,
        "year": work.release_date.year if work.release_date else None,
        "country": country,
        "tmdb_url": f"https://www.themoviedb.org/{work.ref.kind}/{work.ref.tmdb_id}",
        "media_url": f"/dashboard/media?tab=stream&kind={work.ref.kind}&work={work.ref.tmdb_id}&country={country}",
    }


def detail_payload(detail: WorkDetail, *, country: str) -> dict[str, object]:
    """Series durations stay in their episode fields; metadata survives an offer failure."""
    return {
        **detail.model_dump(mode="json", exclude={"work", "trailer"}),
        **work_payload(detail.work, country=country),
        "trailer_url": detail.trailer.url if detail.trailer else None,
        "trailer_kind": detail.trailer.kind if detail.trailer else None,
    }


def work_item(payload: dict[str, object], ref: WorkRef, tool_name: str) -> RegistryItem:
    """Preserve legacy film IDs while keeping homonymous series distinct through checkpoints."""
    vocabulary = WORK_VOCABULARY[ref.kind]
    return RegistryItem(
        id=f"{vocabulary.domain}_{ref.tmdb_id}",
        type=vocabulary.item_type,
        payload=payload,
        meta=RegistryItemMeta(source="tmdb", domain=vocabulary.result_key, tool_name=tool_name),
    )
