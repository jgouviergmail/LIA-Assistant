"""Voice lookup contracts and native parameter declarations, shared by all hosts."""

from dataclasses import dataclass
from typing import Final

from src.domains.telephony.tool_wire import LiveToolParameter


@dataclass(frozen=True)
class LiveToolSpec:
    """A catalogue reader or spoken adapter and the section its consultation opens.

    Attributes:
        name: The registry (and catalogue) name of the tool, which a native
            adapter keeps so capability filtering and vendor fingerprints agree.
        domain: The domain the tool reads (the register's vocabulary) — what
            the person's switches decide on.
        section: The ``phone_call`` surface section its consultation files under.
        parameters: The manifest parameters exposed to the voice agent, in
            order; empty for a native lookup, whose flat voice parameters are
            declared in :data:`NATIVE_PARAMETERS`.
        native: True for a lookup served by a spoken adapter, not the catalogue.
        nested_under: The request object the exposed parameters are fields of, when
            the tool takes one (``voice_parameters.voice_shape``); a lookup nests
            them back under it before the tool's own schema reads them.
        stands_for: The catalogue tools a native lookup answers in their place: the
            rule never derives them beside it.
    """

    name: str
    domain: str
    section: str
    parameters: tuple[str, ...]
    native: bool = False
    nested_under: str | None = None
    stands_for: tuple[str, ...] = ()


# A native lookup answers in the place of catalogue tools, and exists while one of them is
# mounted. The memories keep the chat's own briefing, ranked on the question, as their
# spoken door: the catalogue's memory search is never offered beside it. The SMS adapter
# retains the catalogue name, so capability filtering and vendor fingerprints use the same
# authority, and keeps its consent guard and its voice budget: the two catalogue reads the
# rule could flatten by itself are its own.
NATIVE_LOOKUPS: Final[tuple[LiveToolSpec, ...]] = (
    LiveToolSpec(
        "recall_memories", "context", "memories", (), True, stands_for=("search_memories_tool",)
    ),
    LiveToolSpec(
        "list_sms_tool", "sms", "sms", (), True, stands_for=("list_sms_tool", "search_sms_tool")
    ),
)
NATIVE_PARAMETERS: Final[dict[str, tuple[LiveToolParameter, ...]]] = {
    "recall_memories": (
        LiveToolParameter(
            name="query",
            type="string",
            description="What the person is asking about, in a few words.",
            required=True,
        ),
    ),
    "list_sms_tool": tuple(
        LiveToolParameter(name=name, type="string", description=description, required=False)
        for name, description in (
            (
                "query",
                "Optional literal words to search in SMS bodies; omit to list latest messages.",
            ),
            (
                "sender",
                "Exact raw sender name or phone number; resolve an unambiguous contact first.",
            ),
            ("from_ts", "Optional inclusive start as timezone-aware ISO 8601."),
            ("to_ts", "Optional exclusive end as timezone-aware ISO 8601."),
        )
    ),
}
