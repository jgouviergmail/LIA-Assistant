"""Internal cache provenance, separate from registry cards and domain payloads."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Literal

REGISTRY_CACHE_FLAGS = "_registry_cache_flags"
CacheStatus = Literal["cached", "uncached", "invalid"]


@dataclass
class RegistryCacheProvenance:
    """Bind an explicit source-key map to only the registry ids actually emitted."""

    source_flags: Mapping[str, bool | None] | None
    _registry_flags: dict[str, bool | None] = field(default_factory=dict)

    def add(self, source_id: str, registry_id: str) -> None:
        if self.source_flags is not None:
            self._registry_flags[registry_id] = self.source_flags.get(source_id)

    def metadata(self) -> dict[str, object]:
        return {REGISTRY_CACHE_FLAGS: self._registry_flags} if self.source_flags is not None else {}


def cache_flag(response: Mapping[str, object]) -> bool | None:
    """Keep a provider's exact flag; missing retains the uncached legacy contract."""
    value = response.get("from_cache", False)
    return value if type(value) is bool else None


def any_cached(flags: Iterable[bool | None]) -> bool:
    """The aggregate is conservative; per-item provenance keeps fresh siblings usable."""
    return any(flag is not False for flag in flags)


def _envelopes(result: object) -> list[object]:
    names = ("metadata", "tool_metadata", "structured_data", "data")
    if isinstance(result, Mapping):
        return [result, *(result.get(name) for name in names)]
    return [getattr(result, name, None) for name in names]


def _status(flags: list[object]) -> CacheStatus:
    if any(type(flag) is not bool for flag in flags):
        return "invalid"
    return "cached" if any(flag is True for flag in flags) else "uncached"


def result_cache_status(result: object, item_id: str) -> CacheStatus:
    """Read declared envelopes only; an explicit item map must account for this id.

    Per-item flags supersede a conservative batch aggregate, never a malformed
    global marker. Missing or malformed map entries fail closed for that item.
    """
    try:
        scopes = [scope for scope in _envelopes(result) if isinstance(scope, Mapping)]
        aggregate = _status([scope["from_cache"] for scope in scopes if "from_cache" in scope])
        maps = [scope[REGISTRY_CACHE_FLAGS] for scope in scopes if REGISTRY_CACHE_FLAGS in scope]
        if aggregate == "invalid" or not maps:
            return aggregate
        return _status(
            [value.get(item_id) if isinstance(value, Mapping) else None for value in maps]
        )
    except Exception:  # An observer never changes the tool's actual result.
        return "invalid"
