"""
Redis cache for Google Contacts data.
Reduces API calls and improves response time for frequent queries.

V2 Features (Freshness Transparency):
- Metadata wrapper with cached_at timestamp (ISO 8601 UTC)
- Returns (data, from_cache, cached_at, cache_age_seconds) tuple
- Precise cache age calculation for UX transparency
"""

import json
from typing import Any
from uuid import UUID

import redis.asyncio as aioredis
import structlog

from src.core.config import get_settings
from src.core.constants import CONTACTS_DIRECTORY_SHAPE

from .base import (
    create_cache_entry,
    make_resource_key,
    make_search_key,
    parse_cache_entry,
    record_cache_miss,
)

logger = structlog.get_logger(__name__)
settings = get_settings()


class ContactsCache:
    """
    Redis-based cache for Google Contacts queries.

    Cache strategies:
    - List contacts: 5 min TTL (relatively stable data)
    - Search contacts: 3 min TTL (query-specific)
    - Contact details: 5 min TTL (specific person data)

    Cache invalidation:
    - Manual invalidation on contact create/update/delete (future)
    - Automatic TTL expiration
    """

    def __init__(self, redis_client: aioredis.Redis, *, source_binding: str | None = None) -> None:
        """
        Initialize contacts cache.

        Args:
            redis_client: Redis async client.
            source_binding: Opaque provider account; empty disables record caches.
        """
        self.redis = redis_client
        self._source_binding = source_binding

    def for_source(self, binding: str) -> ContactsCache:
        """A view sharing the pool but never another provider account's records."""
        return ContactsCache(self.redis, source_binding=binding)

    def _source_key(self, key: str) -> str:
        """Keep the registered family and account prefix for purge/invalidation."""
        return f"{key}:source:{self._source_binding}" if self._source_binding is not None else key

    def _make_list_key(self, user_id: UUID, request: str) -> str:
        """Generate cache key for list_contacts: the account AND the request read.

        A page read with a few fields, or a few people, must never answer a
        request for more: the request's identity (its fields, its page size)
        is hashed into the key, under the family prefix every invalidation
        pattern (``contacts_list:{user_id}:*``) already reaches.
        """
        return self._source_key(make_search_key("contacts_list", user_id, request))

    def _make_search_key(self, user_id: UUID, query: str) -> str:
        """
        Generate cache key for search_contacts.

        Args:
            user_id: User UUID.
            query: Search query string.

        Returns:
            Cache key with query hash.
        """
        return self._source_key(make_search_key("contacts_search", user_id, query))

    def _make_details_key(self, user_id: UUID, resource_name: str) -> str:
        """Generate cache key for get_contact_details."""
        return self._source_key(make_resource_key("contacts_details", user_id, resource_name))

    def _make_directory_key(self, user_id: UUID, provider: str, max_contacts: int) -> str:
        """Generate cache key for the whole directory (``clients/contact_directory``).

        The key names the shape of the persons it holds: a book cached in an older shape is
        never read as one in the current shape.
        """
        return make_resource_key(
            "contacts_directory",
            user_id,
            f"{provider}:{max_contacts}:{CONTACTS_DIRECTORY_SHAPE}",
        )

    def _make_directory_stamp_key(self, user_id: UUID, provider: str, max_contacts: int) -> str:
        """The small key beside the directory: its version and cut, never its persons."""
        return make_resource_key(
            "contacts_directory",
            user_id,
            f"{provider}:{max_contacts}:{CONTACTS_DIRECTORY_SHAPE}:stamp",
        )

    async def get_directory_stamp(
        self, user_id: UUID, provider: str, max_contacts: int
    ) -> dict[str, Any] | None:
        """The directory's stamp (``{"version", "truncated"}``), or None.

        Args:
            user_id: User UUID.
            provider: The contacts connector's type value.
            max_contacts: The cap the directory was read under.

        Returns:
            The stamp, or None on a miss or an unreadable entry.
        """
        key = self._make_directory_stamp_key(user_id, provider, max_contacts)
        try:
            cached = await self.redis.get(key)
            if cached:
                stamp = json.loads(cached)
                if isinstance(stamp, dict):
                    return stamp
            return None
        except Exception as e:
            logger.warning(
                "contacts_cache_get_failed",
                cache_type="directory_stamp",
                user_id=str(user_id),
                error_type=type(e).__name__,
            )
            return None

    async def get_directory(
        self, user_id: UUID, provider: str, max_contacts: int
    ) -> dict[str, Any] | None:
        """The cached directory (``{"persons", "truncated", "version"}``), or None.

        Args:
            user_id: User UUID.
            provider: The contacts connector's type value.
            max_contacts: The cap the directory was read under.

        Returns:
            The cached payload, or None on a miss or an unreadable entry.
        """
        key = self._make_directory_key(user_id, provider, max_contacts)
        try:
            cached = await self.redis.get(key)
            if cached:
                result = parse_cache_entry(cached, "contacts_directory", {"user_id": str(user_id)})
                if result.from_cache and isinstance(result.data, dict):
                    return result.data
            record_cache_miss("contacts_directory")
            return None
        except Exception as e:
            logger.warning(
                "contacts_cache_get_failed",
                cache_type="directory",
                user_id=str(user_id),
                error_type=type(e).__name__,
            )
            return None

    async def set_directory(
        self, user_id: UUID, provider: str, max_contacts: int, data: dict[str, Any]
    ) -> None:
        """Cache the whole directory with the contact list's TTL.

        Args:
            user_id: User UUID.
            provider: The contacts connector's type value.
            max_contacts: The cap the directory was read under.
            data: ``{"persons": [...], "truncated": bool}``.
        """
        ttl_seconds = settings.contacts_cache_list_ttl_seconds
        key = self._make_directory_key(user_id, provider, max_contacts)
        stamp = {"version": data.get("version"), "truncated": bool(data.get("truncated"))}
        try:
            await self.redis.set(
                key, json.dumps(create_cache_entry(data, ttl_seconds)), ex=ttl_seconds
            )
            # Written AFTER the book: a stamp never names a version not yet stored.
            await self.redis.set(
                self._make_directory_stamp_key(user_id, provider, max_contacts),
                json.dumps(stamp),
                ex=ttl_seconds,
            )
        except Exception as e:
            logger.warning(
                "contacts_cache_set_failed",
                cache_type="directory",
                user_id=str(user_id),
                error_type=type(e).__name__,
            )

    async def get_list(
        self, user_id: UUID, *, request: str
    ) -> tuple[dict[str, Any] | None, bool, str | None, int | None]:
        """
        Get cached list of contacts with metadata.

        Args:
            user_id: User UUID.
            request: The listing request's identity (fields read, page size).

        Returns:
            Tuple of (data, from_cache, cached_at, cache_age_seconds):
            - data: Cached contacts data or None if not found
            - from_cache: True if cache hit, False if miss
            - cached_at: ISO 8601 timestamp when cached (UTC), or None
            - cache_age_seconds: Age of cache in seconds, or None

        Example:
            >>> data, from_cache, cached_at, age = await cache.get_list(user_id, request=key)
            >>> if from_cache:
            >>>     print(f"Cache hit (age: {age}s)")
        """
        if self._source_binding == "":
            return None, False, None, None
        key = self._make_list_key(user_id, request)
        try:
            cached = await self.redis.get(key)
            if cached:
                result = parse_cache_entry(cached, "contacts_list", {"user_id": str(user_id)})
                if result.from_cache:
                    logger.debug(
                        "contacts_cache_hit",
                        cache_type="list",
                        user_id=str(user_id),
                        cache_age_seconds=result.cache_age_seconds,
                    )
                    return result.as_tuple()

            logger.debug("contacts_cache_miss", cache_type="list", user_id=str(user_id))
            record_cache_miss("contacts_list")
            return None, False, None, None

        except Exception as e:
            logger.warning(
                "contacts_cache_get_failed",
                cache_type="list",
                user_id=str(user_id),
                error=str(e),
            )
            return None, False, None, None

    async def set_list(
        self,
        user_id: UUID,
        data: dict[str, Any],
        *,
        request: str,
        ttl_seconds: int | None = None,
    ) -> None:
        """
        Cache list of contacts with metadata wrapper (V2 format).

        Args:
            user_id: User UUID.
            data: Contacts data to cache.
            request: The listing request's identity (fields read, page size).
            ttl_seconds: Time-to-live in seconds (default 5 min).
        """
        if ttl_seconds is None:
            ttl_seconds = settings.contacts_cache_list_ttl_seconds

        if self._source_binding == "":
            return
        key = self._make_list_key(user_id, request)
        try:
            cache_entry = create_cache_entry(data, ttl_seconds)
            await self.redis.set(key, json.dumps(cache_entry), ex=ttl_seconds)
            logger.debug(
                "contacts_cache_set",
                cache_type="list",
                user_id=str(user_id),
                ttl_seconds=ttl_seconds,
            )

        except Exception as e:
            logger.warning(
                "contacts_cache_set_failed",
                cache_type="list",
                user_id=str(user_id),
                error=str(e),
            )

    async def get_search(
        self, user_id: UUID, query: str
    ) -> tuple[dict[str, Any] | None, bool, str | None, int | None]:
        """
        Get cached search results with metadata.

        Args:
            user_id: User UUID.
            query: Search query string.

        Returns:
            Tuple of (data, from_cache, cached_at, cache_age_seconds).
        """
        if self._source_binding == "":
            return None, False, None, None
        key = self._make_search_key(user_id, query)
        try:
            cached = await self.redis.get(key)
            if cached:
                result = parse_cache_entry(
                    cached,
                    "contacts_search",
                    {"user_id": str(user_id), "query_preview": query[:20]},
                )
                if result.from_cache:
                    logger.debug(
                        "contacts_cache_hit",
                        cache_type="search",
                        user_id=str(user_id),
                        query_preview=query[:20],
                        cache_age_seconds=result.cache_age_seconds,
                    )
                    return result.as_tuple()

            logger.debug(
                "contacts_cache_miss",
                cache_type="search",
                user_id=str(user_id),
                query_preview=query[:20],
            )
            record_cache_miss("contacts_search")
            return None, False, None, None

        except Exception as e:
            logger.warning(
                "contacts_cache_get_failed",
                cache_type="search",
                user_id=str(user_id),
                error=str(e),
            )
            return None, False, None, None

    async def set_search(
        self, user_id: UUID, query: str, data: dict[str, Any], ttl_seconds: int | None = None
    ) -> None:
        """
        Cache search results with metadata wrapper (V2 format).

        Args:
            user_id: User UUID.
            query: Search query string.
            data: Search results to cache.
            ttl_seconds: Time-to-live in seconds (default 3 min).
        """
        if ttl_seconds is None:
            ttl_seconds = settings.contacts_cache_search_ttl_seconds

        if self._source_binding == "":
            return
        key = self._make_search_key(user_id, query)
        try:
            cache_entry = create_cache_entry(data, ttl_seconds)
            await self.redis.set(key, json.dumps(cache_entry), ex=ttl_seconds)
            logger.debug(
                "contacts_cache_set",
                cache_type="search",
                user_id=str(user_id),
                query_preview=query[:20],
                ttl_seconds=ttl_seconds,
            )

        except Exception as e:
            logger.warning(
                "contacts_cache_set_failed",
                cache_type="search",
                user_id=str(user_id),
                error=str(e),
            )

    async def get_details(
        self, user_id: UUID, resource_name: str
    ) -> tuple[dict[str, Any] | None, bool, str | None, int | None]:
        """
        Get cached contact details with metadata.

        Args:
            user_id: User UUID.
            resource_name: Google resource name (e.g., people/c123...).

        Returns:
            Tuple of (data, from_cache, cached_at, cache_age_seconds).
        """
        if self._source_binding == "":
            return None, False, None, None
        key = self._make_details_key(user_id, resource_name)
        try:
            cached = await self.redis.get(key)
            if cached:
                result = parse_cache_entry(
                    cached,
                    "contacts_details",
                    {"user_id": str(user_id), "resource_name": resource_name},
                )
                if result.from_cache:
                    logger.debug(
                        "contacts_cache_hit",
                        cache_type="details",
                        user_id=str(user_id),
                        resource_name=resource_name,
                        cache_age_seconds=result.cache_age_seconds,
                    )
                    return result.as_tuple()

            logger.debug(
                "contacts_cache_miss",
                cache_type="details",
                user_id=str(user_id),
                resource_name=resource_name,
            )
            record_cache_miss("contacts_details")
            return None, False, None, None

        except Exception as e:
            logger.warning(
                "contacts_cache_get_failed",
                cache_type="details",
                user_id=str(user_id),
                error=str(e),
            )
            return None, False, None, None

    async def set_details(
        self,
        user_id: UUID,
        resource_name: str,
        data: dict[str, Any],
        ttl_seconds: int | None = None,
    ) -> None:
        """
        Cache contact details with metadata wrapper (V2 format).

        Args:
            user_id: User UUID.
            resource_name: Google resource name.
            data: Contact details to cache.
            ttl_seconds: Time-to-live in seconds (default 5 min).
        """
        if ttl_seconds is None:
            ttl_seconds = settings.contacts_cache_details_ttl_seconds

        if self._source_binding == "":
            return
        key = self._make_details_key(user_id, resource_name)
        try:
            cache_entry = create_cache_entry(data, ttl_seconds)
            await self.redis.set(key, json.dumps(cache_entry), ex=ttl_seconds)
            logger.debug(
                "contacts_cache_set",
                cache_type="details",
                user_id=str(user_id),
                resource_name=resource_name,
                ttl_seconds=ttl_seconds,
            )

        except Exception as e:
            logger.warning(
                "contacts_cache_set_failed",
                cache_type="details",
                user_id=str(user_id),
                error=str(e),
            )

    async def invalidate_user(self, user_id: UUID) -> None:
        """
        Invalidate all cached data for a user.

        Args:
            user_id: User UUID.

        Note:
            Use when contact data changes (create/update/delete operations).
        """
        patterns = [
            f"contacts_list:{user_id}",
            f"contacts_list:{user_id}:*",
            f"contacts_search:{user_id}:*",
            f"contacts_details:{user_id}:*",
            f"contacts_directory:{user_id}:*",
        ]

        invalidated_count = 0
        for pattern in patterns:
            try:
                # For exact keys
                if "*" not in pattern:
                    deleted = await self.redis.delete(pattern)
                    invalidated_count += deleted
                else:
                    # For wildcard patterns, scan and delete
                    cursor = 0
                    while True:
                        cursor, keys = await self.redis.scan(
                            cursor, match=pattern, count=settings.redis_scan_count
                        )
                        if keys:
                            deleted = await self.redis.delete(*keys)
                            invalidated_count += deleted
                        if cursor == 0:
                            break

            except Exception as e:
                logger.warning(
                    "contacts_cache_invalidate_failed",
                    user_id=str(user_id),
                    pattern=pattern,
                    error=str(e),
                )

        logger.info(
            "contacts_cache_invalidated",
            user_id=str(user_id),
            invalidated_count=invalidated_count,
        )
