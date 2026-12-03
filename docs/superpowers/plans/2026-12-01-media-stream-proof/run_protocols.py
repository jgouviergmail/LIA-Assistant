"""Disposable PostgreSQL/Redis proof; deliberately disconnected from the LIA runtime.

The provider is a counted local coroutine, not an LLM. No keys, user records, or
production services are read. Ports must name the two explicitly created lab containers.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import time
from collections.abc import Awaitable, Callable
from contextlib import suppress
from itertools import pairwise
from pathlib import Path
from uuid import UUID, uuid4

import asyncpg
import redis.asyncio as redis
from freshness_load import freshness_proof, load_proof

DDL = """
CREATE TABLE proof_accounts (id uuid PRIMARY KEY);
CREATE TABLE proof_receipts (
    account_id uuid NOT NULL REFERENCES proof_accounts(id) ON DELETE CASCADE,
    request_id uuid NOT NULL,
    digest text NOT NULL,
    owner uuid NOT NULL,
    run_id uuid NOT NULL UNIQUE,
    state text NOT NULL CHECK (state IN ('admitted','succeeded','failed','unknown')),
    PRIMARY KEY (account_id, request_id)
);
"""


async def attempt(
    pool: asyncpg.Pool,
    cache: redis.Redis,
    account: UUID,
    request: UUID,
    digest: str,
    provider: Callable[[], Awaitable[str]],
    *,
    crash: str = "",
) -> str:
    """Commit admission before the counted effect; an existing row never calls it."""
    owner = uuid4()
    async with pool.acquire() as connection:
        async with connection.transaction():
            inserted = await connection.fetchval(
                "INSERT INTO proof_receipts VALUES ($1,$2,$3,$4,$5,'admitted') "
                "ON CONFLICT DO NOTHING RETURNING owner",
                account,
                request,
                digest,
                owner,
                uuid4(),
            )
            row = await connection.fetchrow(
                "SELECT digest,state FROM proof_receipts WHERE account_id=$1 AND request_id=$2",
                account,
                request,
            )
            assert row is not None
            if row["digest"] != digest:
                raise ValueError("request_identity_conflict")
    # There is no session, transaction, or SQL lock around the external wait.
    if inserted is None:
        return str(row["state"])
    if crash == "before_send":
        return "crashed_before_send"
    try:
        answer = await provider()
    except asyncio.CancelledError:
        closing = asyncio.create_task(settle(pool, account, request, owner, "unknown"))
        await asyncio.shield(closing)
        raise
    if crash == "after_send":
        return "crashed_after_send"
    await settle(pool, account, request, owner, "succeeded")
    if crash != "before_cache":
        await cache.set(f"answer:{account}:{request}", answer, ex=86400)
    return "succeeded"


async def settle(pool: asyncpg.Pool, account: UUID, request: UUID, owner: UUID, state: str) -> bool:
    """A late result may settle its own unknown receipt, never another owner's."""
    async with pool.acquire() as connection:
        result = await connection.execute(
            "UPDATE proof_receipts SET state=$5 WHERE account_id=$1 AND request_id=$2 "
            "AND owner=$3 AND state IN ('admitted',$4)",
            account,
            request,
            owner,
            "unknown",
            state,
        )
    return result == "UPDATE 1"


