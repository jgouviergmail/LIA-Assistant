"""Source-proven native draft fixtures, using the production credential fingerprint."""

from collections.abc import AsyncIterator, Callable, Mapping, Sequence
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from copy import deepcopy
from unittest.mock import AsyncMock, MagicMock

from src.domains.agents.draft_source import capture_source_destination, capture_source_target
from src.domains.agents.drafts.models import Draft, DraftType
from src.domains.agents.drafts.preview_renderer import render_confirmation_card
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.agents.tools.react_tool_wrapper import compose_tool_message
from src.domains.connectors.active_client import ActiveClient
from src.domains.connectors.models import ConnectorType
from src.domains.connectors.schemas import ConnectorCredentials


def source_client(provider: ConnectorType, **answers: object) -> MagicMock:
    """An external client double with a real declared provider and credential identity."""
    return MagicMock(
        connector_type=provider,
        credentials=ConnectorCredentials(
            access_token="synthetic", account_binding="fixture-account"
        ),
        close=AsyncMock(),
        **answers,
    )


def source_content(
    client: MagicMock,
    content: Mapping[str, object],
    *,
    item_id: str | None = None,
    dependencies: Sequence[str] = (),
) -> dict[str, object]:
    """Capture proof from the fixture's actual client before a real executor receives it."""
    provider = client.connector_type
    assert isinstance(provider, ConnectorType)
    source = (
        capture_source_target(client, provider, item_id=item_id)
        if item_id is not None
        else capture_source_destination(client, provider)
    )
    return {
        **content,
        "source_target": source.model_dump(mode="json"),
        "source_dependencies": [
            capture_source_target(client, provider, item_id=record).model_dump(mode="json")
            for record in dependencies
        ],
    }


def opened_source(
    client: MagicMock,
) -> Callable[..., AbstractAsyncContextManager[ActiveClient]]:
    """Replace only the external account lookup, keeping source checking and closure real."""

    @asynccontextmanager
    async def opened(*args: object, **kwargs: object) -> AsyncIterator[ActiveClient]:
        provider = client.connector_type
        assert isinstance(provider, ConnectorType)
        try:
            yield ActiveClient(client, provider, None)
        finally:
            await client.close()

    return opened


def assert_private_draft_sources(output: UnifiedToolOutput) -> None:
    """Real card/model projections hide proof while the checkpoint retains it unchanged."""
    item = next(iter(output.registry_updates.values()))
    content = item.payload["content"]
    before = deepcopy(content)
    draft = Draft(type=DraftType(output.metadata["draft_type"]), content=content)
    restored = Draft.model_validate_json(draft.model_dump_json())
    assert restored == draft
    texts = [compose_tool_message(output, tool_name="synthetic_draft")]
    texts.extend(
        render_confirmation_card(restored, language)
        for language in ("en", "fr", "de", "es", "it", "zh-CN")
    )
    for text in texts:
        assert "source_target" not in text and "source_dependencies" not in text
        for proof in [content["source_target"], *content.get("source_dependencies", [])]:
            assert proof["source_binding"] not in text
    assert content == before
