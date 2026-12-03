"""One atomic authority for Stream work, paced HTTP attempts and fenced publication.

Redis TIME owns deadlines. The process run_id detects persisted state restored after
restart; a fresh caller UUID, never its expected epoch, seeds recovery quarantine.
Only bounded queues/owners/permits live here; terminal job records expire separately.
"""

SCRIPT = r"""
local a = cjson.decode(ARGV[1])
local clock = redis.call('TIME')
local now = tonumber(clock[1]) + tonumber(clock[2])/1000000
local prefix = a.prefix
local limits = a.limits
local server = string.match(redis.call('INFO','server'), 'run_id:([^\r\n]+)')
local raw = redis.call('GET', KEYS[1])
local ok, s = pcall(cjson.decode, raw or '')
local function number(v) return type(v) == 'number' and v >= 0 and v < math.huge end
local function valid(v)
    if type(v) ~= 'table' or v.version ~= 1 or v.server ~= server then return false end
    if type(v.epoch) ~= 'string' or not number(v.seq) or not number(v.ready_after) or not number(v.next_start) then return false end
    if type(v.queue) ~= 'table' or type(v.owners) ~= 'table' or type(v.calls) ~= 'table' then return false end
    if #v.queue > limits.queue then return false end
    for _, q in ipairs(v.queue) do
        if type(q) ~= 'table' or type(q.id) ~= 'string' or type(q.job) ~= 'table' or type(q.attempt) ~= 'string' or not number(q.enqueued) then return false end
    end
    for id, o in pairs(v.owners) do
        if type(o) ~= 'table' or type(o.token) ~= 'string' or type(o.epoch) ~= 'string' or not number(o.deadline) or not number(o.fence) or type(o.claim_key) ~= 'string' then return false end
        if o.claim_key ~= prefix .. ':claim:' .. v.epoch .. ':' .. id then return false end
    end
    for _, c in pairs(v.calls) do
        if type(c) ~= 'table' or type(c.owner) ~= 'string' or not number(c.expires_at) then return false end
    end
    return true
end
if not ok or not valid(s) then
    s = {version=1, server=server, epoch=a.new_epoch, seq=0, queue={}, owners={}, calls={},
         created=now, ready_after=now+limits.permit, next_start=0}
end
local function state_key(id) return prefix .. ':job:' .. id end
local function record(id, status, attempt, reason)
    local v = {status=status, attempt=attempt, epoch=s.epoch, updated=now}
    if reason then v.reason=reason end
    redis.call('SET', state_key(id), cjson.encode(v), 'EX', limits.retention)
    return v
end
local function prior(id)
    local found, v = pcall(cjson.decode, redis.call('GET',state_key(id)) or '')
    if found and type(v)=='table' and type(v.status)=='string' and type(v.attempt)=='string' then
        if v.epoch ~= s.epoch and (v.status=='running' or v.status=='queued') then
            return record(id,'deferred',v.attempt,'owner_lost')
        end
        return v
    end
    return nil
end
local queued = {}
for _, q in ipairs(s.queue) do
    if now-q.enqueued >= limits.queue_age then record(q.id,'deferred',q.attempt,'queue_expired')
    else table.insert(queued,q) end
end
s.queue=queued
local active=0
for id, o in pairs(s.owners) do
    if o.deadline <= now or redis.call('GET',o.claim_key) ~= o.token then
        record(id,'deferred',o.token,o.deadline<=now and 'expired' or 'owner_lost')
        if redis.call('GET',o.claim_key)==o.token then redis.call('DEL',o.claim_key) end
        s.owners[id]=nil
    else active=active+1 end
end
for id, c in pairs(s.calls) do if c.expires_at<=now then s.calls[id]=nil end end
local function owns()
    local supplied=a.owner
    local actual=supplied and s.owners[a.id]
    return actual and supplied.epoch==s.epoch and actual.epoch==s.epoch
        and actual.token==supplied.token and actual.fence==supplied.fence
        and actual.claim_key==supplied.claim_key
        and actual.deadline>now and redis.call('GET',actual.claim_key)==actual.token
end
local function enqueue()
    local old=prior(a.id)
    local owner=s.owners[a.id]
    if owner then
        if old and old.status=='running' and old.attempt==owner.token then return {state=old} end
        return {state=record(a.id,'running',owner.token)}
    end
    for _, q in ipairs(s.queue) do
        if q.id==a.id then
            if old and old.status=='queued' and old.attempt==q.attempt then return {state=old} end
            return {state=record(a.id,'queued',q.attempt)}
        end
    end
    local refresh_complete=old and old.status=='succeeded' and a.refresh_completed
    if old and (old.status=='queued' or old.status=='running' or (not a.explicit and not refresh_complete)) then return {state=old} end
    if old and old.status=='succeeded' and now-old.updated<limits.refresh then
        return {state={status='deferred',attempt=old.attempt,epoch=old.epoch,updated=old.updated,reason='cooldown'}}
    end
    if #s.queue>=limits.queue then return {state=record(a.id,'deferred',a.token,'queue_full')} end
    table.insert(s.queue,{id=a.id,job=a.job,attempt=a.token,enqueued=now})
    return {state=record(a.id,'queued',a.token)}
end
local function take()
    if now<s.ready_after or active>=limits.builders or #s.queue==0 then return {} end
    local q=table.remove(s.queue,1)
    local claim_key=prefix .. ':claim:' .. s.epoch .. ':' .. q.id
    -- This atomic SET NX is the same owner-token claim held by held_claim in Python.
    if not redis.call('SET',claim_key,q.attempt,'EX',limits.lease,'NX') then
        table.insert(s.queue,1,q)
        return {}
    end
    s.seq=s.seq+1
    local owner={job=q.job,token=q.attempt,epoch=s.epoch,fence=s.seq,claim_key=claim_key,deadline=now+limits.job_age}
    s.owners[q.id]=owner
    record(q.id,'running',q.attempt)
    return {owner=owner}
end
local function grant()
    if not owns() then return {lost=true} end
    if now<s.ready_after then return {retry_after=s.ready_after-now} end
    local total,mine=0,0
    for _, c in pairs(s.calls) do
        total=total+1
        if c.owner==a.owner.token then mine=mine+1 end
    end
    local share=math.max(1,math.floor(limits.http/math.max(active,1)))
    if total>=limits.http or mine>=share then return {retry_after=1/limits.rate} end
    if now<s.next_start then return {retry_after=s.next_start-now} end
    s.calls[a.token]={owner=a.owner.token,expires_at=now+limits.permit}
    s.next_start=now+1/limits.rate
    return {permit={token=a.token,granted_at=now,expires_at=now+limits.permit}}
end
local function release()
    local c=s.calls[a.token]
    if a.owner.epoch==s.epoch and c and c.owner==a.owner.token then
        s.calls[a.token]=nil
        return {accepted=true}
    end
    return {accepted=false}
end
local function settle()
    if not owns() then return {lost=true} end
    record(a.id,a.status,a.owner.token,a.reason)
    s.owners[a.id]=nil
    if not a.keep_claim then redis.call('DEL',a.owner.claim_key) end
    return {accepted=true}
end
local function publish()
    if not owns() then return {lost=true} end
    for _, key in ipairs(a.required or {}) do
        if redis.call('EXISTS',key)==0 then return {accepted=false} end
    end
    for _, key in ipairs(a.immutable or {}) do
        if redis.call('EXISTS',key)==1 then return {accepted=false} end
    end
    for key, value in pairs(a.writes) do redis.call('SET',key,value,'EX',limits.retention) end
    return {accepted=true}
end
local operations={enqueue=enqueue,take=take,grant=grant,release=release,settle=settle,publish=publish,
    state=function() return {state=prior(a.id)} end}
local operation=operations[a.operation]
local reply=operation and operation() or {}
redis.call('SET',KEYS[1],cjson.encode(s),'EX',limits.retention)
return cjson.encode(reply)
"""