async def postgres_proof(port: int, cache: redis.Redis) -> dict[str, object]:
    """Exercise durable admission under races, loss of cache, cancellation, and crashes."""
    pool = await asyncpg.create_pool(
        host="127.0.0.1",
        port=port,
        user="stream_proof",
        password="disposable_stream_proof",
        database="stream_proof",
        min_size=1,
        max_size=12,
        timeout=5,
        server_settings={"application_name": "stream_closure_lab"},
    )
    checks: list[str] = []
    calls: list[str] = []
    try:
        async with pool.acquire() as connection:
            assert await connection.fetchval("SELECT current_database()") == "stream_proof"
            assert await connection.fetchval("SELECT current_user") == "stream_proof"
            await connection.execute("DROP TABLE IF EXISTS proof_receipts, proof_accounts")
            await connection.execute(DDL)
            settings = {
                name: await connection.fetchval(f"SHOW {name}")
                for name in ("server_version", "fsync", "synchronous_commit")
            }
            assert settings["fsync"] == settings["synchronous_commit"] == "on"
            account, other = uuid4(), uuid4()
            await connection.executemany(
                "INSERT INTO proof_accounts VALUES ($1)", [(account,), (other,)]
            )

        async def provider() -> str:
            """Count the logical generation and observe the actual database wait state."""
            calls.append("generation")
            async with pool.acquire() as connection:
                held = await connection.fetchval(
                    "SELECT count(*) FROM pg_stat_activity WHERE application_name='stream_closure_lab' "
                    "AND state='idle in transaction'"
                )
                assert held == 0
            await asyncio.sleep(0.02)
            return "synthetic answer"

        same = uuid4()
        results = await asyncio.gather(
            *(attempt(pool, cache, account, same, "facts-a", provider) for _ in range(64))
        )
        assert len(calls) == 1 and set(results) <= {"admitted", "succeeded"}
        checks.append("64_concurrent_deliveries_one_generation")
        await cache.flushdb()
        before = len(calls)
        assert await attempt(pool, cache, account, same, "facts-a", provider) == "succeeded"
        assert len(calls) == before
        checks.append("redis_loss_after_success_never_replays")
        try:
            await attempt(pool, cache, account, same, "different-facts", provider)
        except ValueError:
            checks.append("same_id_different_payload_refused")
        else:
            raise AssertionError("identity mismatch was accepted")
        await attempt(pool, cache, other, same, "facts-a", provider)
        assert len(calls) == before + 1
        checks.append("account_scoping_is_independent")
        for crash in ("before_send", "after_send", "before_cache"):
            request = uuid4()
            before = len(calls)
            await attempt(pool, cache, account, request, "facts", provider, crash=crash)
            await cache.flushdb()
            await asyncio.gather(
                *(attempt(pool, cache, account, request, "facts", provider) for _ in range(16))
            )
            assert len(calls) == before + (crash != "before_send")
            checks.append(f"{crash}_and_redis_loss_no_replay")
        request = uuid4()
        entered = asyncio.Event()
        release = asyncio.Event()

        async def blocked_provider() -> str:
            calls.append("held_generation")
            entered.set()
            await release.wait()
            return "late answer"

        task = asyncio.create_task(
            attempt(pool, cache, account, request, "facts", blocked_provider)
        )
        await entered.wait()
        await cache.flushdb()
        before = len(calls)
        assert await attempt(pool, cache, account, request, "facts", provider) == "admitted"
        async with pool.acquire() as connection:
            owner = await connection.fetchval(
                "SELECT owner FROM proof_receipts WHERE account_id=$1 AND request_id=$2",
                account,
                request,
            )
        assert not await settle(pool, account, request, uuid4(), "succeeded")
        assert await settle(pool, account, request, owner, "unknown")
        release.set()
        assert await task == "succeeded" and len(calls) == before
        checks.extend(
            (
                "lost_cache_during_generation_no_replay",
                "late_owner_can_settle_unknown",
                "foreign_owner_cannot_settle",
            )
        )
        entered.clear()
        release.clear()
        cancelled = uuid4()
        task = asyncio.create_task(
            attempt(pool, cache, account, cancelled, "facts", blocked_provider)
        )
        await entered.wait()
        task.cancel()
        # Await the deliberately cancelled task; cancellation itself is expected here.
        with suppress(asyncio.CancelledError):
            await task
        before = len(calls)
        assert await attempt(pool, cache, account, cancelled, "facts", provider) == "unknown"
        assert len(calls) == before
        checks.append("cancellation_is_unknown_not_retryable")
        await attempt(pool, cache, account, uuid4(), "facts", provider)
        assert len(calls) == before + 1
        checks.append("new_explicit_gesture_can_create_new_attempt")
        # A committed receipt is still present after independent connections are recycled.
        await pool.expire_connections()
        before = len(calls)
        assert await attempt(pool, cache, account, same, "facts-a", provider) == "succeeded"
        assert len(calls) == before
        checks.append("new_connections_read_durable_receipt")
        rolled_back = uuid4()
        async with pool.acquire() as connection:
            transaction = connection.transaction()
            await transaction.start()
            await connection.execute(
                "INSERT INTO proof_receipts VALUES ($1,$2,'facts',$3,$4,'admitted')",
                account,
                rolled_back,
                uuid4(),
                uuid4(),
            )
            await transaction.rollback()
        before = len(calls)
        await attempt(pool, cache, account, rolled_back, "facts", provider)
        assert len(calls) == before + 1
        checks.append("rolled_back_admission_has_no_effect_and_can_start")
        async with pool.acquire() as connection:
            await connection.execute("DELETE FROM proof_accounts WHERE id=$1", other)
            assert (
                await connection.fetchval(
                    "SELECT count(*) FROM proof_receipts WHERE account_id=$1", other
                )
                == 0
            )
        checks.extend(("account_deletion_cascades", "no_transaction_during_external_wait"))
        await pool.close()
        before = len(calls)
        try:
            await attempt(pool, cache, account, uuid4(), "facts", provider)
        except asyncpg.InterfaceError:
            assert len(calls) == before
            checks.append("unavailable_database_refuses_before_generation")
        else:
            raise AssertionError("closed database admitted a generation")
        # Counterexample for the former Redis-only authority.
        legacy_calls = 0
        for _ in range(2):
            if await cache.set("legacy-receipt", "owner", nx=True, ex=86400):
                legacy_calls += 1
            await cache.flushdb()
        assert legacy_calls == 2
        checks.append("redis_only_authority_mutant_duplicates_generation")
        return {
            "checks": checks,
            "postgres": settings,
            "synthetic_generations": len(calls),
            "legacy_mutant_generations": legacy_calls,
            "real_provider_calls": 0,
        }
    finally:
        await pool.close()


