"""The feed's tasks (ADR-422): the open tasks due today or tomorrow, on the person's days.

An update reads every list of the person's tasks provider through the dashboard's own door
(``briefing.fetchers.fetch_tasks``: every list, page after page, a list that fails leaving the
others and saying so) and keeps the open tasks due today or tomorrow; a display shows those still
due today or tomorrow on the person's wall. A task is keyed by its id and its due day: a task
moved to another day is new news. Offered while the person has a tasks provider connected; a card
opens the task in its list.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import ClassVar

from pydantic import BaseModel, ConfigDict, Field, JsonValue, ValidationError

from src.core.local_day import local_today
from src.domains.briefing.fetchers import fetch_tasks
from src.domains.feed.constants import FEED_TITLE_MAX_CHARS, FeedKind
from src.domains.feed.schemas import FeedCardDraft, FeedFact, FeedTarget
from src.domains.feed.sources.base import RemoteSource, SourceContext, SourceResult, capped
from src.domains.feed.sources.connected import connected
from src.domains.feed.sources.text import clipped

#: How many days after today a task's due day may fall: today and tomorrow.
_DAYS_AHEAD = 1


class KeptTask(BaseModel):
    """What an update keeps of one open task until the next."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str = Field(min_length=1, description="The provider's id of the task.")
    list_id: str | None = Field(description="Its list, where the Tools open it.")
    list_name: str | None = Field(description="The list's name, when it has one.")
    title: str = Field(description="What is to be done.")
    due: date = Field(description="The day it is due, on the person's wall.")


class KeptTasks(BaseModel):
    """An update's tasks, and whether a list could not be read whole."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    tasks: list[KeptTask] = Field(description="The open tasks due today or tomorrow.")
    partial: bool = Field(description="A list failed or held more than its pages.")


def _due_soon(due: date, today: date) -> bool:
    return today <= due <= today + timedelta(days=_DAYS_AHEAD)


def task_card(task: KeptTask) -> FeedCardDraft:
    """A task's card: what to do, the day it is due, its list."""
    return FeedCardDraft(
        kind=FeedKind.TASK,
        item_key=f"{task.id}:{task.due.isoformat()}",
        title=clipped(task.title, FEED_TITLE_MAX_CHARS) or "",
        facts=(
            FeedFact(
                label_key="task",
                values={"due": task.due.isoformat(), "list": task.list_name},
            ),
        ),
        target=FeedTarget(
            type="task",
            params={"id": task.id, **({"list_id": task.list_id} if task.list_id else {})},
        ),
    )


class TaskSource(RemoteSource):
    """The open tasks due today or tomorrow, across every list of the person's provider."""

    kind: ClassVar[FeedKind] = FeedKind.TASK

    async def available(self, ctx: SourceContext) -> bool:
        """Offered while the person has a tasks provider connected."""
        return await connected(ctx.user.id, "tasks")

    async def prepare(self, ctx: SourceContext) -> JsonValue:
        """The open tasks due today or tomorrow, read from the provider: kept until the next.

        Raises:
            ConnectorNotConfiguredError: No tasks provider.
            ConnectorAccessError: The provider could not be read.
        """
        data = await fetch_tasks(user=ctx.user, user_tz=ctx.zone, whole_page=True)
        today = local_today(ctx.now, ctx.zone)
        tasks = [
            KeptTask(
                id=item.id,
                list_id=item.list_id,
                list_name=item.list_name,
                title=item.title,
                due=date.fromisoformat(item.due_date_iso),
            )
            for item in data.items
            if item.id
            and item.due_date_iso
            and _due_soon(date.fromisoformat(item.due_date_iso), today)
        ]
        return KeptTasks(tasks=tasks, partial=data.partial).model_dump(mode="json")

    async def read(self, ctx: SourceContext, kept: JsonValue | None) -> SourceResult:
        """The kept tasks still due today or tomorrow; a partial read has no exact total."""
        try:
            answer = KeptTasks.model_validate(kept)
        except ValidationError:
            return SourceResult.unavailable(self.kind)
        today = local_today(ctx.now, ctx.zone)
        due = sorted(
            (task for task in answer.tasks if _due_soon(task.due, today)),
            key=lambda task: (task.due, task.title, task.id),
        )
        result = capped(self.kind, [task_card(task) for task in due], len(due), ctx.cap)
        if answer.partial:
            return SourceResult(
                kind=self.kind, status=result.status, cards=result.cards, total=None, truncated=True
            )
        return result
