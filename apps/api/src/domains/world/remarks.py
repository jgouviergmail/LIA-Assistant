"""The companion's remarks in the World, written by a model slot of their own.

One lot covers the companion's next stops — never the whole map — in the voice of
the personality the account chose and in its language. The browser names places by
identifiers from a closed vocabulary and the scene by three closed words; every
sentence the model reads comes from this server (the versioned prompt, the place
descriptions, the personality). Nothing personal is read and nothing is stored: the
lines live for the visit, in the browser.

The call enters the World's one accounted door, so it answers to the account's and
the instance's ceilings, is billed to the account and files a content-free decision
row. A refused, cut or malformed answer is a failure, never repaired: the authored
lines speak instead (ADR-365 amendment 2026-11-17).
"""

from functools import lru_cache
from typing import Final, Literal
from uuid import UUID

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from pydantic import Field, field_validator

from src.core.config import settings
from src.core.constants import (
    WORLD_REMARK_MAX_CHARACTERS,
    WORLD_REMARK_MAX_CHARACTERS_WIDE,
    WORLD_REMARKS_LOT_SIZE_MAX,
)
from src.core.i18n import get_language_name, normalize_language, resolve_language
from src.core.prompt_store import parse_prompt_sections, read_prompt_file
from src.domains.personalities.service import PersonalityService
from src.domains.world.messages import literal_text
from src.domains.world.translation import AccountedCall, AnswerRefused, accounted_translation
from src.domains.world.wire_models import StrictModel
from src.infrastructure.database.session import get_db_context

SLOT: Final = "world_companion_remarks"
PROMPT: Final = "world_companion_remarks_prompt"
PLACES: Final = "world_companion_places"
#: A short answer on the slot's own cap, filed under its own names.
REMARKS: Final = AccountedCall(
    slot=SLOT,
    layer="world_remarks",
    route="world_remarks",
    run_prefix="world_remarks_",
    max_tokens=None,
)
#: A line is one or two sentences: four UTF-8 bytes a character bound it amply.
_LINE_BYTES: Final = WORLD_REMARK_MAX_CHARACTERS * 4

TimeOfDay = Literal["morning", "day", "evening", "night"]
Weather = Literal["clear", "rain", "snow", "fog"]
Season = Literal["spring", "summer", "autumn", "winter"]


@lru_cache(maxsize=1)
def place_descriptions() -> dict[str, str]:
    """What stands at each place the companion may stop at, by the browser's own identifier.

    Returns:
        The descriptions of the versioned places file, in file order.
    """
    return dict(parse_prompt_sections(read_prompt_file(PLACES), 2))


class Scene(StrictModel):
    """What the World shows at the moment of the request."""

    time_of_day: TimeOfDay = Field(description="The part of the day the scene is lit for.")
    weather: Weather = Field(description="The sky over the scene.")
    season: Season = Field(description="The season the garden is dressed for.")


class RemarkRequest(StrictModel):
    """The companion's next stops and the scene around them."""

    places: list[str] = Field(
        min_length=1,
        max_length=WORLD_REMARKS_LOT_SIZE_MAX,
        description="Identifiers of the companion's next stops, each a known place, none twice.",
    )
    scene: Scene = Field(description="What the World shows right now.")

    @field_validator("places")
    @classmethod
    def known_places(cls, value: list[str]) -> list[str]:
        """Accept identifiers of the closed vocabulary only, each once.

        Args:
            value: The identifiers the browser sent.

        Returns:
            The same identifiers, in the order sent.

        Raises:
            ValueError: An identifier is unknown or repeated.
        """
        if len(set(value)) != len(value) or not set(value) <= place_descriptions().keys():
            raise ValueError("world_remarks_places")
        return value


class RemarkLot(StrictModel):
    """One line per place the model wrote for; a place left out keeps its authored line."""

    lines: dict[str, str] = Field(
        description="The written line of each place, keyed by the place identifier."
    )


class _PlaceBrief(StrictModel):
    id: str = Field(description="Identifier of the place, echoed back with its line.")
    there: str = Field(description="What stands at the place and what the companion does there.")


class _Record(StrictModel):
    """The whole data record the model reads."""

    personality: str = Field(description="How the companion speaks and behaves.")
    language: str = Field(description="Name of the language every line is written in.")
    scene: Scene = Field(description="What the World shows right now.")
    places: list[_PlaceBrief] = Field(description="The next places the companion stops at.")
    max_characters: int = Field(description="The longest a line may be.")