async def redis_proof(port: int) -> dict[str, object]:
    """Test atomic admission using four independent Redis clients and real Redis time."""
    clients = [
        redis.Redis(
            host="127.0.0.1",
            port=port,
            decode_responses=True,
            socket_connect_timeout=3,
            socket_timeout=3,
        )
        for _ in range(4)
    ]
    source = Path(__file__).with_name("admission.lua").read_text(encoding="utf-8")
    key = "stream:lab:admission"
    epoch = str(uuid4())
    checks: list[str] = []

    async def command(
        op: str,
        job: str = "a",
        owner: str = "owner-a",
        call: str = "",
        actor: int = 0,
        expected_epoch: str = "",
    ) -> dict[str, object]:
        raw = await clients[actor].eval(
            source, 1, key, op, expected_epoch or epoch, job, owner, call, str(uuid4())
        )
        return json.loads(raw)

    try:
        assert await clients[0].dbsize() == 0, "The laboratory Redis database must start empty"
        initialized = await command("init")
        assert initialized["status"] == "quarantine"
        epoch = str(initialized["epoch"])
        for job in ("a", "b", "c"):
            assert (await command("enqueue", job))["status"] == "queued"
        assert (await command("enqueue", "a"))["status"] == "joined"
        assert (await command("claim"))["status"] == "quarantine"
        await asyncio.sleep(11.02)
        assert (await command("claim", "b", "owner-b"))["status"] == "deferred"
        assert (await command("claim"))["status"] == "claimed"
        assert (await command("claim", "b", "owner-b"))["status"] == "claimed"
        assert (await command("claim", "c", "owner-c"))["status"] == "deferred"
        checks.extend(
            ("fifo_jobs", "two_builders_global", "same_key_joins", "cold_start_quarantine")
        )
        admissions: list[tuple[float, int]] = []
        inflight = 0
        peak = 0

        async def actor_attempt(index: int) -> None:
            nonlocal inflight, peak
            actor = index % 4
            job = "a" if index % 2 else "b"
            owner = f"owner-{job}"
            call = str(uuid4())
            while True:
                result = await command("acquire", job, owner, call, actor)
                if result["status"] == "granted":
                    admissions.append((float(result["now"]), int(result["count"])))
                    break
                assert result["status"] == "deferred"
                await asyncio.sleep(0.015)
            inflight += 1
            peak = max(peak, inflight)
            await asyncio.sleep(0.45)
            inflight -= 1
            assert (await command("release", job, owner, call, actor))["status"] == "released"

        await asyncio.gather(*(actor_attempt(index) for index in range(48)))
        admissions.sort()
        minimum_gap = min(b[0] - a[0] for a, b in pairwise(admissions))
        assert peak <= 4 and max(count for _, count in admissions) <= 4
        assert minimum_gap >= 0.125 - 1e-6
        assert (await command("finish", "a", "alien"))["status"] == "lost_owner"
        checks.extend(
            (
                "48_attempts_four_clients_global_four_slots",
                "eight_admissions_per_second_no_burst",
                "foreign_owner_cannot_release_job",
            )
        )
        # Lose every cached key while a permit exists. A new epoch waits beyond old call bounds.
        pending = await command("acquire", "a", "owner-a", "old-call")
        if pending["status"] == "deferred":
            await asyncio.sleep(0.13)
            pending = await command("acquire", "a", "owner-a", "old-call")
        assert pending["status"] == "granted"
        await asyncio.sleep(0.13)
        assert (await command("acquire", "a", "owner-a", "old-call-2"))["status"] == "granted"
        await asyncio.sleep(0.13)
        assert (await command("acquire", "a", "owner-a", "third-call"))["status"] == "deferred"
        checks.append("one_job_cannot_take_other_active_jobs_share")
        await clients[0].flushdb()
        reset = await command("acquire", "a", "owner-a", "old-call")
        new_epoch = str(reset["epoch"])
        assert new_epoch != epoch
        assert float(reset["ready"]) - float(pending["now"]) >= 11
        assert (await command("acquire", "a", "owner-a", "old-call"))["status"] == "lost_epoch"
        assert (await command("claim", expected_epoch=new_epoch))["status"] == "quarantine"
        checks.extend(
            (
                "redis_loss_quarantines_beyond_old_attempt_lifetime",
                "old_epoch_cannot_acquire",
                "old_actor_cannot_recreate_its_old_epoch",
            )
        )
        for index in range(64):
            assert (await command("enqueue", str(index), expected_epoch=new_epoch))[
                "status"
            ] == "queued"
        assert (await command("enqueue", "overflow", expected_epoch=new_epoch))[
            "status"
        ] == "queue_full"
        checks.append("queue_is_bounded_at_64")
        state = json.loads(await clients[0].get(key))
        state["queue"][0]["expires"] = 0
        await clients[0].set(key, json.dumps(state), ex=86400)
        assert (await command("enqueue", "overflow", expected_epoch=new_epoch))[
            "status"
        ] == "queued"
        checks.append("expired_queue_entry_releases_capacity")
        return {
            "checks": checks,
            "redis_version": (await clients[0].info("server"))["redis_version"],
            "run_id": (await clients[0].info("server"))["run_id"],
            "attempts": len(admissions),
            "clients": 4,
            "peak_inflight": peak,
            "minimum_admission_gap_seconds": minimum_gap,
            "quarantine_seconds": 11,
        }
    finally:
        await asyncio.gather(*(client.aclose() for client in clients))


async def main() -> None:
    """Run the models and isolated protocols; persist small, non-sensitive measurements."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--postgres-port", type=int, required=True)
    parser.add_argument("--redis-port", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    started = time.monotonic()
    result: dict[str, object] = {"freshness": freshness_proof(), "load": load_proof()}
    result["redis"] = await redis_proof(args.redis_port)
    async with redis.Redis(host="127.0.0.1", port=args.redis_port) as cache:
        result["postgres"] = await postgres_proof(args.postgres_port, cache)
    result["elapsed_seconds"] = round(time.monotonic() - started, 3)
    result["harness_sha256"] = {
        path.name: hashlib.sha256(path.read_bytes()).hexdigest()
        for path in Path(__file__).parent.iterdir()
        if path.suffix in (".py", ".lua")
    }
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "status": "passed",
                "output": str(args.output),
                "elapsed_seconds": result["elapsed_seconds"],
            }
        )
    )


if __name__ == "__main__":
    asyncio.run(main())
