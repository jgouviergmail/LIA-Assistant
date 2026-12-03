"""Verify lab receipts after restarting both disposable database containers."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
from pathlib import Path
from uuid import uuid4

import asyncpg
import redis.asyncio as redis
from run_protocols import attempt


async def main() -> None:
    """Existing operations never reach the fake provider after actual server restarts."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--postgres-port", type=int, required=True)
    parser.add_argument("--redis-port", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = json.loads(args.output.read_text(encoding="utf-8"))
    pool = await asyncpg.create_pool(
        host="127.0.0.1",
        port=args.postgres_port,
        user="stream_proof",
        password="disposable_stream_proof",
        database="stream_proof",
        min_size=1,
        max_size=2,
        timeout=5,
    )
    try:
        async with redis.Redis(host="127.0.0.1", port=args.redis_port) as cache:
            assert await cache.dbsize() == 0
            assert (await cache.info("server"))["run_id"] != report["redis"]["run_id"]
            async with pool.acquire() as connection:
                rows = await connection.fetch("SELECT * FROM proof_receipts")
            assert rows and {row["state"] for row in rows} >= {"succeeded", "admitted", "unknown"}

            async def forbidden_provider() -> str:
                raise AssertionError("Restart caused a forbidden generation")

            for row in rows:
                assert (
                    await attempt(
                        pool,
                        cache,
                        row["account_id"],
                        row["request_id"],
                        row["digest"],
                        forbidden_provider,
                    )
                    == row["state"]
                )
            # Model a restored Redis coordination record from the preceding process.
            old = {
                "epoch": "restored",
                "run_id": report["redis"]["run_id"],
                "ready": 0,
                "next_at": 0,
                "jobs": {},
                "calls": {},
                "queue": [],
            }
            await cache.set("stream:lab:admission", json.dumps(old), ex=86400)
            script = Path(__file__).with_name("admission.lua").read_text(encoding="utf-8")
            state = json.loads(
                await cache.eval(
                    script,
                    1,
                    "stream:lab:admission",
                    "acquire",
                    "restored",
                    "a",
                    "owner-a",
                    "call",
                    str(uuid4()),
                )
            )
            assert state["status"] == "quarantine" and state["epoch"] != "restored"
        report["restart"] = {
            "checks": [
                "actual_postgres_restart_preserves_all_receipts",
                "actual_redis_restart_loses_answers_without_replay",
                "restored_old_redis_process_record_enters_quarantine",
            ],
            "receipts_replayed": len(rows),
            "provider_calls": 0,
        }
        report["harness_sha256"] = {
            path.name: hashlib.sha256(path.read_bytes()).hexdigest()
            for path in Path(__file__).parent.iterdir()
            if path.suffix in (".py", ".lua")
        }
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report["restart"]))
    finally:
        await pool.close()


if __name__ == "__main__":
    asyncio.run(main())
