"""Project a unique structured event address without geocoding its free label.

Graph publishes physicalAddress separately from displayName. Calendar providers
whose contracts supply only a label cannot produce this physical-address leaf.
An ambiguous or malformed locations list does not nominate its first element.
"""

from collections.abc import Mapping

from src.core.field_names import FIELD_EVENT_LOCATION_ADDRESS


def _address_part(value: object) -> str | None:
    """Normalize an optional address component; reject non-text or URL content."""
    if value is None:
        return ""
    if not isinstance(value, str) or "://" in value or "\x00" in value:
        return None
    return value.strip()


def _address(location: object) -> str | None:
    """Read Graph's declared physicalAddress, never a name, room or meeting URL."""
    if not isinstance(location, dict) or not isinstance(location.get("address"), dict):
        return None
    source = location["address"]
    fields: dict[str, str] = {}
    for name in ("street", "city", "postalCode", "state", "countryOrRegion"):
        value = _address_part(source.get(name))
        if value is None:
            return None
        fields[name] = value
    if not fields["street"] or not (fields["city"] or fields["postalCode"]):
        return None
    locality = " ".join(part for part in (fields["postalCode"], fields["city"]) if part)
    return ", ".join(
        part
        for part in (fields["street"], locality, fields["state"], fields["countryOrRegion"])
        if part
    )


def graph_location_fields(event: Mapping[str, object]) -> dict[str, object]:
    """Keep the label and publish an address only when every candidate agrees.

    Args:
        event: Native Graph event, before provider normalization.

    Returns:
        The unchanged display label and, when qualified, one physical address.
        No request, model inference or provider write is performed.
    """
    primary = event.get("location")
    locations = event.get("locations", [])
    candidates: list[object] = list(locations) if isinstance(locations, list) else [locations]
    if primary:
        candidates.append(primary)
    label_source = primary
    if primary is None and len(candidates) == 1:
        label_source = candidates[0]
    label = label_source.get("displayName") if isinstance(label_source, dict) else None
    fields: dict[str, object] = {"location": label if isinstance(label, str) else ""}
    addresses = {_address(candidate) for candidate in candidates}
    if len(addresses) == 1 and None not in addresses:
        fields[FIELD_EVENT_LOCATION_ADDRESS] = next(iter(addresses))
    return fields
