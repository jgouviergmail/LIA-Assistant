"""The documented System One request, as the campaign sends it.

Bounded concurrency (the public endpoint rate-limits past a handful of concurrent
requests), the vendor's own retry policy for 408 / 429 / 529 / 5xx, every billed
request settled in the instance ledger, and the RAW answers returned: a Choice's
probabilities, a Noul, a Score with its levels.
"""

from __future__ import annotations

import asyncio
import json
import random
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import httpx

from scripts.jev_semantic.engines import SURFACE, SpendLedger

ENDPOINT = "https://api.typesafe.ai/v1/systemone"
MAX_ATTEMPTS = 5
REQUEST_TIMEOUT_SECONDS = 30.0
RETRY_STATUSES = frozenset({408, 429, 529}) | frozenset(range(500, 600))
THROTTLE_STATUSES = frozenset({429, 529})
DETAIL_MAX_CHARS = 400

Spec = dict[str, Any]


@dataclass
class Reply:
    """What one request returned: raw answers and the facts of its transport."""

    answers: dict[str, dict[str, Any]] = field(default_factory=dict)
    model: str | None = None
    tokens_in: int = 0
    tokens_out: int = 0
    cost_eur: float = 0.0
    latency_ms: float = 0.0
    attempts: int = 0
    throttled: int = 0
    error: str | None = None
    detail: str | None = None


class Engine:
    """One keep-alive client, a concurrency gate and the instance ledger."""

    def __init__(self, ledger: SpendLedger, concurrency: int = 4, model: str | None = None) -> None:
        self.ledger = ledger
        self.concurrency = concurrency
        #: A model named on the command line, to compare two versions on the same states.
        self.model_override = model
        self.config: Any = None
        self._http: httpx.AsyncClient | None = None
        self._gate = asyncio.Semaphore(concurrency)

    async def __aenter__(self) -> Engine:
        from src.domains.llm_config.jev_registry import JevUsage
        from src.domains.llm_config.jev_settings import read_configuration
        from src.infrastructure.database import get_db_context
        from src.infrastructure.database.registry import import_all_models
        from src.infrastructure.startup.caches import (
            init_config_caches,
            init_pricing_caches,
            init_redis,
        )

        import_all_models()
        await init_redis()
        await init_pricing_caches()
        await init_config_caches()
        # The deployment's decision model, key and tariff, read through the
        # application's own resolver (an existing usage's slot, switches ignored). A
        # model named on the command line goes through the same checks: one the
        # catalogue does not know or prices nowhere is refused before any paid call.
        async with get_db_context() as db:
            readiness, config = await read_configuration(
                db, JevUsage.MEMORY_REFERENCE_PRESENCE, model=self.model_override
            )
        if config is None:
            raise SystemExit(f"JEV is not ready on this deployment: {readiness}")
        self.config = config
        self._http = httpx.AsyncClient(
            limits=httpx.Limits(
                max_connections=self.concurrency * 2,
                max_keepalive_connections=self.concurrency * 2,
                keepalive_expiry=30.0,
            )
        )
        return self

    @property
    def model(self) -> str:
        """The model asked: the command line's, else the deployment's."""
        return str(self.config.model)

    async def __aexit__(self, *exc: object) -> None:
        if self._http is not None:
            await self._http.aclose()

    def describe(self) -> dict[str, object]:
        """What ran, for the evidence (no secret)."""
        return {
            "model": self.model,
            "concurrency": self.concurrency,
            "request": "documented System One: Choice, Noul and Score",
            "retries": f"up to {MAX_ATTEMPTS} attempts on 408, 429, 529 and 5xx",
        }

    def _upper_eur(self, body_bytes: int, questions: int) -> float:
        from src.infrastructure.cache.pricing_cache import get_cached_usd_eur_rate

        price = self.config.price
        # One token per byte in, 64 tokens out per question: deliberately pessimistic.
        usd = (
            body_bytes * float(price.input_price) + 64 * questions * float(price.output_price)
        ) / 1e6
        return usd * get_cached_usd_eur_rate()

    async def _charge(self, tokens_in: int, tokens_out: int) -> float:
        from src.domains.llm.pricing_service import token_cost_usd
        from src.domains.usage_limits.instance_spend import record_instance_llm_spend
        from src.infrastructure.cache.pricing_cache import get_cached_usd_eur_rate

        usd = token_cost_usd(self.config.price, tokens_in, tokens_out, 0, datetime.now(UTC))
        eur = usd * get_cached_usd_eur_rate()
        await record_instance_llm_spend(
            surface=SURFACE,
            model_name=self.model,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
        )
        self.ledger.add(eur)
        return eur

    @staticmethod
    def _delay(attempt: int, retry_after: str | None) -> float:
        """The vendor SDK's policy: the server's own delay, else a jittered doubling."""
        if retry_after is not None:
            try:
                return min(15.0, max(0.0, float(retry_after))) + random.random() * 0.25
            except ValueError:
                pass
        return min(8.0, 0.5 * 2.0**attempt) * (1 - 0.25 * random.random())

    async def ask(self, state: object, specs: dict[str, Spec]) -> Reply:
        """One request, every question answered or an error code; never raises on a refusal."""
        from src.infrastructure.llm.usage_guard import enforce_usage_limit

        assert self._http is not None
        body = json.dumps(
            {"state": state, "model": self.model, "questions": specs}, ensure_ascii=False
        ).encode("utf-8")
        headers = {
            "Authorization": f"Bearer {self.config.api_key.get_secret_value()}",
            "Content-Type": "application/json",
        }
        reply = Reply()
        self.ledger.check(self._upper_eur(len(body), len(specs)))
        await enforce_usage_limit(None, layer=SURFACE)
        for attempt in range(MAX_ATTEMPTS):
            reply.attempts = attempt + 1
            status: int | None = None
            payload: Any = None
            retry_after: str | None = None
            failure: str | None = None
            async with self._gate:
                started = time.perf_counter()
                try:
                    response = await self._http.post(
                        ENDPOINT, content=body, headers=headers, timeout=REQUEST_TIMEOUT_SECONDS
                    )
                    status = response.status_code
                    retry_after = response.headers.get("retry-after")
                    try:
                        payload = response.json()
                    except ValueError:
                        payload = None
                except httpx.TimeoutException:
                    failure = "timeout"
                except httpx.HTTPError:
                    failure = "transport_error"
                reply.latency_ms = (time.perf_counter() - started) * 1000
            usage = payload.get("usage") if isinstance(payload, dict) else None
            if isinstance(usage, dict):
                tokens_in = int(usage.get("input_tokens") or 0)
                tokens_out = int(usage.get("output_tokens") or 0)
                if tokens_in or tokens_out:
                    reply.tokens_in += tokens_in
                    reply.tokens_out += tokens_out
                    reply.cost_eur += await self._charge(tokens_in, tokens_out)
            if failure is None and status == 200 and isinstance(payload, dict):
                answers = payload.get("answers")
                if isinstance(answers, dict) and set(answers) == set(specs):
                    reply.answers = answers
                    reply.model = str(payload.get("model"))
                    reply.error = None
                    return reply
                reply.error = "answer_set"
                return reply
            reply.error = failure or f"http_{status}"
            if payload is not None:
                reply.detail = json.dumps(payload, ensure_ascii=False)[:DETAIL_MAX_CHARS]
            if status in THROTTLE_STATUSES:
                reply.throttled += 1
            if failure is None and status not in RETRY_STATUSES:
                return reply
            if attempt + 1 < MAX_ATTEMPTS:
                await asyncio.sleep(self._delay(attempt, retry_after))
        return reply
