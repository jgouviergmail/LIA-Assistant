"""
Helper functions for the Interests domain.

Provides shared utilities for:
- Embedding generation for topics
- Reading a person's own connector keys, the one door every search source asks
- Anchoring a topic locally (« near {city} this week »)
"""

from uuid import UUID

from src.core.i18n import resolve_language
from src.domains.connectors.models import ConnectorType
from src.infrastructure.observability.logging import get_logger

logger = get_logger(__name__)


class ConnectorKeyUnreadable(Exception):
    """A person's connector key could not be read: never « they have none » (ADR-303).

    Attributes:
        connector_type: The connector whose key could not be read.
    """

    def __init__(self, connector_type: ConnectorType) -> None:
        """Name the connector; the cause travels as ``__cause__``.

        Args:
            connector_type: The connector whose key could not be read.
        """
        super().__init__(f"the {connector_type.value} key could not be read")
        self.connector_type = connector_type


async def read_connector_api_key(user_id: str, connector_type: ConnectorType) -> str | None:
    """A person's own API key for a connector, or None when they have none to use.

    The one door every search source reads a key through (ADR-407). Three answers
    kept apart: a key; no key (none configured, not active, or revoked by the person
    or an administrator); and a read that failed, which RAISES — read as « no key »,
    an outage would send the search elsewhere in silence.

    Args:
        user_id: The account (UUID as a string).
        connector_type: The connector.

    Returns:
        The key, or None when the person has none to use.

    Raises:
        ConnectorKeyUnreadable: The read failed (the store, the decryption).
    """
    from src.domains.connectors.errors import ConnectorRevokedError
    from src.domains.connectors.service import ConnectorService
    from src.infrastructure.database import get_db_context

    try:
        async with get_db_context() as db:
            credentials = await ConnectorService(db).get_api_key_credentials(
                user_id=UUID(user_id), connector_type=connector_type
            )
    except ConnectorRevokedError:
        return None
    except Exception as error:
        raise ConnectorKeyUnreadable(connector_type) from error
    return credentials.api_key if credentials is not None and credentials.api_key else None


async def get_connector_api_key(user_id: str, connector_type: ConnectorType) -> str | None:
    """The radio's tolerant reading of a person's key: a failed read is read as none.

    The radio picks its listener's search from it and has no « could not look » of
    its own; the failure is logged where it is turned into an absence.

    Args:
        user_id: The account (UUID as a string).
        connector_type: The connector.

    Returns:
        The key, or None when the person has none — or when it could not be read.
    """
    try:
        return await read_connector_api_key(user_id, connector_type)
    except ConnectorKeyUnreadable as error:
        logger.warning(
            "connector_api_key_unreadable",
            user_id=user_id,
            connector_type=connector_type.value,
            error_type=type(error.__cause__).__name__,
        )
        return None


# Locality suffixes for locally-anchored interest content (P9, Lot 6).
# Appended to the localized search query when a city is resolved and the
# INTERESTS_LOCAL_ANCHOR_ENABLED flag is on ("jazz near Lyon this week").
LOCALITY_SUFFIX_TEMPLATES: dict[str, str] = {
    "fr": " près de {locality} cette semaine",
    "en": " near {locality} this week",
    "es": " cerca de {locality} esta semana",
    "de": " in der Nähe von {locality} diese Woche",
    "it": " vicino a {locality} questa settimana",
    "zh-CN": "，{locality}附近，本周",
}


def anchor_topic_locally(topic: str, user_language: str, locality: str | None) -> str:
    """Append the localized "near {city} this week" suffix to a topic (P9).

    Identity when ``locality`` is None. Applied ONCE by the story finder, so
    every source searches the same words.
    """
    if not locality:
        return topic
    suffix = LOCALITY_SUFFIX_TEMPLATES[resolve_language(user_language)]
    return topic + suffix.format(locality=locality)


async def generate_interest_embedding(text: str) -> list[float] | None:
    """Generate embedding for interest topic or content.

    Used for semantic deduplication of interests.
    Shared by:
    - Manual interest creation (router.py)
    - Automatic interest extraction (extraction_service.py)

    All callers run on async paths, so this uses the native async embedding
    API (a blocking HTTP call here would freeze the event loop).

    Args:
        text: Topic or content text to embed.

    Returns:
        Embedding vector, or None if generation fails.

    Example:
        >>> embedding = await generate_interest_embedding("machine learning")
        >>> if embedding:
        ...     print(f"Generated {len(embedding)}-dim embedding")
    """
    try:
        from src.domains.interests.embedding import get_interest_embeddings

        embeddings = get_interest_embeddings()
        # Use aembed_documents for storage (task_type=RETRIEVAL_DOCUMENT with Gemini)
        results = await embeddings.aembed_documents([text])
        return results[0] if results else None
    except Exception as e:
        logger.warning(
            "interest_embedding_generation_failed",
            text_length=len(text) if text else 0,
            error=str(e),
            error_type=type(e).__name__,
        )
        return None
