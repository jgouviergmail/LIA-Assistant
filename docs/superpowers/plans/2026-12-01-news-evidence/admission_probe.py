"""Disposable design experiment; no LIA implementation or provider calls.

Run only beside the isolated newsproof PostgreSQL container. The SQL models
financial admission and fencing, not the application schema or API.
"""

from __future__ import annotations

import asyncio
import json
import statistics
import time
from datetime import date
from decimal import Decimal
from itertools import permutations, product
from uuid import uuid4

import asyncpg

DAY = date(2026, 12, 1)
NEXT = date(2026, 12, 2)
LOCK = 76120109
CHARGE = "CASE WHEN c.state = 'settled' THEN c.actual WHEN c.state = 'cancelled' THEN 0 ELSE c.upper_bound END"
SCHEMA = """
CREATE SCHEMA proof_final;
CREATE TABLE proof_final.jobs (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 owner bigint NOT NULL, command text NOT NULL, lane text NOT NULL,
 fingerprint text NOT NULL, generation bigint NOT NULL DEFAULT 0,
 token uuid, state text NOT NULL DEFAULT 'queued', UNIQUE(owner, command)
);
CREATE TABLE proof_final.calls (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 job bigint REFERENCES proof_final.jobs(id) ON DELETE SET NULL, unit integer NOT NULL,
 owner bigint NOT NULL, lane text NOT NULL,
 billing_day date NOT NULL, state text NOT NULL DEFAULT 'planned',
 upper_bound bigint NOT NULL CHECK(upper_bound >= 0), actual bigint,
 UNIQUE(job, unit), CHECK(actual IS NULL OR actual >= 0)
);
CREATE INDEX calls_day ON proof_final.calls(billing_day) INCLUDE(owner,lane,state,upper_bound,actual);
CREATE INDEX jobs_owner ON proof_final.jobs(owner);
CREATE INDEX calls_open ON proof_final.calls(owner) INCLUDE(lane,state,upper_bound,actual)
 WHERE state IN ('planned','dispatched','unknown');
"""


async def reset(pool: asyncpg.Pool) -> None:
    async with pool.acquire() as db:
        await db.execute("TRUNCATE proof_final.calls,proof_final.jobs RESTART IDENTITY")


async def totals(db: asyncpg.Connection, owner: int, day: date) -> tuple[int, ...]:
    row = await db.fetchrow(f"""
        SELECT COALESCE(SUM({CHARGE}),0)::bigint AS total,
        COALESCE(SUM({CHARGE}) FILTER(WHERE c.owner=$1),0)::bigint AS own,
        COALESCE(SUM({CHARGE}) FILTER(WHERE c.lane<>'interactive'),0)::bigint AS auto,
        COALESCE(SUM({CHARGE}) FILTER(WHERE c.owner=$1 AND c.lane<>'interactive'),0)::bigint AS own_auto,
        COALESCE(SUM({CHARGE}) FILTER(WHERE c.lane='optional'),0)::bigint AS optional,
        COALESCE(SUM({CHARGE}) FILTER(WHERE c.owner=$1 AND c.lane='optional'),0)::bigint AS own_optional
        FROM proof_final.calls c
        WHERE (c.state='settled' AND c.billing_day=$2)
           OR c.state IN ('planned','dispatched','unknown')
    """, owner, day)
    return tuple(int(v) for v in row)