class _WrittenLine(StrictModel):
    place: str = Field(description="Identifier of the place the line is for.")
    text: str = Field(
        min_length=1,
        max_length=WORLD_REMARK_MAX_CHARACTERS,
        description="The line, as literal text.",
    )

    @field_validator("text")
    @classmethod
    def literal(cls, value: str) -> str:
        """Hold the line to bounded literal text, without repairing it."""
        return literal_text(value, chars=WORLD_REMARK_MAX_CHARACTERS, size=_LINE_BYTES)


class _WrittenLot(StrictModel):
    lines: list[_WrittenLine] = Field(
        max_length=WORLD_REMARKS_LOT_SIZE_MAX, description="At most one line per place asked."
    )


def line_bound(language_code: str) -> int:
    """The longest line the bubble shows whole in this language.

    Args:
        language_code: The canonical code of the language the lines are written in.

    Returns:
        How many characters a line may have: about half as many in a wide script.
    """
    if normalize_language(language_code) == "zh-CN":
        return WORLD_REMARK_MAX_CHARACTERS_WIDE
    return WORLD_REMARK_MAX_CHARACTERS


def remark_messages(
    request: RemarkRequest,
    *,
    personality: str,
    language: str,
    max_characters: int = WORLD_REMARK_MAX_CHARACTERS,
) -> list[BaseMessage]:
    """Build the static instruction and the one data record of a lot.

    Args:
        request: The places asked and the scene around them.
        personality: The prompt instruction of the personality the account chose.
        language: Name of the language of the lines.
        max_characters: The longest a line may be in that language (`line_bound`).

    Returns:
        The system instruction followed by the JSON record.
    """
    described = place_descriptions()
    record = _Record(
        personality=personality,
        language=language,
        scene=request.scene,
        places=[_PlaceBrief(id=place, there=described[place]) for place in request.places],
        max_characters=max_characters,
    )
    return [SystemMessage(read_prompt_file(PROMPT)), HumanMessage(record.model_dump_json())]


def parse_lot(
    raw: str, asked: tuple[str, ...], bound: int = WORLD_REMARK_MAX_CHARACTERS
) -> dict[str, str]:
    """Require strict lines, each for a place that was asked and none for the same place twice.

    Args:
        raw: The model's answer.
        asked: The identifiers the lot was asked for.
        bound: The longest a line may be in the lot's language (`line_bound`).

    Returns:
        The written line of each place the model wrote for.

    Raises:
        ValueError: The answer is malformed, names a place twice or one never asked, or
            holds a line longer than the bubble shows whole: it is never cut to fit.
    """
    lot = _WrittenLot.model_validate_json(raw)
    lines = {line.place: line.text for line in lot.lines}
    if len(lines) != len(lot.lines) or not lines.keys() <= set(asked):
        raise AnswerRefused("world_remarks_places")
    if any(len(text) > bound for text in lines.values()):
        raise AnswerRefused("world_remarks_line_length")
    return lines


async def _personality_of(user_id: UUID) -> str:
    """Read the voice the account chose on a session that closes before the model is called."""
    async with get_db_context() as db:
        return await PersonalityService(db).get_prompt_instruction_for_user(user_id)


def lot_refusal(request: RemarkRequest) -> str | None:
    """Say why a lot is refused before anything is read or spent, or None when it may run.

    Args:
        request: The lot asked.

    Returns:
        A stable refusal code, or None.
    """
    if len(request.places) > settings.world_remarks_lot_size:
        return "world_remarks_lot_size"
    return None


async def write_remarks(request: RemarkRequest, *, user_id: UUID, request_id: UUID) -> RemarkLot:
    """Write one lot of remarks for the account, in its voice and its language.

    Args:
        request: The companion's next stops and the scene.
        user_id: Account the lot is written for and billed to.
        request_id: Identifier of this attempt, for content-free accounting.

    Returns:
        The lines the model wrote.

    Raises:
        ValueError: The answer was cut, malformed or named a place never asked.
        TimeoutError: The slot's call bound expired.
    """
    asked = tuple(request.places)
    language = resolve_language()
    bound = line_bound(language)
    messages = remark_messages(
        request,
        personality=await _personality_of(user_id),
        language=get_language_name(language),
        max_characters=bound,
    )
    lines, _usage = await accounted_translation(
        messages,
        lambda raw: parse_lot(raw, asked, bound),
        user_id=user_id,
        request_id=request_id,
        call=REMARKS,
    )
    return RemarkLot(lines=lines)