def allowed(amount: int, lane: str, values: tuple[int, ...], personal: int, instance: int) -> bool:
    total, own, auto, own_auto, optional, own_optional = values
    if total+amount > instance or own+amount > personal:
        return False
    if lane != "interactive" and (auto+amount > instance//2 or own_auto+amount > personal//2):
        return False
    return lane != "optional" or (optional+amount <= instance//10 and own_optional+amount <= personal//10)


async def admit(pool: asyncpg.Pool, owner: int, command: str, bounds: tuple[int, ...],
                lane: str = "interactive", personal: int = 100, instance: int = 100,
                day: date = DAY) -> tuple[str, int | None]:
    fingerprint = f"{bounds}:{lane}"
    async with pool.acquire() as db, db.transaction():
        await db.execute("SELECT pg_advisory_xact_lock($1)", LOCK)
        known = await db.fetchrow("SELECT id,fingerprint FROM proof_final.jobs WHERE owner=$1 AND command=$2", owner, command)
        if known:
            return ("existing" if known["fingerprint"] == fingerprint else "conflict", known["id"])
        if not allowed(sum(bounds), lane, await totals(db, owner, day), personal, instance):
            return "refused", None
        job = await db.fetchval("INSERT INTO proof_final.jobs(owner,command,lane,fingerprint) VALUES($1,$2,$3,$4) RETURNING id", owner, command, lane, fingerprint)
        await db.executemany("INSERT INTO proof_final.calls(job,unit,billing_day,upper_bound,owner,lane) VALUES($1,$2,$3,$4,$5,$6)", [(job,i,day,v,owner,lane) for i,v in enumerate(bounds)])
        return "admitted", job


async def claim(pool: asyncpg.Pool, job: int) -> tuple[str, int] | None:
    token = uuid4()
    async with pool.acquire() as db:
        row = await db.fetchrow("UPDATE proof_final.jobs SET token=$2,generation=generation+1,state='running' WHERE id=$1 AND state='queued' RETURNING generation", job, token)
        return (str(token), row["generation"]) if row else None


async def dispatch(pool: asyncpg.Pool, job: int, unit: int, token: str, fence: int, day: date = DAY) -> bool:
    async with pool.acquire() as db:
        result = await db.execute("""UPDATE proof_final.calls c SET state='dispatched' FROM proof_final.jobs j
          WHERE c.job=j.id AND j.id=$1 AND c.unit=$2 AND j.token=$3 AND j.generation=$4
          AND j.state='running' AND c.state='planned' AND c.billing_day=$5""", job, unit, __import__("uuid").UUID(token), fence, day)
        return result == "UPDATE 1"


async def settle(pool: asyncpg.Pool, job: int, unit: int, actual: int, received_day: date = DAY) -> bool:
    async with pool.acquire() as db:
        call_id = await db.fetchval("SELECT id FROM proof_final.calls WHERE job=$1 AND unit=$2",job,unit)
    return await settle_call(pool, call_id, actual, received_day)


async def settle_call(pool: asyncpg.Pool, call_id: int, actual: int, received_day: date) -> bool:
    # Financial closure is independent from permission to publish the content.
    async with pool.acquire() as db, db.transaction():
        await db.execute("SELECT pg_advisory_xact_lock($1)", LOCK)
        result = await db.execute("UPDATE proof_final.calls SET state='settled',actual=$2,billing_day=$3 WHERE id=$1 AND state IN ('dispatched','unknown')", call_id, actual, received_day)
        return result == "UPDATE 1"


async def rebase(pool: asyncpg.Pool, job: int, day: date, personal: int, instance: int) -> bool:
    async with pool.acquire() as db, db.transaction():
        await db.execute("SELECT pg_advisory_xact_lock($1)", LOCK)
        row = await db.fetchrow("SELECT owner,lane FROM proof_final.jobs WHERE id=$1 FOR UPDATE", job)
        # All outstanding commitments already count, including earlier days.
        # A day change revalidates the ceiling without charging the hold twice.
        if not allowed(0,row["lane"],await totals(db,row["owner"],day),personal,instance):
            return False
        await db.execute("UPDATE proof_final.calls SET billing_day=$2 WHERE job=$1 AND state='planned'",job,day)
        return True


def simulations() -> dict[str, object]:
    cost = Decimal("0.10")
    arrivals = list(permutations((1,2,3)))
    first_payer = [{owner: cost if owner == order[0] else Decimal(0) for owner in order} for order in arrivals]
    independent = [{owner: cost for owner in order} for order in arrivals]
    assert len({tuple(sorted(x.items())) for x in first_payer}) == 3
    assert len({tuple(sorted(x.items())) for x in independent}) == 1

    # Abstract exhaustive admission: all sequences of four lane/cost choices.
    # Check bounds independently of any SQL or timing implementation.
    sequences = 0
    for sequence in product((("interactive",1),("automatic",1),("optional",1),("interactive",3),("automatic",3),("optional",3)), repeat=4):
        total=auto=optional=0
        for lane, amount in sequence:
            values=(total,total,auto,auto,optional,optional)
            if allowed(amount,lane,values,10,10):
                total += amount
                auto += amount if lane != "interactive" else 0
                optional += amount if lane == "optional" else 0
            assert total <= 10 and auto <= 5 and optional <= 1
        sequences += 1

    # Euro tariffs are sensitivity inputs, not vendor prices. Inputs, output caps
    # and settled usage are stated separately, so a cheap bill is not a cheap bound.
    cases=[]
    for incoming,outgoing in ((Decimal("0.1"),Decimal("0.4")),(Decimal(1),Decimal(5)),(Decimal(3),Decimal(15))):
        def money(inp: int, out: int, reserve: bool = False) -> Decimal:
            return (inp*incoming+out*outgoing)/Decimal(1_000_000)*(Decimal("1.25") if reserve else 1)
        metadata_bound=money(3200,4096,True)
        metadata_bill=money(3200,3600)
        body_bound=money(2500,4096,True)
        body_bill=money(2500,2000)
        for policy in ("unprotected","protected"):
            spent=Decimal(0); meta=0; bodies=0
            for _ in range(10):
                ceiling=Decimal("0.25") if policy=="unprotected" else Decimal("0.125")
                if spent+metadata_bound>ceiling:
                    break
                spent+=metadata_bill; meta+=20
            for _ in range(10):
                if spent+body_bound>Decimal("0.25"):
                    break
                spent+=body_bill; bodies+=1
            cases.append({"input_eur_per_million":str(incoming),"output_eur_per_million":str(outgoing),"policy":policy,"notices_ready":meta,"bodies_ready":bodies,"spent_eur":str(spent),"body_reservation_eur":str(body_bound)})
    medium = [x for x in cases if x["input_eur_per_million"] == "1"]
    assert medium[1]["bodies_ready"] > medium[0]["bodies_ready"]
    assert medium[1]["notices_ready"] >= 20
    return {"arrival_permutations":len(arrivals),"first_payer_distinct_allocations":3,"owner_scoped_distinct_allocations":1,"admission_sequences":sequences,"quota_profiles":cases}


async def postgres_proof() -> dict[str, object]:
    pool = await asyncpg.create_pool(host="127.0.0.1",port=5432,user="postgres",password="news-proof-only",database="newsproof",min_size=2,max_size=20,command_timeout=15)
    passed=[]
    try:
        async with pool.acquire() as db:
            assert await db.fetchval("SELECT current_database()") == "newsproof"
            version=await db.fetchval("SELECT version()")
            await db.execute(SCHEMA)

        # Negative control: two readers deliberately observe the same balance.
        await reset(pool)
        async with pool.acquire() as a, pool.acquire() as b:
            assert (await totals(a,1,DAY))[0] == (await totals(b,1,DAY))[0] == 0
            for db,key in ((a,"a"),(b,"b")):
                j=await db.fetchval("INSERT INTO proof_final.jobs(owner,command,lane,fingerprint) VALUES(1,$1,'interactive','negative') RETURNING id",key)
                await db.execute("INSERT INTO proof_final.calls(job,unit,billing_day,upper_bound,owner,lane) VALUES($1,0,$2,60,1,'interactive')",j,DAY)
            assert (await totals(a,1,DAY))[0] == 120
        passed.append("negative_control_unlocked_overspend_120_over_100")

        await reset(pool)
        race=await asyncio.gather(*(admit(pool,1,f"race-{i}",(7,)) for i in range(20)))
        assert sum(status=="admitted" for status,_ in race)==14
        passed.append("20_connections_race_14_admitted_98_of_100")

        await reset(pool)
        dup=await asyncio.gather(*(admit(pool,1,"same",(7,)) for _ in range(20)))
        assert sum(status=="admitted" for status,_ in dup)==1
        assert (await admit(pool,1,"same",(8,)))[0] == "conflict"
        assert (await admit(pool,2,"same",(7,)))[0] == "admitted"
        passed.append("idempotence_one_dispatch_and_private_identity")

        await reset(pool)
        bg=await asyncio.gather(*(admit(pool,1,f"bg-{i}",(7,),"automatic") for i in range(20)))
        assert sum(status=="admitted" for status,_ in bg)==7
        assert (await admit(pool,1,"read",(51,)))[0] == "admitted"
        passed.append("background_49_interactive_51_total_100")

        await reset(pool)
        opt=await asyncio.gather(*(admit(pool,1,f"opt-{i}",(7,),"optional") for i in range(20)))
        assert sum(status=="admitted" for status,_ in opt)==1
        passed.append("optional_10_percent_ceiling")

        await reset(pool)
        refused=await admit(pool,1,"long",(60,60))
        async with pool.acquire() as db:
            assert refused[0]=="refused" and await db.fetchval("SELECT count(*) FROM proof_final.calls")==0
        passed.append("whole_operation_refused_before_any_call")

        _,job=await admit(pool,1,"chunks",(30,40))
        claims=await asyncio.gather(*(claim(pool,job) for _ in range(20)))
        winner=[v for v in claims if v]
        assert len(winner)==1
        token,fence=winner[0]
        sent=await asyncio.gather(*(dispatch(pool,job,0,token,fence) for _ in range(20)))
        assert sum(sent)==1
        assert await settle(pool,job,0,20)
        assert not await settle(pool,job,0,20)
        async with pool.acquire() as db:
            assert (await totals(db,1,DAY))[0]==60
        passed.append("one_claim_one_dispatch_settle_once_60_held")

        assert await dispatch(pool,job,1,token,fence)
        async with pool.acquire() as db:
            await db.execute("UPDATE proof_final.calls SET state='unknown' WHERE job=$1 AND unit=1",job)
            await db.execute("UPDATE proof_final.jobs SET state='uncertain' WHERE id=$1",job)
            assert (await totals(db,1,DAY))[0]==60
        assert await claim(pool,job) is None
        assert not await dispatch(pool,job,1,token,fence)
        passed.append("unknown_retains_bound_and_never_redispatches")

        # Withdrawal fences publication; a late financial receipt still closes once.
        async with pool.acquire() as db:
            await db.execute("UPDATE proof_final.jobs SET generation=generation+1,token=NULL,state='cancelled' WHERE id=$1",job)
        assert not await dispatch(pool,job,1,token,fence)
        assert await settle(pool,job,1,25)
        async with pool.acquire() as db:
            assert (await totals(db,1,DAY))[0]==45
        passed.append("withdrawal_fences_content_but_late_bill_settles_45")

        await reset(pool)
        _,job=await admit(pool,1,"midnight",(20,30))
        token,fence=await claim(pool,job)
        assert await dispatch(pool,job,0,token,fence)
        assert await settle(pool,job,0,10)
        assert not await dispatch(pool,job,1,token,fence,NEXT)
        assert not await rebase(pool,job,NEXT,20,20)
        assert await rebase(pool,job,NEXT,100,100)
        assert await dispatch(pool,job,1,token,fence,NEXT)
        assert await settle(pool,job,1,20,NEXT)
        async with pool.acquire() as db:
            assert (await totals(db,1,DAY))[0]==10
            assert (await totals(db,1,NEXT))[0]==20
        passed.append("midnight_re_admission_and_native_receipt_day")

        await reset(pool)
        _,job=await admit(pool,1,"unknown-over-midnight",(60,))
        token,fence=await claim(pool,job)
        assert await dispatch(pool,job,0,token,fence)
        async with pool.acquire() as db:
            await db.execute("UPDATE proof_final.calls SET state='unknown' WHERE job=$1",job)
            assert (await totals(db,1,NEXT))[0]==60
        assert (await admit(pool,1,"new-day-does-not-erase-hold",(50,),day=NEXT))[0]=="refused"
        assert await settle(pool,job,0,20,NEXT)
        assert not await settle(pool,job,0,20,NEXT)
        async with pool.acquire() as db:
            assert (await totals(db,1,NEXT))[0]==20
            assert (await totals(db,1,DAY))[0]==0
        passed.append("unknown_crosses_midnight_and_late_receipt_closes_once")

        await reset(pool)
        _,job=await admit(pool,1,"withdrawn-account-work",(60,))
        token,fence=await claim(pool,job)
        assert await dispatch(pool,job,0,token,fence)
        async with pool.acquire() as db:
            call_id=await db.fetchval("SELECT id FROM proof_final.calls WHERE job=$1",job)
            await db.execute("DELETE FROM proof_final.jobs WHERE id=$1",job)
            assert await db.fetchval("SELECT job FROM proof_final.calls WHERE id=$1",call_id) is None
            assert (await totals(db,1,NEXT))[0]==60
        assert await settle_call(pool,call_id,20,NEXT)
        assert not await settle_call(pool,call_id,20,NEXT)
        async with pool.acquire() as db:
            assert (await totals(db,1,NEXT))[0]==20
        passed.append("deleted_job_keeps_facts_only_hold_and_late_receipt")

        # A terminated PostgreSQL connection rolls back and releases its xact lock.
        raw=await asyncpg.connect(host="127.0.0.1",user="postgres",password="news-proof-only",database="newsproof")
        await raw.execute("BEGIN")
        await raw.execute("SELECT pg_advisory_xact_lock($1)",LOCK)
        await raw.execute("INSERT INTO proof_final.jobs(owner,command,lane,fingerprint) VALUES(9,'rollback','interactive','x')")
        raw.terminate()
        assert (await asyncio.wait_for(admit(pool,9,"after-crash",(1,)),3))[0]=="admitted"
        async with pool.acquire() as db:
            assert await db.fetchval("SELECT count(*) FROM proof_final.jobs WHERE command='rollback'")==0
        passed.append("connection_death_rolls_back_and_releases_lock")

        # No session or transaction is leased while a pretend provider is awaited.
        gate=asyncio.Event(); entered=asyncio.Event()
        async def pretend_provider() -> None:
            entered.set()
            await gate.wait()
        waiting=asyncio.create_task(pretend_provider()); await entered.wait()
        async with pool.acquire() as db:
            idle=await db.fetchval("SELECT count(*) FROM pg_stat_activity WHERE datname=current_database() AND state='idle in transaction'")
            assert idle==0
        gate.set(); await waiting
        passed.append("zero_idle_transactions_during_provider_wait")

        await reset(pool)
        async with pool.acquire() as db:
            await db.execute("INSERT INTO proof_final.jobs(owner,command,lane,fingerprint) SELECT (n%1000)+1,'load-'||n,'interactive','load' FROM generate_series(1,20000) n")
            await db.execute("INSERT INTO proof_final.calls(job,unit,billing_day,state,upper_bound,actual,owner,lane) SELECT j.id,((n-1)/20000)::int,CASE WHEN n<=20000 THEN DATE '2026-12-01' ELSE DATE '2026-11-30' END,'settled',7,5,j.owner,j.lane FROM generate_series(1,200000) n JOIN proof_final.jobs j ON j.id=((n-1)%20000)+1")
            await db.execute("ANALYZE proof_final.jobs; ANALYZE proof_final.calls")
        durations=[]
        for _ in range(30):
            started=time.perf_counter()
            async with pool.acquire() as db, db.transaction():
                await db.execute("SELECT pg_advisory_xact_lock($1)",LOCK)
                v=await totals(db,1,DAY)
            assert v[0]==100000 and v[1]==100
            durations.append((time.perf_counter()-started)*1000)
        measurement={"stored_calls":200000,"today_calls":20000,"owners":1000,"runs":30,"median_ms":round(statistics.median(durations),3),"p95_ms":round(sorted(durations)[28],3),"max_ms":round(max(durations),3)}
        return {"postgres_version":version,"scenarios_passed":passed,"aggregate_measurement":measurement}
    finally:
        await pool.close()


async def main() -> None:
    result={"scope":"design experiment only; not News implementation","simulation":simulations(),"postgres":await postgres_proof()}
    print(json.dumps(result,indent=2,ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
